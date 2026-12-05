from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .ai_scoring import score_details_with_claude
from .models import DailyQuota, Job
from .scoring import _get_profile

# Corrispondenze e gap dei job sotto 6, preparati all'apertura del dettaglio
# (Sprint 87, SPEC-DELTA A25): una volta sola per job, con un limite
# giornaliero per utente (Pro 30 / Free 10, dal `.env`), nel giorno di
# Europe/Rome come gli altri massimali. Nessun addebito a credito.


class ScoreDetailsLimitReached(Exception):
    pass


def _today_europe_rome():
    return timezone.localtime(timezone.now()).date()


def daily_limit(user):
    return settings.SEARCH_LIMITS[user.plan]["daily_details"]


@transaction.atomic
def _reserve(user):
    quota, _created = DailyQuota.objects.get_or_create(user=user, date=_today_europe_rome())
    quota = DailyQuota.objects.select_for_update().get(pk=quota.pk)
    if quota.score_details_count >= daily_limit(user):
        raise ScoreDetailsLimitReached(
            _("Hai già preparato corrispondenze e gap per %(max)s offerte oggi: riprova domani.") % {"max": daily_limit(user)}
        )
    quota.score_details_count += 1
    quota.save(update_fields=["score_details_count"])
    return quota.pk


@transaction.atomic
def _refund(quota_pk):
    quota = DailyQuota.objects.select_for_update().filter(pk=quota_pk).first()
    if quota is not None:
        quota.score_details_count = max(0, quota.score_details_count - 1)
        quota.save(update_fields=["score_details_count"])


def prepare_score_details(job):
    """Genera e salva corrispondenze e gap se sono ancora da preparare;
    restituisce il job aggiornato. Una seconda richiesta sullo stesso job
    (doppio tocco, due schede) non rifà la chiamata: il flag si spegne sotto
    lock prima della chiamata e si riaccende se la chiamata fallisce."""
    with transaction.atomic():
        locked = Job.objects.select_for_update().get(pk=job.pk)
        if not locked.score_details_pending:
            return locked
        quota_pk = _reserve(job.user)
        Job.objects.filter(pk=job.pk).update(score_details_pending=False)
    try:
        result = score_details_with_claude(locked, _get_profile(job.user))
    except Exception:
        Job.objects.filter(pk=job.pk).update(score_details_pending=True)
        _refund(quota_pk)
        raise
    Job.objects.filter(pk=job.pk).update(score_match=result["score_match"], score_gaps=result["score_gaps"])
    locked.refresh_from_db()
    return locked
