from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.jobs.models import DailyQuota, Job, RunLog, is_generation_active
from apps.profiles.models import Profile

from .generation import generate_cv
from .models import CVDocument

# Massimale di generazioni manuali/giorno per piano (01-specifiche-funzionali
# -v4.md §4.11: Free 1, Pro 10). Oltre il massimale si prosegue a credito
# scalando PRICE_MANUAL_CV_EXTRA, se il saldo lo consente.
MANUAL_CV_PLAN_LIMITS = {
    "free": 1,
    "pro": 10,
    # Sprint 90 (A29): Executive ha i massimali del Pro.
    "executive": 10,
}


class ManualGenerationRejected(Exception):
    """Richiesta respinta senza alcun consumo di quota/credito: job già in
    generazione, oppure massimale raggiunto con saldo insufficiente."""


class ManualGenerationFailed(Exception):
    """La generazione è stata avviata (quota/credito riservati) ma è fallita:
    la riserva è già stata restituita quando questa eccezione viene sollevata."""


def _today_europe_rome():
    return timezone.localtime(timezone.now()).date()


def _reserve_quota_or_credit(user):
    """Controllo e riserva atomici (§5.2, §4.6 tecniche): incrementa il
    contatore giornaliero se sotto il massimale del piano, altrimenti scala
    il prezzo unitario dal saldo extra. Ritorna la modalità di addebito
    ('quota' o 'credit') usata, per poter restituire la riserva su
    fallimento. Solleva ManualGenerationRejected senza scrivere nulla se né
    il massimale né il credito coprono la richiesta."""
    quota, _created = DailyQuota.objects.get_or_create(user=user, date=_today_europe_rome())
    quota = DailyQuota.objects.select_for_update().get(pk=quota.pk)

    limit = MANUAL_CV_PLAN_LIMITS[user.plan]
    if quota.manual_cv_count < limit:
        quota.manual_cv_count += 1
        quota.save(update_fields=["manual_cv_count"])
        return "quota"

    locked_user = type(user).objects.select_for_update().get(pk=user.pk)
    price = settings.PRICE_MANUAL_CV_EXTRA
    if locked_user.extra_credit >= price:
        locked_user.extra_credit -= price
        locked_user.save(update_fields=["extra_credit"])
        return "credit"

    raise ManualGenerationRejected(
        _("Hai raggiunto il limite giornaliero di generazioni manuali e il saldo credito non è sufficiente.")
    )


@transaction.atomic
def _refund(user, charge_mode):
    if charge_mode == "quota":
        quota, _created = DailyQuota.objects.get_or_create(user=user, date=_today_europe_rome())
        quota = DailyQuota.objects.select_for_update().get(pk=quota.pk)
        quota.manual_cv_count = max(0, quota.manual_cv_count - 1)
        quota.save(update_fields=["manual_cv_count"])
    else:
        locked_user = type(user).objects.select_for_update().get(pk=user.pk)
        locked_user.extra_credit += settings.PRICE_MANUAL_CV_EXTRA
        locked_user.save(update_fields=["extra_credit"])


@transaction.atomic
def _guard_and_reserve(job):
    """Guardia di concorrenza + riserva quota/credito in un'unica
    transazione: il `select_for_update` sul Job serializza le richieste
    concorrenti sullo stesso job, così una seconda richiesta vede sempre
    `cv_generation_in_progress=True` già impostato dalla prima (o viene
    bloccata finché la prima non ha finito) e viene respinta prima di
    arrivare alla riserva di quota/credito (nessun doppio addebito)."""
    locked_job = Job.objects.select_for_update().get(pk=job.pk)
    if is_generation_active(locked_job.cv_generation_in_progress, locked_job.cv_generation_started_at):
        raise ManualGenerationRejected(_("Generazione già in corso per questo job."))

    profile = Profile.objects.filter(user=locked_job.user).first()
    if profile is None or not profile.is_complete:
        raise ManualGenerationRejected(
            _("Completa il profilo (almeno un titolo di studio) prima di generare un CV.")
        )

    charge_mode = _reserve_quota_or_credit(locked_job.user)

    locked_job.cv_generation_in_progress = True
    locked_job.cv_generation_started_at = timezone.now()
    locked_job.save(update_fields=["cv_generation_in_progress", "cv_generation_started_at"])
    return charge_mode


def request_manual_cv_generation(job, extra_instructions=""):
    """Punto d'ingresso della generazione manuale di CV (§5.2 tecniche):
    guardia di concorrenza → controllo/riserva quota o credito →
    generazione → aggiornamento stato Job. Vale sia per una prima
    generazione sia per una rigenerazione o un "riprova".

    `extra_instructions` (Sprint 44): testo per colmare i gap rilevati per
    questa offerta — vedi `apps.cv.gap_filling`.

    Stato del job (Sprint 69): il successo porta a `cv_generated`, ma un job
    già `application_done` resta tale; il fallimento non tocca lo stato.
    `SystemExit` (timeout di gunicorn) è intercettato come nella raccolta
    manuale: riserva restituita e flag spento prima di lasciar morire il
    worker. Un processo ucciso senza eccezione (SIGKILL, riavvio) lascia
    invece la riserva consumata; il flag scade da solo dopo
    `GENERATION_STALE_AFTER`.

    Solleva `ManualGenerationRejected` se la guardia o la quota/credito
    respingono la richiesta (nessun consumo). Solleva
    `ManualGenerationFailed` se la generazione stessa fallisce (la riserva
    è già stata restituita)."""
    charge_mode = _guard_and_reserve(job)
    return _generate_and_finish(job, charge_mode, extra_instructions)


def start_background_cv_generation(job):
    """Sprint 90 (SPEC-DELTA A31, "Generalo tu" di una candidatura): guardia e
    riserva di quota o credito **subito**, nella richiesta (una volta sola,
    anche se l'utente esce dalla pagina), poi la generazione in un task
    Celery. Lo stato "in generazione" è la guardia del job
    (`cv_generation_in_progress`, che scade da sola dopo 35 minuti). Solleva
    `ManualGenerationRejected` come la generazione sincrona."""
    from .tasks import generate_cv_in_background

    charge_mode = _guard_and_reserve(job)
    try:
        generate_cv_in_background.delay(job.pk, charge_mode)
    except Exception as exc:
        # Coda non raggiungibile: niente generazione, quindi niente consumo.
        _refund(job.user, charge_mode)
        Job.objects.filter(pk=job.pk).update(cv_generation_in_progress=False, cv_generation_started_at=None)
        raise ManualGenerationRejected(_("Impossibile creare il CV per questo job.")) from exc
    return charge_mode


def run_background_cv_generation(job, charge_mode):
    """Corpo del task: stessa generazione e stessa gestione degli errori
    (riserva restituita, guardia spenta, RunLog) della generazione sincrona."""
    try:
        return _generate_and_finish(job, charge_mode, "")
    except ManualGenerationFailed:
        return None


def _generate_and_finish(job, charge_mode, extra_instructions):
    started_at = timezone.now()
    try:
        cv_document = generate_cv(
            job,
            CVDocument.GenerationType.MANUAL,
            extra_instructions=extra_instructions,
        )
    except (Exception, SystemExit) as exc:
        _refund(job.user, charge_mode)
        RunLog.objects.create(
            user=job.user,
            job=job,
            task_type=RunLog.TaskType.CV_GENERATION,
            status=RunLog.Status.FAILURE,
            message=str(exc) or exc.__class__.__name__,
            started_at=started_at,
            finished_at=timezone.now(),
        )
        Job.objects.filter(pk=job.pk).update(
            cv_generation_in_progress=False, cv_generation_started_at=None
        )
        if isinstance(exc, SystemExit):
            raise
        raise ManualGenerationFailed(_("Impossibile creare il CV per questo job.")) from exc

    Job.objects.filter(pk=job.pk).exclude(status=Job.Status.APPLICATION_DONE).update(
        status=Job.Status.CV_GENERATED
    )
    Job.objects.filter(pk=job.pk).update(
        date_cv_generated=timezone.now(),
        cv_generation_in_progress=False,
        cv_generation_started_at=None,
        is_archived=False,
    )
    return cv_document
