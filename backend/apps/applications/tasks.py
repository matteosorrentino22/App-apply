# Task dell'agente delle candidature (Sprint 91). `run_application` gira solo
# nel servizio `worker-apply` (coda "apply", concorrenza 1, vedi
# CELERY_TASK_ROUTES): un browser alla volta, e solo se il server ha memoria
# libera; altrimenti la candidatura resta "In coda" e riprova ogni minuto,
# fino a APPLY_QUEUE_MAX_WAIT_HOURS.
import logging
import threading
from datetime import timedelta
from urllib.parse import urlsplit

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import close_old_connections, transaction
from django.utils import timezone, translation
from django.utils.translation import gettext_lazy

from apps.jobs.models import Job, RunLog

from .credentials import saved_login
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
# Sprint 95: con un codice di verifica la pagina del modulo resta aperta
# nel worker al massimo per questo tempo per ogni attesa (codice, risposte,
# conferma dell'invio), controllando la risposta dell'utente ogni 3 secondi.
LIVE_WAIT_SECONDS = 600
LIVE_POLL_MS = 3000


def code_cache_key(application_id):
    # Il codice resta solo nella cache (Redis), mai nel database o nei log.
    return f"apply-code:{application_id}"

NOTIFICATIONS = {
    "needs_input": (gettext_lazy("Servono risposte"), gettext_lazy("Servono %(count)s risposte per la candidatura a %(company)s · %(title)s.")),
    # Sprint 95: codice di verifica con la pagina del modulo aperta.
    "needs_code": (gettext_lazy("Serve il codice di verifica"), gettext_lazy("Inserisci entro 10 minuti il codice che %(company)s ti ha appena mandato.")),
    "ready_live": (gettext_lazy("Candidatura pronta"), gettext_lazy("Candidatura pronta da inviare a %(company)s: conferma entro 10 minuti.")),
    "ready": (gettext_lazy("Candidatura pronta"), gettext_lazy("Candidatura pronta da inviare a %(company)s: controlla e conferma.")),
    "submitted": (gettext_lazy("Candidatura inviata"), gettext_lazy("Candidatura inviata a %(company)s.")),
    "manual": (gettext_lazy("Candidatura da fare a mano"), gettext_lazy("La candidatura a %(company)s va completata a mano: trovi tutto pronto nell'app.")),
    "failed": (gettext_lazy("Candidatura non riuscita"), gettext_lazy("La candidatura a %(company)s non è riuscita: puoi riprovare dall'app.")),
    # Sprint 92 (A35, `candidature-notifiche-link`): solo quando serve
    # un'azione dell'utente.
    "needs_link": (gettext_lazy("Serve il link"), gettext_lazy("Serve il link al modulo per la candidatura a %(company)s · %(title)s.")),
    "manual_reason": (gettext_lazy("Candidatura da fare a mano"), gettext_lazy("Candidatura a %(company)s da fare a mano: %(reason)s.")),
}
# Motivo breve nelle notifiche "da fare a mano" (Sprint 92).
SHORT_REASONS = {
    Reason.LOGIN_REQUIRED: gettext_lazy("il portale chiede un account"),
    Reason.CAPTCHA: gettext_lazy("il modulo chiede una verifica anti-robot"),
    Reason.SITE_BLOCKED: gettext_lazy("il sito non permette l'accesso al nostro assistente"),
    Reason.UNREADABLE: gettext_lazy("non riusciamo a leggere l'annuncio sul sito dell'azienda"),
    Reason.CERTIFICATE: gettext_lazy("il certificato di sicurezza del sito non è verificabile"),
    # Sprint 95.
    Reason.UNREACHABLE: gettext_lazy("il sito non risponde al nostro assistente"),
    Reason.POSTING_CLOSED: gettext_lazy("l'annuncio non è più disponibile"),
    Reason.LOGIN_REJECTED: gettext_lazy("il portale non ha accettato l'accesso salvato"),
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
    if kind == "manual" and application.reason in SHORT_REASONS:
        kind = "manual_reason"
    title, body = NOTIFICATIONS[kind]
    with translation.override(user.interface_language):
        values = {
            "count": len(application.pending_questions or []) or 1,
            "company": application.job.company or application.job.title,
            "title": application.job.title,
            "reason": str(SHORT_REASONS.get(application.reason, "")),
        }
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


def _db(function, *args):
    """Come `_in_thread`, ma restituisce il risultato (Sprint 95)."""
    result, error = [], []

    def target():
        try:
            result.append(function(*args))
        except Exception as exc:  # pragma: no cover - solo log
            error.append(exc)
        finally:
            close_old_connections()

    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if error:
        raise error[0]
    return result[0]


class LiveWait:
    """Sprint 95: attese dell'utente con la pagina del modulo aperta (dopo un
    codice di verifica). La candidatura mostra la domanda (o la conferma)
    come sempre; la risposta la legge il worker, che riprende nella stessa
    sessione. Il codice passa solo dalla cache, mai dal modello AI."""

    def __init__(self, application_id, session):
        self.application_id = application_id
        self.session = session

    def _poll(self, check, deadline):
        while timezone.now() < deadline:
            self.session.page.wait_for_timeout(LIVE_POLL_MS)
            found = _db(check)
            if found is not None:
                return found
        return _db(check)

    def __call__(self, kind, questions):
        deadline = timezone.now() + timedelta(seconds=LIVE_WAIT_SECONDS)
        questions = [{**q, "expires_at": deadline.isoformat()} for q in questions]
        seen = _db(_open_live_questions, self.application_id, questions, kind)
        if seen is None:
            return None
        found = self._poll(lambda: _take_live_answer(self.application_id, kind, seen), deadline)
        if found is None:
            _db(_close_live_wait, self.application_id)
        return found or None

    def confirm(self, submit_button, fields):
        """Pronta da inviare con la pagina aperta: True se l'utente conferma
        in tempo (la candidatura è già "Invio in corso", lock preso)."""
        deadline = timezone.now() + timedelta(seconds=LIVE_WAIT_SECONDS)
        if not _db(_open_live_ready, self.application_id, {**submit_button, "live_until": deadline.isoformat()}, fields):
            return False
        found = self._poll(lambda: _take_live_send(self.application_id), deadline)
        if found is None:
            found = _db(_take_live_send, self.application_id, True)
        return bool(found)


def _open_live_questions(application_id, questions, kind):
    application = JobApplication.objects.filter(pk=application_id, status=Status.RUNNING).select_related("job", "user").first()
    if application is None:
        return None
    cache.delete(code_cache_key(application_id))
    application.status = Status.NEEDS_INPUT
    application.pending_questions = questions
    application.save(update_fields=["status", "pending_questions", "updated_at"])
    notify(application, "needs_code" if kind == "code" else "needs_input")
    return len(application.user_answers or [])


def _take_live_answer(application_id, kind, seen):
    """Il codice (dalla cache) o le risposte nuove; False se la candidatura
    è stata fermata; None se l'utente non ha ancora risposto."""
    application = JobApplication.objects.filter(pk=application_id).first()
    if application is None or application.status not in (Status.NEEDS_INPUT, Status.RUNNING):
        return False
    if application.status != Status.RUNNING:
        return None
    if kind == "code":
        code = cache.get(code_cache_key(application_id))
        cache.delete(code_cache_key(application_id))
        return code or False
    return list(application.user_answers or [])[seen:] or False


def _close_live_wait(application_id):
    # Tempo scaduto: la domanda sparisce; l'esito lo scrive la fine del task.
    JobApplication.objects.filter(pk=application_id, status=Status.NEEDS_INPUT).update(
        status=Status.RUNNING, pending_questions=[], updated_at=timezone.now())
    cache.delete(code_cache_key(application_id))


def _open_live_ready(application_id, submit_button, fields):
    application = JobApplication.objects.filter(pk=application_id, status=Status.RUNNING).select_related("job", "user").first()
    if application is None:
        return False
    screenshot = fields.pop("screenshot", b"")
    for name, value in fields.items():
        setattr(application, name, value)
    application.status = Status.READY
    application.submit_button = submit_button
    application.link_kind = JobApplication.LinkKind.FORM
    _save_screenshot(application, "form_screenshot", screenshot)
    application.save()
    notify(application, "ready_live")
    return True


def _take_live_send(application_id, final=False):
    """L'utente ha premuto "Invia candidatura" (stato Invio in corso): il
    worker prende l'invio come `_start` (lock, `started_at`), così nessun
    altro task lo ripete. Allo scadere (`final`) una candidatura ancora
    pronta va in Non riuscita (tempo scaduto)."""
    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().filter(pk=application_id).first()
        if locked is None:
            return False
        if locked.status == Status.SUBMITTING:
            if locked.started_at and locked.queued_at and locked.started_at >= locked.queued_at:
                return False
            locked.started_at = timezone.now()
            locked.runs += 1
            locked.save(update_fields=["started_at", "runs", "updated_at"])
            return True
        if locked.status == Status.READY and not final:
            return None
        if locked.status == Status.READY:
            locked.status = Status.FAILED
            locked.reason = Reason.SESSION_EXPIRED
            locked.fill_plan, locked.submit_button = [], {}
            locked.finished_at = timezone.now()
            locked.save()
        return False


def _set_progress(application_id, page):
    JobApplication.objects.filter(pk=application_id).update(progress_page=page, updated_at=timezone.now())


def _save_screenshot(application, field_name, content):
    if not content:
        return
    field_file = getattr(application, field_name)
    if field_file:
        field_file.delete(save=False)
    field_file.save("screenshot.png", ContentFile(content), save=False)


def _tls_notes(session):
    """Sprint 93 (A36c): siti con la catena del certificato incompleta
    (completata dall'AIA o connessione non verificata) nel RunLog."""
    events = getattr(session, "tls_events", None) or []
    return "".join(f" · certificato {event['note']}" for event in events)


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
    if application.job.status == Job.Status.APPLICATION_DONE:
        # Sprint 94: job già inviato (anche segnato a mano): nessuna
        # compilazione né clic d'invio.
        _finish(application, Status.SUBMITTED, submitted_at=application.submitted_at or application.job.date_application_done or timezone.now())
        return "already_sent"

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
    from .agent import Agent, RunState, click_submit, fresh_plan
    from .browser import FormBlocked, FormSession
    from .package import build_package

    if not _start(application, Status.QUEUED):
        return None
    package = build_package(application)
    if package.cv is None:
        _finish(application, Status.TO_COMPLETE, error="CV mancante")
        return "no_cv"
    previous_plan = fresh_plan(list(application.fill_plan or []), package.text)
    state = RunState()
    outcome, error, screenshot = None, "", b""
    unreachable = False
    session = None
    live_result = None
    try:
        with FormSession(application.form_url) as session:
            session.open()
            waiter = LiveWait(application.pk, session)
            agent = Agent(
                session, package, state=state, user_id=application.user_id,
                on_progress=lambda page: _in_thread(_set_progress, application.pk, page),
                wait_for_user=waiter,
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
            if outcome.kind == "ready" and state.live:
                # Sprint 95: pagina aperta con un codice di verifica: la
                # conferma si aspetta qui e il clic d'invio è in questa
                # sessione (una nuova chiederebbe un altro codice).
                fields = {"fill_plan": state.plan, "summary": summary, "steps": application.steps + state.steps,
                          "ai_cost": application.ai_cost + state.cost, "progress_page": state.page, "screenshot": screenshot}
                if waiter.confirm(outcome.submit_button, fields):
                    live_result = click_submit(session, agent, outcome.submit_button)
                else:
                    live_result = "expired"
    except FormBlocked as exc:
        error = f"pagina non raggiungibile: {exc.detail or exc}"
        unreachable = exc.unreachable
    except Exception as exc:
        logger.exception("Candidatura %s: errore dell'agente", application.pk)
        error = f"{type(exc).__name__}: {str(exc)[:300]}"

    application = JobApplication.objects.filter(pk=application.pk).select_related("job", "user").first()
    if application is None:
        return "removed"
    if live_result == "expired":
        # Tempo scaduto per la conferma (Non riuscita, piano azzerato) o
        # candidatura fermata dall'utente nel frattempo.
        if application.status == Status.FAILED and application.reason == Reason.SESSION_EXPIRED:
            notify(application, "failed")
            _log(application, False, "agente: conferma non arrivata entro il tempo, pagina chiusa" + _tls_notes(session))
            return "session_expired"
        return "superseded"
    if live_result is not None:
        result, errors, shot = live_result
        if result == "mismatch":
            result, error = "error", "il pulsante d'invio non c'è più nella pagina"
        return _submit_outcome(application, result, errors, shot, error, session)
    common = {"fill_plan": state.plan, "steps": application.steps + state.steps,
              "ai_cost": application.ai_cost + state.cost, "progress_page": state.page}
    if outcome is not None and outcome.kind in ("ready", "needs_input"):
        # Sprint 93: partita dall'annuncio, la compilazione ha trovato il
        # modulo: ora è un modulo vero (bollino Automatica).
        common["link_kind"] = JobApplication.LinkKind.FORM
    tls = _tls_notes(session)
    if application.status != Status.RUNNING:
        # L'utente ha segnato la candidatura a mano o l'ha rimossa nel frattempo.
        JobApplication.objects.filter(pk=application.pk).update(**common)
        return "superseded"
    if outcome is None and unreachable:
        # Sprint 95: il sito non risponde al nostro server (connessione
        # rifiutata o scaduta): non è un errore nostro, la fa l'utente.
        _finish(application, Status.MANUAL_REQUIRED, reason=Reason.UNREACHABLE, error=error, **common)
        _log(application, False, error + tls)
        notify(application, "manual")
        return "unreachable"
    if outcome is None:
        _finish(application, Status.FAILED, reason=Reason.ERROR, error=error, **common)
        _log(application, False, error + tls)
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
    elif outcome.kind == "expired":
        # Sprint 95: codice o risposte non arrivati entro il tempo con la
        # pagina aperta: si riparte da capo (nuovo codice) solo con Riprova.
        _finish(application, Status.FAILED, reason=Reason.SESSION_EXPIRED, **{**common, "fill_plan": []})
        notify(application, "failed")
    else:
        _finish(application, Status.FAILED, reason=Reason.ERROR, error=outcome.note, **common)
        notify(application, "failed")
    _log(application, outcome.kind in ("ready", "needs_input"), f"agente: {outcome.kind} {outcome.reason}".strip() + tls)
    return outcome.kind


def _submit(application):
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
    session = None
    try:
        with FormSession(application.form_url) as session:
            session.open()
            result, errors, screenshot = submit(session, package, application.fill_plan, application.submit_button,
                                               user_id=application.user_id)
    except Exception as exc:
        logger.exception("Candidatura %s: errore nell'invio", application.pk)
        error = f"{type(exc).__name__}: {str(exc)[:300]}"

    application = JobApplication.objects.filter(pk=application.pk).select_related("job", "user").first()
    return _submit_outcome(application, result, errors, screenshot, error, session)


def _submit_outcome(application, result, errors, screenshot, error, session):
    from apps.jobs.application import ApplicationMarkRejected, mark_application_done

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
    elif result == "not_clicked":
        # Sprint 95: il pulsante era coperto e il clic non è mai partito:
        # nessun invio, si può riprovare.
        _save_screenshot(application, "form_screenshot", screenshot)
        _finish(application, Status.FAILED, reason=Reason.ERROR, error="il clic d'invio non è partito: un elemento della pagina copre il pulsante")
        notify(application, "failed")
    elif result == "captcha":
        # Sprint 95: prova anti-robot visibile all'invio, nessuna richiesta
        # d'invio partita: la candidatura la completa l'utente.
        _save_screenshot(application, "form_screenshot", screenshot)
        _finish(application, Status.MANUAL_REQUIRED, reason=Reason.CAPTCHA, error="verifica anti-robot all'invio: candidatura non partita")
        notify(application, "manual")
    elif result == "next_step":
        # Sprint 95 (R16): dopo il clic confermato il portale ha aperto un altro
        # passo del modulo: non è inviata. Il clic entra nel piano come passo
        # ("continue") e con Riprova la compilazione continua da lì fino alla
        # pagina d'invio vera, con una nuova conferma.
        step = {"op": "click", "key": application.submit_button.get("key", ""), "label": application.submit_button.get("label", ""),
                "page": application.progress_page, "continue": True}
        _save_screenshot(application, "form_screenshot", screenshot)
        _finish(application, Status.FAILED, reason=Reason.NEXT_STEP,
                error="dopo il clic il portale ha aperto un altro passo del modulo: candidatura non ancora inviata",
                fill_plan=list(application.fill_plan or []) + [step], submit_button={})
        notify(application, "failed")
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
    _log(application, result == "submitted", f"invio: {result}" + _tls_notes(session))
    return result


# --- Sprint 92: ricerca del link al modulo ---------------------------------

LinkState = JobApplication.LinkState
OUTCOME_REASONS = {"account": Reason.LOGIN_REQUIRED, "captcha": Reason.CAPTCHA, "blocked": Reason.SITE_BLOCKED,
                   "unreadable": Reason.UNREADABLE, "closed": Reason.POSTING_CLOSED}


@shared_task(bind=True)
def find_form_link(self, application_id):
    """Cerca il link al modulo (o controlla quello incollato dall'utente) nel
    worker-apply, con lo stesso controllo della memoria della compilazione."""
    application = JobApplication.objects.filter(pk=application_id).select_related("job", "user").first()
    if application is None or application.link_state not in (LinkState.SEARCHING, LinkState.CHECKING):
        return None
    free = free_memory_mb()
    if free is not None and free < settings.APPLY_MIN_FREE_MEMORY_MB:
        waited = timezone.now() - (application.link_requested_at or timezone.now())
        if waited > timedelta(hours=settings.APPLY_QUEUE_MAX_WAIT_HOURS):
            _link_not_found(application, "memoria insufficiente per 24 ore")
            return "server_busy"
        JobApplication.objects.filter(pk=application_id).update(dispatched_at=timezone.now())
        self.apply_async(args=[application_id], countdown=MEMORY_RETRY_SECONDS)
        return "waiting_memory"
    return _search_link(application)


def _site_for(job):
    from .link_finder import CareerSite
    from .models import CompanyCareerSite, company_key

    entry = CompanyCareerSite.objects.filter(company_key=company_key(job.company)).first()
    if entry is None or not entry.is_fresh() or not (entry.careers_url or entry.ats_url):
        return entry, CareerSite()
    return entry, CareerSite(careers_url=entry.careers_url, ats=entry.ats, ats_url=entry.ats_url, origin="fixed" if entry.fixed else "cache")


def _save_site(job, entry, site, result, user_link):
    from .browser import ats_name
    from .models import CompanyCareerSite, company_key

    if entry is not None and entry.fixed:
        return
    now = timezone.now()
    if user_link:
        # Il dominio di un link dell'utente che porta a un modulo valido
        # aggiorna la cache dell'azienda.
        if result.outcome != "form":
            return
        parts = urlsplit(result.url)
        host = (parts.hostname or "").lower()
        values = {"source": CompanyCareerSite.Source.USER_LINK, "checked_at": now, "company": job.company[:255]}
        if ats_name(host):
            values.update(ats=ats_name(host), ats_url=f"{parts.scheme}://{host}/")
        else:
            values.update(careers_url=f"{parts.scheme}://{host}/", ats="", ats_url="")
    elif site.changed or (entry is None and result.google_queries):
        values = {"source": CompanyCareerSite.Source.SEARCH, "checked_at": now, "company": job.company[:255],
                  "careers_url": site.careers_url[:1000], "ats": site.ats[:60], "ats_url": site.ats_url[:1000]}
    else:
        return
    CompanyCareerSite.objects.update_or_create(company_key=company_key(job.company), defaults=values)


def _search_link(application):
    from .link_finder import JobInfo, LinkFinder, google_allowed
    from .models import FormLinkSearch

    job = application.job
    user_link = application.link_state == LinkState.CHECKING
    entry, site = _site_for(job)
    finder = LinkFinder(
        JobInfo(company=job.company, title=job.title, location=job.location, description=job.description),
        site=site, google=(not user_link) and google_allowed(), user_id=application.user_id,
    )
    result = finder.find(user_url=application.form_url if user_link else "")
    seconds = finder.seconds()
    _save_site(job, entry, site, result, user_link)

    application = JobApplication.objects.filter(pk=application.pk).select_related("job", "user").first()
    search = FormLinkSearch.objects.create(
        application=application, company=job.company[:255], outcome=result.outcome, strategy=result.strategy,
        careers_from=site.origin, confidence=result.confidence, system=result.system[:60],
        form_host=(urlsplit(result.url).hostname or "")[:255],
        steps=min(result.steps, 32000), seconds=seconds, google_queries=result.google_queries,
        apify_cost=result.apify_cost, ai_cost=result.ai_cost, note=result.note[:1000],
        certificate=result.certificate[:16],
    )
    if application is None or application.link_state not in (LinkState.SEARCHING, LinkState.CHECKING):
        # Candidatura rimossa o segnata a mano nel frattempo.
        return "superseded"
    if result.outcome in ("form", "posting") and result.certificate == "unverified":
        # Sprint 93 (A36c): pagina letta senza poter verificare il
        # certificato: l'agente non ci manda CV e dati, la fa l'utente.
        _apply_link_result(application, result, Status.MANUAL_REQUIRED, Reason.CERTIFICATE)
        notify(application, "manual")
    elif result.outcome in ("form", "posting"):
        # "posting" (Sprint 93): annuncio trovato ma modulo non visto; la
        # compilazione parte dall'annuncio, senza il bollino Automatica.
        _apply_link_result(application, result, Status.TO_COMPLETE, "")
        from .services import maybe_start

        maybe_start(application)
    elif result.outcome == "account" and saved_login(application.user_id, result.url):
        # Sprint 95 (strada A): il portale chiede un account e l'utente ha
        # salvato l'accesso per quel sito: la compilazione parte.
        _apply_link_result(application, result, Status.TO_COMPLETE, "")
        from .services import maybe_start

        maybe_start(application)
    elif result.outcome in OUTCOME_REASONS:
        _apply_link_result(application, result, Status.MANUAL_REQUIRED, OUTCOME_REASONS[result.outcome])
        notify(application, "manual")
    elif user_link and result.outcome == "error":
        # Il link dell'utente non si è potuto controllare: lo si prova a
        # compilare lo stesso (la compilazione passa a mano se non riesce).
        _apply_link_result(application, result, Status.TO_COMPLETE, "", url=application.form_url)
        from .services import maybe_start

        maybe_start(application)
    else:
        _link_not_found(application, result.note, site.careers_url)
    _log_link(application, search)
    return result.outcome


def _apply_link_result(application, result, status, reason, url=None):
    url = url or result.url or application.form_url
    application.form_url = url[:2000]
    application.form_host = (urlsplit(url).hostname or "").lower()[:255]
    application.form_system = result.system[:60]
    application.link_kind = result.link_kind if result.url and url == result.url else ""
    application.careers_url = ""
    application.status = status
    application.reason = reason
    application.link_state = LinkState.DONE
    application.error = result.note[:500]
    application.save()


def _link_not_found(application, note, careers_url=""):
    from .link_finder import LOGIN_PATH_RE

    application.status = Status.NEEDS_LINK
    application.reason = ""
    application.form_url = application.form_host = application.form_system = application.link_kind = ""
    # Sprint 93 (`candidatura-serve-link-sito`): il sito carriere noto si
    # mostra all'utente, mai una pagina di login.
    path = urlsplit(careers_url or "").path or ""
    application.careers_url = "" if LOGIN_PATH_RE.search(path) else (careers_url or "")[:2000]
    application.link_state = LinkState.DONE
    application.error = (note or "")[:500]
    application.save()
    notify(application, "needs_link")


def _log_link(application, search):
    now = timezone.now()
    RunLog.objects.create(
        task_type=RunLog.TaskType.JOB_APPLICATION, user=application.user, job=application.job,
        status=RunLog.Status.SUCCESS if search.outcome == "form" else RunLog.Status.FAILURE,
        message=f"link al modulo: {search.outcome} {search.strategy}".strip()[:1000],
        started_at=application.link_requested_at or now, finished_at=now,
    )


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
    # Sprint 92: ricerche del link il cui task si è perso.
    from .services import dispatch_link_search

    searching = JobApplication.objects.filter(link_state__in=(LinkState.SEARCHING, LinkState.CHECKING))
    for application in searching:
        if application.dispatched_at is None or now - application.dispatched_at > LOST_DISPATCH_AFTER:
            sent += int(dispatch_link_search(application.pk))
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
