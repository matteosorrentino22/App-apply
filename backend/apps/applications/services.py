from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.jobs.models import Job

from .credentials import saved_login
from .models import MAX_CUSTOM_ANSWERS, ApplicationAnswers, JobApplication

# Azioni di una candidatura (Sprint 90, SPEC-DELTA A31): calcolate, non
# salvate. Dallo Sprint 91 (A32) l'ultima azione è la compilazione
# automatica: appena risposte standard e CV sono pronti la candidatura va
# "In coda" e l'agente (worker-apply) la compila; l'invio a mano resta per
# Easy Apply, login, captcha e moduli non compilabili ("Da fare a mano").

Status = JobApplication.Status
Reason = JobApplication.Reason
LinkState = JobApplication.LinkState

# Motivi per cui la candidatura resta a mano anche dopo "Annulla candidatura".
MANUAL_SITE_REASONS = (Reason.LOGIN_REQUIRED, Reason.CAPTCHA, Reason.SITE_BLOCKED, Reason.USER_CHOICE, Reason.UNREACHABLE, Reason.POSTING_CLOSED,
                       Reason.LOGIN_REJECTED)
# Sprint 95 (strada A): con un accesso salvato per il sito si può riprovare.
LOGIN_REASONS = (Reason.LOGIN_REQUIRED, Reason.LOGIN_REJECTED)


class ApplicationsNotAvailable(Exception):
    """Candidature solo per il piano Executive (A29)."""


def ensure_available(user):
    if not user.has_applications:
        raise ApplicationsNotAvailable(_("Le candidature sono incluse nel piano Executive."))


class SendLocked(ValueError):
    """Sprint 94: nessuna nuova compilazione né invio (doppio invio)."""


def awaiting_confirmation(application):
    """Invio partito ma non confermato dal sito: si aspetta la risposta
    dell'utente a "È arrivata l'email di conferma?"."""
    return application.status == Status.MANUAL_REQUIRED and application.reason == Reason.SUBMIT_UNVERIFIED


def already_sent(application):
    return application.status in JobApplication.SENT_STATUSES or application.job.status == Job.Status.APPLICATION_DONE


def ensure_not_sent(application):
    """Sprint 94: dopo un invio non confermato, o con il job già inviato,
    nessuna nuova compilazione né invio della stessa candidatura (anche con
    un link incollato di nuovo) finché l'utente non risponde."""
    if awaiting_confirmation(application):
        raise SendLocked(_("Prima dicci se è arrivata l'email di conferma dell'azienda."))
    if already_sent(application):
        raise SendLocked(_("Questa candidatura risulta già inviata."))


def answers_for(user):
    return ApplicationAnswers.objects.filter(user=user).first()


def uses_agent(application):
    """Candidature che l'agente compila: modulo esterno trovato (dallo
    Sprint 92 dalla ricerca del link o dal link dell'utente) senza account.
    È il bollino "Automatica"."""
    return (
        bool(application.form_url)
        and application.status not in (Status.MANUAL_REQUIRED, Status.NEEDS_LINK)
        and application.link_state not in (LinkState.SEARCHING, LinkState.CHECKING)
    )


def agent_route(application):
    """Candidature esterne che passano dalla ricerca del link e dall'agente
    (anche mentre il modulo si cerca)."""
    return (
        uses_agent(application)
        or application.link_state in (LinkState.SEARCHING, LinkState.CHECKING)
        or application.status in (Status.QUEUED, Status.RUNNING, Status.NEEDS_INPUT, Status.READY, Status.SUBMITTING)
    )


def actions(application, answers=None):
    """Elenco ordinato delle azioni con lo stato di ognuna."""
    job = application.job
    answers = answers if answers is not None else answers_for(application.user)
    cv_generating = bool(job.cv_generation_active)
    has_cv = job.cv_documents.exists()
    has_cover = job.cover_letter_documents.exists()
    sent = application.status in JobApplication.SENT_STATUSES
    items = [
        {"key": "answers", "done": bool(answers and answers.is_complete)},
        {"key": "cv", "done": has_cv and not cv_generating, "generating": cv_generating},
    ]
    if agent_route(application):
        # Sprint 91: la cover letter si chiede solo se il modulo la vuole
        # (domanda dell'agente); l'ultima azione è la compilazione. Sprint 92:
        # primo passo "Modulo sul sito dell'azienda" (cercato o in controllo).
        searching = application.link_state in (LinkState.SEARCHING, LinkState.CHECKING)
        items.insert(0, {"key": "form_link", "done": not searching, "generating": searching, "state": application.link_state})
        items.append({"key": "agent", "done": sent, "status": application.status})
    else:
        items.append({"key": "cover_letter", "done": has_cover or application.cover_letter_skipped, "skipped": application.cover_letter_skipped and not has_cover})
        items.append({"key": "send", "done": sent})
    return items


def pending_count(action_list, application=None):
    """Azioni che l'utente deve ancora fare (un CV in generazione o l'agente
    al lavoro non contano: vanno avanti da soli). Con "Servono risposte"
    conta ogni domanda, con "Pronta da inviare" la conferma."""
    count = 0
    if application is not None and application.status == Status.NEEDS_LINK:
        # Sprint 92: incollare il link (o "La faccio a mano") è l'azione.
        return 1
    for action in action_list:
        if action["done"] or action.get("generating"):
            continue
        if action["key"] == "agent":
            status = action.get("status")
            if status == Status.NEEDS_INPUT and application is not None:
                count += max(1, len(application.pending_questions or []))
            elif status in (Status.READY, Status.FAILED):
                count += 1
            continue
        count += 1
    return count


def manual_reason(application):
    if application.reason:
        return application.reason
    if application.job.apply_type == Job.ApplyType.EASY_APPLY:
        return "easy_apply"
    return "no_agent"


def create_application(user, job):
    """Swipe a destra o "Candidati" (A30). Se la candidatura esiste già la
    restituisce (doppio tocco). Gli Easy Apply sono subito "Da fare a mano";
    per le candidature esterne parte in background la ricerca del link al
    modulo (Sprint 92, A35), in parallelo alla generazione del CV."""
    ensure_available(user)
    with transaction.atomic():
        Job.objects.select_for_update().get(pk=job.pk)
        existing = JobApplication.objects.filter(job=job).first()
        if existing is not None:
            return existing, False
        reason = ""
        if job.status == Job.Status.APPLICATION_DONE:
            status = Status.SUBMITTED
        elif job.apply_type == Job.ApplyType.EASY_APPLY:
            status, reason = Status.MANUAL_REQUIRED, Reason.EASY_APPLY
        elif job.apply_type != Job.ApplyType.EXTERNAL:
            status, reason = Status.MANUAL_REQUIRED, Reason.NOT_EXTERNAL
        else:
            status = Status.TO_COMPLETE
        application = JobApplication.objects.create(
            user=user, job=job, status=status, reason=reason,
            submitted_at=job.date_application_done if status == Status.SUBMITTED else None,
        )
        if status == Status.TO_COMPLETE:
            start_link_search(application)
    return application, True


def start_link_search(application, user_url=""):
    """Ricerca del link (o controllo del link dell'utente) nel worker-apply.
    Con la ricerca spenta la candidatura va subito in "Serve il link"."""
    from urllib.parse import urlsplit

    ensure_not_sent(application)
    application.reason = ""
    application.link_kind = ""
    application.link_requested_at = timezone.now()
    application.dispatched_at = None
    if user_url:
        application.form_url = user_url
        application.form_host = (urlsplit(user_url).hostname or "").lower()[:255]
        application.form_system = ""
        application.status = Status.TO_COMPLETE
        application.link_state = LinkState.CHECKING
    elif not settings.LINK_SEARCH_ENABLED:
        application.status = Status.NEEDS_LINK
        application.link_state = LinkState.DONE
    else:
        application.form_url = application.form_host = application.form_system = ""
        application.status = Status.TO_COMPLETE
        application.link_state = LinkState.SEARCHING
    application.save()
    if application.link_state != LinkState.DONE:
        transaction.on_commit(lambda: dispatch_link_search(application.pk))
    return application


def dispatch_link_search(application_id):
    from .tasks import find_form_link

    if not JobApplication.objects.filter(pk=application_id, link_state__in=(LinkState.SEARCHING, LinkState.CHECKING)).exists():
        return False
    JobApplication.objects.filter(pk=application_id).update(dispatched_at=timezone.now())
    try:
        find_form_link.delay(application_id)
    except Exception:
        # Coda non raggiungibile: la riprende il task periodico.
        JobApplication.objects.filter(pk=application_id).update(dispatched_at=None)
        return False
    return True


def set_form_link(application, url):
    """"Usa questo link" (`candidatura-serve-link`): link pubblico e non di
    LinkedIn; l'agente lo controlla e lo classifica."""
    from .form_link import is_linkedin_url, valid_form_url

    url = (url or "").strip()
    if application.status not in (Status.NEEDS_LINK, Status.MANUAL_REQUIRED, Status.TO_COMPLETE) or application.link_state in (
        LinkState.SEARCHING, LinkState.CHECKING,
    ) or application.job.apply_type == Job.ApplyType.EASY_APPLY:
        raise ValueError(_("Adesso non puoi cambiare il link di questa candidatura."))
    if is_linkedin_url(url):
        raise InvalidFormLink(_("È un link di LinkedIn: serve la pagina del modulo sul sito dell'azienda."))
    if not valid_form_url(url):
        raise InvalidFormLink(_("Il link non è valido: copia l'indirizzo completo della pagina del modulo (https://…)."))
    return start_link_search(application, user_url=url)


def do_it_by_hand(application):
    """"La faccio a mano" da "Serve il link"."""
    if application.status != Status.NEEDS_LINK:
        raise ValueError(_("Questa candidatura non sta aspettando un link."))
    application.status = Status.MANUAL_REQUIRED
    application.reason = Reason.USER_CHOICE
    application.save(update_fields=["status", "reason", "updated_at"])
    return application


class InvalidFormLink(ValueError):
    """Link incollato non accettato (errore sotto il campo)."""


def agent_prerequisites_met(application):
    job = application.job
    answers = answers_for(application.user)
    return (
        application.status == Status.TO_COMPLETE
        and bool(application.form_url)
        and application.link_state not in (LinkState.SEARCHING, LinkState.CHECKING)
        and bool(answers and answers.is_complete)
        and job.cv_documents.exists()
        and not job.cv_generation_active
        and application.user.has_applications
        and job.status != Job.Status.APPLICATION_DONE
    )


def maybe_start(application):
    """Mette in coda la candidatura appena risposte standard e CV sono
    pronti (A32). Chiamata dopo ogni passo che può completarli."""
    if agent_prerequisites_met(application):
        enqueue(application, first=True)
        return True
    return False


def maybe_start_for_user(user):
    for application in JobApplication.objects.filter(user=user, status=Status.TO_COMPLETE).exclude(form_url="").select_related("job", "user"):
        maybe_start(application)


def maybe_start_for_job(job):
    application = JobApplication.objects.filter(job=job, status=Status.TO_COMPLETE).select_related("job", "user").first()
    if application is not None:
        maybe_start(application)


def _run_date(user, today):
    """Primo giorno con posto nel massimale giornaliero dell'agente: oltre
    APPLY_DAILY_LIMIT le candidature aspettano in coda i giorni dopo."""
    limit = max(1, settings.APPLY_DAILY_LIMIT)
    day = today
    while JobApplication.objects.filter(user=user, run_date=day).count() >= limit:
        day += timedelta(days=1)
    return day


def enqueue(application, first=False):
    """In coda: il massimale giornaliero conta la candidatura una volta sola
    (alla prima messa in coda); riprese e riprova no."""
    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().select_related("job").get(pk=application.pk)
        ensure_not_sent(locked)
        if first and locked.run_date is None:
            locked.run_date = _run_date(locked.user, timezone.localdate())
        elif locked.run_date is None:
            locked.run_date = timezone.localdate()
        locked.status = Status.QUEUED
        locked.queued_at = timezone.now()
        locked.dispatched_at = None
        locked.error = ""
        locked.save(update_fields=["run_date", "status", "queued_at", "dispatched_at", "error", "updated_at"])
    application.refresh_from_db()
    transaction.on_commit(lambda: dispatch(application.pk))
    return application


def dispatch(application_id):
    """Manda al worker-apply le candidature in coda il cui giorno è
    arrivato. Le altre le riprende il task periodico."""
    from .tasks import run_application

    application = JobApplication.objects.filter(pk=application_id).first()
    if application is None or application.status not in (Status.QUEUED, Status.SUBMITTING):
        return False
    if application.status == Status.QUEUED and application.run_date and application.run_date > timezone.localdate():
        return False
    JobApplication.objects.filter(pk=application_id).update(dispatched_at=timezone.now())
    try:
        run_application.delay(application_id)
    except Exception:
        # Coda non raggiungibile: resta in coda, la riprende il task
        # periodico (dispatched_at azzerato).
        JobApplication.objects.filter(pk=application_id).update(dispatched_at=None)
        return False
    return True


def answer_questions(application, answers, save_ids=()):
    """"Invia le risposte e riprendi": le risposte valgono per questa
    candidatura; con "Salva tra le risposte standard" finiscono anche nelle
    risposte personalizzate. Poi la candidatura torna in coda."""
    if application.status != Status.NEEDS_INPUT:
        raise ValueError(_("La candidatura non sta aspettando risposte."))
    questions = {q["id"]: q for q in application.pending_questions or []}
    if any(q.get("expires_at") for q in questions.values()):
        return _answer_live(application, questions, answers, save_ids)
    given = _given_answers(application, questions, answers, save_ids)
    _store_answers(application, given)
    application.pending_questions = []
    application.save(update_fields=["user_answers", "pending_questions", "updated_at"])
    return enqueue(application)


def _given_answers(application, questions, answers, save_ids):
    given = []
    for item in answers:
        question = questions.get(item.get("id"))
        value = str(item.get("answer", "")).strip()[:1000]
        if question is None or question.get("kind") == "cover_letter":
            continue
        if not value:
            raise ValueError(_("Rispondi a tutte le domande."))
        given.append({"question": question["label"], "field": question.get("field_label", ""), "answer": value, "save": question["id"] in save_ids})
    required = [q for q in questions.values() if q.get("kind") != "cover_letter"]
    if len(given) < len(required):
        raise ValueError(_("Rispondi a tutte le domande."))
    if any(q.get("kind") == "cover_letter" for q in questions.values()) and not application.job.cover_letter_documents.exists():
        raise ValueError(_("Il modulo chiede una cover letter: generala prima di riprendere."))
    return given


def _store_answers(application, given):
    to_save = [g for g in given if g["save"]]
    if to_save:
        stored, _created = ApplicationAnswers.objects.get_or_create(user=application.user)
        custom = list(stored.custom_answers or [])
        for g in to_save:
            custom = [c for c in custom if c.get("question") != g["question"]]
            custom.append({"question": g["question"][:300], "answer": g["answer"]})
        stored.custom_answers = custom[-MAX_CUSTOM_ANSWERS:]
        stored.save(update_fields=["custom_answers", "updated_at"])
    application.user_answers = [
        *(application.user_answers or []),
        *({"question": g["question"], "field": g["field"], "answer": g["answer"]} for g in given),
    ][-50:]


def _live_expired(deadline):
    from django.utils.dateparse import parse_datetime

    moment = parse_datetime(deadline or "")
    return moment is None or timezone.now() >= moment


def _answer_live(application, questions, answers, save_ids):
    """Sprint 95: risposte (o codice di verifica) mentre il worker tiene
    aperta la pagina del modulo: il worker le legge e riprende nella stessa
    sessione, senza rimettere in coda. Il codice va solo nella cache, per
    il tempo dell'attesa: mai nel database, nei log o al modello AI."""
    from django.core.cache import cache

    from .tasks import LIVE_WAIT_SECONDS, code_cache_key

    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().select_related("job", "user").get(pk=application.pk)
        if locked.status != Status.NEEDS_INPUT or locked.pending_questions != application.pending_questions:
            raise ValueError(_("La candidatura non sta aspettando risposte."))
        if any(_live_expired(q.get("expires_at")) for q in questions.values()):
            raise ValueError(_("Il tempo per rispondere è scaduto: la pagina del modulo è stata chiusa."))
        code = next((q for q in questions.values() if q.get("kind") == "code"), None)
        if code is not None:
            value = next((str(item.get("answer", "")).strip() for item in answers if item.get("id") == code["id"]), "")
            if not value:
                raise ValueError(_("Scrivi il codice di verifica."))
            cache.set(code_cache_key(locked.pk), value[:20], LIVE_WAIT_SECONDS)
        else:
            _store_answers(locked, _given_answers(locked, questions, answers, save_ids))
        locked.status = Status.RUNNING
        locked.pending_questions = []
        locked.save(update_fields=["status", "user_answers", "pending_questions", "updated_at"])
    application.refresh_from_db()
    return application


def confirm_send(application):
    """"Invia candidatura" (A32): il clic finale lo fa il worker, dopo questa
    conferma, ricompilando il modulo dal piano salvato."""
    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().select_related("job").get(pk=application.pk)
        if locked.status != Status.READY:
            raise ValueError(_("La candidatura non è pronta da inviare."))
        ensure_not_sent(locked)
        live_until = (locked.submit_button or {}).get("live_until")
        if live_until and _live_expired(live_until):
            raise ValueError(_("Il tempo per confermare è scaduto: la pagina del modulo è stata chiusa."))
        locked.status = Status.SUBMITTING
        locked.queued_at = timezone.now()
        # Sprint 95: con la pagina aperta il clic lo fa il worker che la
        # tiene (lock in `tasks._take_live_send`), nessun nuovo task.
        locked.dispatched_at = timezone.now() if live_until else None
        locked.save(update_fields=["status", "queued_at", "dispatched_at", "updated_at"])
    if not live_until:
        transaction.on_commit(lambda: dispatch(locked.pk))
    return locked


def cancel_agent(application):
    """"Annulla" su una candidatura pronta, in coda o con domande: l'agente
    si ferma e la candidatura resta da fare a mano, con il pacchetto."""
    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().get(pk=application.pk)
        if locked.status not in (Status.QUEUED, Status.NEEDS_INPUT, Status.READY, Status.FAILED):
            raise ValueError(_("La candidatura non si può annullare adesso."))
        locked.status = Status.MANUAL_REQUIRED
        locked.reason = Reason.CANCELLED
        locked.pending_questions = []
        locked.save(update_fields=["status", "reason", "pending_questions", "updated_at"])
    return locked


def retry(application):
    """"Riprova": una candidatura non riuscita torna in coda; una senza link
    al modulo (Sprint 91) rifà la ricerca del link (Sprint 92)."""
    if application.status == Status.FAILED:
        return enqueue(application)
    if application.status == Status.MANUAL_REQUIRED and application.reason == Reason.NO_FORM_LINK:
        with transaction.atomic():
            return start_link_search(application)
    if (application.status == Status.MANUAL_REQUIRED and application.reason in LOGIN_REASONS
            and application.form_url and saved_login(application.user_id, application.form_url)):
        return enqueue(application)
    raise ValueError(_("Questa candidatura non si può riprovare."))


def remove_application(application):
    """Swipe a sinistra o Annulla: la candidatura sparisce, il job resta com'è
    (un CV già generato o in generazione resta sul job). Sprint 94: non dopo
    un invio non confermato (una candidatura nuova sullo stesso job
    ripartirebbe da capo, con un secondo invio)."""
    if awaiting_confirmation(application):
        raise SendLocked(_("Prima dicci se è arrivata l'email di conferma dell'azienda."))
    application.delete()


def confirmation_not_received(application):
    """"È arrivata l'email di conferma?" → No (Sprint 94): la candidatura
    risulta Non riuscita e si può riprovare."""
    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().get(pk=application.pk)
        if not awaiting_confirmation(locked):
            raise ValueError(_("La candidatura non sta aspettando questa risposta."))
        locked.status = Status.FAILED
        locked.reason = Reason.NOT_RECEIVED
        locked.error = ""
        locked.save(update_fields=["status", "reason", "error", "updated_at"])
    return locked


@transaction.atomic
def confirm_submitted(application):
    """"Hai inviato la candidatura?" → Sì (A33): candidatura Inviata e job in
    "Candidatura fatta" (se non lo era già)."""
    from apps.jobs.application import ApplicationMarkRejected, mark_application_done

    locked = JobApplication.objects.select_for_update().get(pk=application.pk)
    try:
        mark_application_done(locked.job)
    except ApplicationMarkRejected:
        pass
    locked.status = JobApplication.Status.SUBMITTED
    locked.submitted_at = locked.submitted_at or timezone.now()
    locked.save(update_fields=["status", "submitted_at", "updated_at"])
    return locked


def set_outcome(application, status):
    """Dopo l'invio: Inviata / Colloquio / Offerta / Rifiutata."""
    if application.status not in JobApplication.SENT_STATUSES:
        raise ValueError(_("La candidatura non è ancora stata inviata."))
    application.status = status
    application.save(update_fields=["status", "updated_at"])
    return application


def on_application_marked(job):
    """"Candidatura fatta" segnata a mano dal dettaglio (tutti i piani): la
    candidatura risulta Inviata, così compare tra le Inviate (A30)."""
    application = JobApplication.objects.filter(job=job).first()
    if application is None:
        JobApplication.objects.create(
            user=job.user, job=job, status=JobApplication.Status.SUBMITTED,
            origin=JobApplication.Origin.MANUAL_MARK, submitted_at=job.date_application_done,
        )
    elif application.status not in JobApplication.SENT_STATUSES:
        application.status = JobApplication.Status.SUBMITTED
        application.submitted_at = job.date_application_done
        application.save(update_fields=["status", "submitted_at", "updated_at"])


def on_application_undone(job):
    """"Annulla candidatura" dal dettaglio: una candidatura nata dalla
    segnatura a mano sparisce; una nata dalla sezione torna da completare."""
    application = JobApplication.objects.filter(job=job).first()
    if application is None:
        return
    if application.origin == JobApplication.Origin.MANUAL_MARK:
        application.delete()
        return
    if application.reason in MANUAL_SITE_REASONS:
        application.status = Status.MANUAL_REQUIRED
    elif application.form_url:
        application.status, application.reason = Status.TO_COMPLETE, ""
    elif job.apply_type == Job.ApplyType.EXTERNAL and application.link_state == LinkState.DONE:
        application.status, application.reason = Status.NEEDS_LINK, ""
    elif job.apply_type == Job.ApplyType.EASY_APPLY:
        application.status, application.reason = Status.MANUAL_REQUIRED, Reason.EASY_APPLY
    else:
        application.status = Status.MANUAL_REQUIRED
        application.reason = application.reason if application.reason in (Reason.NO_FORM_LINK, Reason.NOT_EXTERNAL) else Reason.NOT_EXTERNAL
    application.submitted_at = None
    application.save(update_fields=["status", "reason", "submitted_at", "updated_at"])
