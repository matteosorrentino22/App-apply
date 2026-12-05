from django.conf import settings
from django.utils.translation import gettext as _

from apps.accounts.models import User

from .models import SavedSearch, max_cities_per_search, max_items_per_search, max_results_per_search

# Limiti di piano delle ricerche (Sprint 87, SPEC-DELTA A22; valori in
# `settings.SEARCH_LIMITS`, dal `.env`). Il conteggio è **per ricerca** (non
# più per città né per tipo): Pro al massimo 5 attive su 100 salvate, Free 1
# sola ricerca in tutto. Ogni ricerca ha una lista di ruoli o di aziende e più
# città dello stesso paese o (solo Pro) tutto il paese. Il lavoro dei
# desideri è in più alle attive.


class PlanLimitExceeded(Exception):
    pass


def get_limits(user):
    return settings.SEARCH_LIMITS[user.plan]


def _normal_searches(user):
    return SavedSearch.objects.filter(user=user, is_wish=False)


def check_can_create(user):
    limit = get_limits(user)["max_saved"]
    if _normal_searches(user).count() >= limit:
        if limit == 1:
            raise PlanLimitExceeded(_("Con il tuo piano puoi avere una sola ricerca: modifica quella che hai o eliminala."))
        raise PlanLimitExceeded(_("Hai raggiunto il numero massimo di ricerche salvate per il tuo piano."))


def check_search_fits_plan(search, plan=None):
    """Elementi, città e "tutto il paese" entro i limiti del piano (una
    ricerca rimasta da un periodo Pro può superarli: non si attiva finché non
    rientra)."""
    plan = plan or search.user.plan
    limits = settings.SEARCH_LIMITS[plan]
    max_items = max_items_per_search(plan, search.search_type)
    if len(search.items) > max_items:
        raise PlanLimitExceeded(
            _("Con il tuo piano una ricerca può avere al massimo %(max)s elementi: togli gli altri per attivarla.")
            % {"max": max_items}
        )
    if search.whole_country and not limits["whole_country"]:
        raise PlanLimitExceeded(_("Cercare in tutto il paese è incluso nel piano Pro: scegli le città per attivarla."))
    limit = max_cities_per_search(plan)
    if not search.whole_country and len(search.cities) > limit:
        raise PlanLimitExceeded(
            _("Con il tuo piano una ricerca può avere al massimo %(max)s città: togli le altre per attivarla.")
            % {"max": limit}
        )


def active_count(user, exclude_pk=None):
    qs = _normal_searches(user).filter(is_active=True)
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs.count()


def activate_search(search):
    """Attiva una ricerca entro i limiti del piano. Oltre il massimale di
    ricerche attive l'attivazione è rifiutata con un avviso (Sprint 87, A21:
    la sesta per i Pro, la seconda per i Free). Restituisce sempre None
    (compatibilità con `deactivated_previous`, che dallo Sprint 87 non si usa
    più)."""
    check_search_fits_plan(search)
    limit = get_limits(search.user)["max_active"]
    if active_count(search.user, exclude_pk=search.pk) >= limit:
        raise PlanLimitExceeded(
            _("Puoi avere al massimo %(max)s ricerche attive: spegnine una per attivare questa.") % {"max": limit}
            if limit > 1
            else _("Con il tuo piano puoi avere una sola ricerca attiva: spegni l'altra per attivare questa.")
        )
    search.is_active = True
    search.save(update_fields=["is_active"])
    return None


def deactivate_search(search):
    search.is_active = False
    search.save(update_fields=["is_active"])


def get_active_searches(user):
    """Ricerche attive di un utente, comprese quelle nascoste del lavoro dei
    desideri, consumato dal modulo di raccolta (Sprint 07)."""
    return SavedSearch.objects.filter(user=user, is_active=True)


def limits_payload(user):
    """Massimali per il frontend (`/api/search-limits/`, Sprint 87): nessun
    numero è scritto nell'app."""
    limits = get_limits(user)
    pro = settings.SEARCH_LIMITS["pro"]
    return {
        "saved": _normal_searches(user).count(),
        "max_saved": limits["max_saved"],
        "active": active_count(user),
        "max_active": limits["max_active"],
        "max_role_items": limits["max_role_items"],
        "max_company_items": limits["max_company_items"],
        "max_cities_per_search": limits["max_cities_per_search"],
        "whole_country": limits["whole_country"],
        "role_max_results": limits["role_max_results"],
        "company_max_results": limits["company_max_results"],
        "daily_scored": limits["daily_scored"],
        "wish_max_results": settings.WISH_MAX_RESULTS,
        "wish_daily_scored": settings.WISH_DAILY_SCORED,
        "pro_max_active": pro["max_active"],
        "pro_max_role_items": pro["max_role_items"],
        "pro_max_company_items": pro["max_company_items"],
        "pro_max_cities_per_search": pro["max_cities_per_search"],
        "pro_daily_scored": pro["daily_scored"],
    }


def max_results(search):
    return max_results_per_search(search)


def sync_wish_searches(wish):
    """Ricerca nascosta del lavoro dei desideri (Sprint 84, A19; dallo Sprint
    87 una sola ricerca con le 1–2 keyword ricavate dall'AI come elementi),
    con paese e città del desiderio, attiva solo se il desiderio è attivo. Le
    keyword non escono mai dal backend."""
    SavedSearch.objects.filter(user=wish.user, is_wish=True).delete()
    if not wish.keywords:
        return
    SavedSearch.objects.create(
        user=wish.user,
        search_type=SavedSearch.SearchType.JOB_ROLE,
        items=[keyword[:255] for keyword in wish.keywords],
        country=wish.country,
        cities=list(wish.cities),
        is_wish=True,
        is_active=wish.is_active,
    )
