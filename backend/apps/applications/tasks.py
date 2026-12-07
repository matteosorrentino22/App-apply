# Task dell'agente delle candidature (Sprint 91). `run_application` gira solo
# nel servizio `worker-apply` (coda "apply", concorrenza 1, vedi
# CELERY_TASK_ROUTES): un browser alla volta, e solo se il server ha memoria
# libera; altrimenti la candidatura resta "In coda" e riprova ogni minuto,
# fino a APPLY_QUEUE_MAX_WAIT_HOURS.
import logging
import threading
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import close_old_connections, transaction
from django.utils import timezone, translation
from django.utils.translation import gettext_lazy

from apps.jobs.models import RunLog

from .models import JobApplication

logger = logging.getLogger(__name__)

Status = JobApplication.Status
Reason = JobApplication.Reason

MEMORY_RETRY_SECONDS = 60
# Un task "perso" (worker riavviato) si rimanda dopo questo tempo.
LOST_DISPATCH_AFTER = timedelta(minutes=90)
# Conservazione (decisione del committente sui punti della scheda):
# screenshot e piano 90 giorni dopo l'invio, 30 per le candidature non
# inviate; il riepilogo resta con la candidatura.
KEEP_SENT_DAYS = 90
KEEP_UNSENT_DAYS = 30

NOTIFICATIONS = {
    "needs_input": (gettext_lazy("Servono risposte"), gettext_lazy("Servono %(count)s risposte per la candidatura a %(company)s · %(title)s.")),
    "ready": (gettext_lazy("Candidatura pronta"), gettext_lazy("Candidatura pronta da inviare a %(company)s: controlla e conferma.")),
    "submitted": (gettext_lazy("Candidatura inviata"), gettext_lazy("Candidatura inviata a %(company)s.")),
    "manual": (gettext_lazy("Candidatura da fare a mano"), gettext_lazy("La candidatura a %(company)s va completata a mano: trovi tutto pronto nell'app.")),
    "failed": (gettext_lazy("Candidatura non riuscita"), gettext_lazy("La candidatura a %(company)s non è riuscita: puoi riprovare dall'app.")),
}


def free_memory_mb():
    try:
        with open("/proc/meminfo") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None


def notify(application, kind):
    from apps.notifications.tasks import _send_to_all_subscriptions

    user = application.user
    if not user.notifications_enabled:
        return
    title, body = NOTIFICATIONS[kind]
    values = {
        "count": len(application.pending_questions or []) or 1,
        "company": application.job.company or application.job.title,
        "title": application.job.title,
    }
    with translation.override(user.interface_language):
        payload = {"title": str(title), "body": str(body) % values, "url": f"/applications/{application.job_id}"}
    try:
        _send_to_all_subscriptions(user, payload)
    except Exception:
        logger.warning("Candidatura %s: notifica non inviata", application.pk)


def _in_thread(function, *args):
    """Scritture sul database durante la sessione del browser: in un altro
    thread, dove Django non vede il ciclo di Playwright."""
    error = []

    def target():
        try:
            function(*args)
        except Exception as exc:  # pragma: no cover - solo log
            error.append(exc)
        finally:
            close_old_connections()

    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if error:
        logger.warning("Candidatura: aggiornamento non riuscito (%s)", type(error[0]).__name__)


def _set_progress(application_id, page):
    JobApplication.objects.filter(pk=application_id).update(progress_page=page, updated_at=timezone.now())


def _save_screenshot(application, field_name, content):
    if not content:
        return
    field_file = getattr(application, field_name)
    if field_file:
        field_file.delete(save=False)
    field_file.save("screenshot.png", ContentFile(content), save=False)


def _log(application, success, message):
    now = timezone.now()
    RunLog.objects.create(
        task_type=RunLog.TaskType.JOB_APPLICATION,
        user=application.user,
        job=application.job,
        status=RunLog.Status.SUCCESS if success else RunLog.Status.FAILURE,
        message=message[:1000],
        started_at=application.started_at or now,
        finished_at=now,
    )


@shared_task(bind=True)
def run_application(self, application_id):
    application = JobApplication.objects.filter(pk=application_id).select_related("job", "user").first()
    if application is None or application.status not in (Status.QUEUED, Status.SUBMITTING):
        return None
    if application.status == Status.QUEUED and application.run_date and application.run_date > timezone.localdate():
        return None

    free = free_memory_mb()
    if free is not None and free < settings.APPLY_MIN_FREE_MEMORY_MB:
        waited = timezone.now() - (application.queued_at or timezone.now())
        if waited > timedelta(hours=settings.APPLY_QUEUE_MAX_WAIT_HOURS):
            _finish(application, Status.FAILED, reason=Reason.SERVER_BUSY, error="memoria insufficiente per 24 ore")
            notify(application, "failed")
            return "server_busy"
        JobApplication.objects.filter(pk=application_id).update(dispatched_at=timezone.now())
        self.apply_async(args=[application_id], countdown=MEMORY_RETRY_SECONDS)
        return "waiting_memory"

    if application.status == Status.SUBMITTING:
        return _submit(application)
    return _fill(application)


def _start(application, status):
    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().get(pk=application.pk)
        if locked.status != status:
            return False
        if status == Status.SUBMITTING and locked.started_at and locked.queued_at and locked.started_at >= locked.queued_at:
            # Un invio è già partito dopo la conferma (worker interrotto e
            # task ripreso): il clic può essere avvenuto, non si ripete.
            return "attempted"
        if status == Status.QUEUED:
            locked.status = Status.RUNNING
        locked.started_at = timezone.now()
        locked.runs += 1
        locked.save(update_fields=["status", "started_at", "runs", "updated_at"])
    application.refresh_from_db()
    return True


def _finish(application, status, reason="", error="", **fields):
    application.status = status
    application.reason = reason
    application.error = error[:500]
    application.finished_at = timezone.now()
    for name, value in fields.items():
        setattr(application, name, value)
    application.save()


def _fill(application):
    from .agent import Agent, RunState
    from .browser import FormBlocked, FormSession
    from .package import build_package

    if not _start(application, Status.QUEUED):
        return None
    package = build_package(application)
    if package.cv is None:
        _finish(application, Status.TO_COMPLETE, error="CV mancante")
        return "no_cv"
    previous_plan = list(application.fill_plan or [])
    state = RunState()
    outcome, error, screenshot = None, "", b""
    try:
        with FormSession(application.form_url) as session:
            session.open()
            agent = Agent(
                session, package, state=state, user_id=application.user_id,
                on_progress=lambda page: _in_thread(_set_progress, application.pk, page),
            )
            intro = ""
            if previous_plan:
                done = agent.replay(previous_plan)
                intro = (
                    "RIPRESA: il modulo è stato ricompilato dal piano salvato "
                    f"({done} azioni, pagina {state.page}). L'utente ha risposto alle domande: le risposte sono nel pacchetto. "
                    "Continua da qui."
                )
            outcome = agent.run(intro=intro)
            summary = agent.summary()
            if outcome.kind in ("ready", "needs_input"):
                screenshot = session.screenshot()
    except FormBlocked as exc:
        error = f"pagina non raggiungibile: {exc}"
    except Exception as exc:
        logger.exception("Candidatura %s: errore dell'agente", application.pk)
        error = f"{type(exc).__name__}: {str(exc)[:300]}"

    application = JobApplication.objects.filter(pk=application.pk).select_related("job", "user").first()
    if application is None:
        return "removed"
    common = {"fill_plan": state.plan, "steps": application.steps + state.steps,
              "ai_cost": application.ai_cost + state.cost, "progress_page": state.page}
    if application.status != Status.RUNNING:
        # L'utente ha segnato la candidatura a mano o l'ha rimossa nel frattempo.
        JobApplication.objects.filter(pk=application.pk).update(**common)
        return "superseded"
    if outcome is None:
        _finish(application, Status.FAILED, reason=Reason.ERROR, error=error, **common)
        _log(application, False, error)
        notify(application, "failed")
        return "failed"
    if outcome.kind == "needs_input":
        _save_screenshot(application, "form_screenshot", screenshot)
        _finish(application, Status.NEEDS_INPUT, pending_questions=outcome.questions, summary=summary, **common)
        notify(application, "needs_input")
    elif outcome.kind == "ready":
        _save_screenshot(application, "form_screenshot", screenshot)
        _finish(application, Status.READY, submit_button=outcome.submit_button, summary=summary, **common)
        notify(application, "ready")
    elif outcome.kind == "handoff":
        _finish(application, Status.MANUAL_REQUIRED, reason=outcome.reason, error=outcome.note, **common)
        notify(application, "manual")
    elif outcome.kind == "limit":
        _finish(application, Status.MANUAL_REQUIRED, reason=Reason.LIMIT, **common)
        notify(application, "manual")
    else:
        _finish(application, Status.FAILED, reason=Reason.ERROR, error=outcome.note, **common)
        notify(application, "failed")
    _log(application, outcome.kind in ("ready", "needs_input"), f"agente: {outcome.kind} {outcome.reason}".strip())
    return outcome.kind


def _submit(application):
    from apps.jobs.application import ApplicationMarkRejected, mark_application_done

    from .agent import submit
    from .browser import FormSession
    from .package import build_package

    started = _start(application, Status.SUBMITTING)
    if not started:
        return None
    if started == "attempted":
        _finish(application, Status.MANUAL_REQUIRED, reason=Reason.SUBMIT_UNVERIFIED, error="invio interrotto: nessun secondo clic")
        notify(application, "manual")
        _log(application, False, "invio: interrotto")
        return "unverified"
    package = build_package(application)
    result, errors, screenshot, error = "error", [], b"", ""
    try:
        with FormSession(application.form_url) as session:
            session.open()
            result, errors, screenshot = submit(session, package, application.fill_plan, application.submit_button)
    except Exception as exc:
        logger.exception("Candidatura %s: errore nell'invio", application.pk)
        error = f"{type(exc).__name__}: {str(exc)[:300]}"

    application = JobApplication.objects.filter(pk=application.pk).select_related("job", "user").first()
    if application is None:
        return "removed"
    if application.status != Status.SUBMITTING:
        return "superseded"
    if result == "submitted":
        with transaction.atomic():
            try:
                mark_application_done(application.job)
            except ApplicationMarkRejected:
                pass
            application.refresh_from_db()
            _save_screenshot(application, "confirmation_screenshot", screenshot)
            _finish(application, Status.SUBMITTED, submitted_at=application.submitted_at or timezone.now())
        notify(application, "submitted")
    elif result == "unverified":
        # Mai un secondo clic: l'utente controlla (email dell'azienda) e
        # conferma lui "L'ho già inviata".
        _save_screenshot(application, "confirmation_screenshot", screenshot)
        _finish(application, Status.MANUAL_REQUIRED, reason=Reason.SUBMIT_UNVERIFIED)
        notify(application, "manual")
    elif result == "rejected":
        _save_screenshot(application, "form_screenshot", screenshot)
        _finish(application, Status.FAILED, reason=Reason.ERROR, error="il sito ha rifiutato l'invio: " + " | ".join(errors)[:400])
        notify(application, "failed")
    elif result == "mismatch":
        # Il modulo è cambiato dalla conferma: si ricompila e si richiede
        # la conferma (nessun clic di invio fatto).
        from .services import enqueue

        _finish(application, Status.QUEUED, error="il modulo è cambiato: nuova compilazione")
        application.fill_plan = []
        application.save(update_fields=["fill_plan"])
        enqueue(application)
    else:
        _finish(application, Status.FAILED, reason=Reason.ERROR, error=error)
        notify(application, "failed")
    _log(application, result == "submitted", f"invio: {result}")
    return result


@shared_task
def dispatch_queued_applications():
    """Ogni 15 minuti (worker normale): manda al worker-apply le candidature
    in coda il cui giorno è arrivato (massimale giornaliero) e quelle il cui
    task si è perso; cancella screenshot e piani scaduti."""
    from .services import dispatch

    now = timezone.now()
    queued = JobApplication.objects.filter(status__in=(Status.QUEUED, Status.SUBMITTING), run_date__lte=timezone.localdate())
    sent = 0
    for application in queued:
        if application.dispatched_at is None or now - application.dispatched_at > LOST_DISPATCH_AFTER:
            sent += int(dispatch(application.pk))
    # Rete di sicurezza per l'avvio automatico (CV finito dopo il segnale).
    from .services import maybe_start

    for application in JobApplication.objects.filter(status=Status.TO_COMPLETE).exclude(form_url="").select_related("job", "user"):
        maybe_start(application)
    stuck = JobApplication.objects.filter(status=Status.RUNNING, started_at__lt=now - timedelta(hours=2))
    for application in stuck:
        _finish(application, Status.FAILED, reason=Reason.ERROR, error="compilazione interrotta")
    cleanup_old_files(now)
    return sent


def cleanup_old_files(now=None):
    now = now or timezone.now()
    sent_limit = now - timedelta(days=KEEP_SENT_DAYS)
    unsent_limit = now - timedelta(days=KEEP_UNSENT_DAYS)
    candidates = JobApplication.objects.exclude(form_screenshot="", confirmation_screenshot="", fill_plan=[])
    for application in candidates:
        sent = application.status in JobApplication.SENT_STATUSES
        reference = application.submitted_at if sent else application.updated_at
        if reference is None or application.status in JobApplication.AGENT_ACTIVE_STATUSES:
            continue
        if application.status in (Status.NEEDS_INPUT, Status.READY):
            continue
        if reference >= (sent_limit if sent else unsent_limit):
            continue
        for name in ("form_screenshot", "confirmation_screenshot"):
            field_file = getattr(application, name)
            if field_file:
                field_file.delete(save=False)
        JobApplication.objects.filter(pk=application.pk).update(form_screenshot="", confirmation_screenshot="", fill_plan=[])
