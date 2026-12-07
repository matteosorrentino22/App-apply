import datetime
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone

from apps.searches.models import SavedSearch
from apps.searches.services import get_active_searches

from . import screening
from .models import Job
from .sources import get_job_source

REQUIRED_FIELDS = ("title", "company", "location", "description", "apply_url")

# Campi testuali con un max_length sul modello: un'offerta che lo supera (es.
# un apply_url LinkedIn con tracking query-string molto lungo) fa fallire
# `Job.objects.create()` con un DataError non catturato — osservato in
# produzione, interrompe l'intero batch a metà, lasciando le offerte già
# create senza possibilità di essere scorate (Sprint 49). Scartata come le
# offerte con campi obbligatori mancanti, non troncata: un apply_url
# troncato porterebbe a un link di candidatura rotto.
_LENGTH_CHECKED_FIELDS = (
    "title",
    "company",
    "location",
    "apply_url",
    "matched_search",
    "salary",
    "recruiter_name",
    "recruiter_profile_url",
)

WINDOW_HOURS = 24


def offer_rejection_reason(offer):
    """None se l'offerta è utilizzabile, altrimenti il motivo dello scarto:
    `"missing"` (campo obbligatorio vuoto) o `"too_long"` (campo oltre il
    `max_length` del modello). Usato da raccolta e import da link."""
    if not all(offer.get(name) for name in REQUIRED_FIELDS):
        return "missing"
    for name in _LENGTH_CHECKED_FIELDS:
        max_length = Job._meta.get_field(name).max_length
        if max_length and len(str(offer.get(name) or "")) > max_length:
            return "too_long"
    return None


class CollectionFailed(Exception):
    """Tutte le chiamate di gruppo alla fonte sono fallite: nessuna offerta
    raccolta per l'utente."""


@dataclass
class CollectionResult:
    created: list = field(default_factory=list)
    discarded_missing: int = 0
    discarded_too_long: int = 0
    discarded_duplicate: int = 0
    # Sprint 87 (A24): screening senza AI.
    received: int = 0
    discarded_same_title: int = 0
    discarded_seniority: int = 0
    discarded_over_cap: int = 0
    # Dallo Sprint 87 un elemento per ricerca (una chiamata ciascuna):
    # `{"label", "offers", "error"}`, con `offers` = numero di offerte
    # restituite dalla fonte ed `error` = testo dell'errore o None.
    groups: list = field(default_factory=list)

    @property
    def failed_groups(self):
        return [group for group in self.groups if group["error"] is not None]


def collect_jobs_for_user(user, window_hours=WINDOW_HOURS):
    """Raccoglie le offerte per le ricerche attive di un utente.

    Non espone alcun dettaglio della fonte sottostante (oggi Apify/LinkedIn,
    02-specifiche-tecniche §5.3). Una chiamata per ricerca attiva (Sprint 87,
    A23). Poi, in quest'ordine: campi obbligatori, lunghezze, deduplica per
    id dell'annuncio (Sprint 68); dallo Sprint 87 (A24) doppioni per titolo e
    azienda (anche tra città diverse e rispetto ai job degli ultimi 14
    giorni), seniority molto lontana dal profilo, ordinamento (prima le
    ricerche per azienda, poi il pre-punteggio) e tetto di job valutati al
    giorno (Pro 150 / Free 30, più 30 del Lavoro dei desideri). Solo i job
    tenuti vengono creati: gli altri non compaiono mai. Ogni scarto è contato
    per il RunLog.

    Una ricerca la cui chiamata fallisce non fa perdere le altre (Sprint 68);
    se falliscono tutte si solleva `CollectionFailed`."""
    from apps.searches.wish import active_wish_description

    result = CollectionResult()
    active_searches = list(get_active_searches(user))
    if not active_searches:
        return result

    groups = get_job_source().fetch_groups(active_searches, window_hours=window_hours)
    result.groups = [
        {
            "label": group["label"],
            "offers": len(group["offers"]),
            "error": None
            if group["error"] is None
            else f"{type(group['error']).__name__}: {group['error']}",
        }
        for group in groups
    ]
    if groups and len(result.failed_groups) == len(groups):
        raise CollectionFailed(
            "Tutte le chiamate alla fonte sono fallite: "
            + "; ".join(f"{group['label']}: {group['error']}" for group in result.groups)
        )

    existing_external_ids = set(
        Job.objects.filter(user=user, source=Job.Source.LINKEDIN).values_list(
            "external_id", flat=True
        )
    )
    since = timezone.now() - datetime.timedelta(days=screening.DUPLICATE_LOOKBACK_DAYS)
    seen_keys = {
        screening.duplicate_key(title, company)
        for title, company in Job.objects.filter(user=user, date_collected__gte=since).values_list("title", "company")
    }
    searches_by_id = {search.pk: search for search in active_searches}
    profile = getattr(user, "profile", None)
    terms = screening.ProfileTerms(profile, active_wish_description(user) or "")

    seen_in_this_run = set()
    candidates = []  # (è_azienda, pre-punteggio, ordine di arrivo, offerta)
    wish_candidates = []
    for group in groups:
        for offer in group["offers"]:
            result.received += 1
            reason = offer_rejection_reason(offer)
            external_id = offer.get("external_id")
            if reason == "missing" or not external_id:
                result.discarded_missing += 1
                continue
            if reason == "too_long":
                result.discarded_too_long += 1
                continue
            if external_id in existing_external_ids or external_id in seen_in_this_run:
                result.discarded_duplicate += 1
                continue
            seen_in_this_run.add(external_id)
            key = screening.duplicate_key(offer["title"], offer["company"])
            if key in seen_keys:
                result.discarded_same_title += 1
                continue
            seen_keys.add(key)
            if screening.seniority_discard(offer, terms.years):
                result.discarded_seniority += 1
                continue
            search = searches_by_id.get(offer.get("saved_search_id"))
            items = search.items if search else []
            entry = (
                offer.get("search_type") == SavedSearch.SearchType.COMPANY,
                screening.prescore(offer, items, terms),
                len(candidates) + len(wish_candidates),
                offer,
            )
            (wish_candidates if offer.get("from_wish") else candidates).append(entry)

    order = lambda entry: (not entry[0], -entry[1], entry[2])
    cap = settings.SEARCH_LIMITS[user.plan]["daily_scored"]
    kept = sorted(candidates, key=order)[:cap] + sorted(wish_candidates, key=order)[: settings.WISH_DAILY_SCORED]
    result.discarded_over_cap = len(candidates) + len(wish_candidates) - len(kept)

    valid_search_ids = set(searches_by_id)
    for _company, _score, _index, offer in kept:
        saved_search_id = offer.get("saved_search_id")
        job = Job.objects.create(
            user=user,
            source=Job.Source.LINKEDIN,
            external_id=offer["external_id"],
            title=offer["title"],
            company=offer["company"],
            location=offer["location"],
            description=offer["description"],
            apply_url=offer["apply_url"],
            published_at=offer.get("published_at"),
            salary=offer.get("salary", ""),
            contract_type=offer.get("contract_type", ""),
            apply_type=offer.get("apply_type", ""),
            matched_search=offer.get("matched_search", ""),
            matched_saved_search_id=(
                saved_search_id if saved_search_id in valid_search_ids else None
            ),
            applicants_count=offer.get("applicants_count"),
            applicants_bucket=offer.get("applicants_bucket", ""),
            recruiter_name=offer.get("recruiter_name", ""),
            recruiter_profile_url=offer.get("recruiter_profile_url", ""),
            origin=Job.Origin.COLLECTED,
        )
        result.created.append(job)
    return result
