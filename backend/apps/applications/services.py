from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.jobs.models import Job

from .models import ApplicationAnswers, JobApplication

# Azioni di una candidatura (Sprint 90, SPEC-DELTA A31): calcolate, non
# salvate. Nello Sprint 90, finché non c'è l'agente, ogni candidatura si invia
# a mano (A33): l'ultima azione è "Invia" con il pacchetto pronto.


class ApplicationsNotAvailable(Exception):
    """Candidature solo per il piano Executive (A29)."""


def ensure_available(user):
    if not user.has_applications:
        raise ApplicationsNotAvailable(_("Le candidature sono incluse nel piano Executive."))


def answers_for(user):
    return ApplicationAnswers.objects.filter(user=user).first()


def actions(application, answers=None):
    """Elenco ordinato delle azioni con lo stato di ognuna."""
    job = application.job
    answers = answers if answers is not None else answers_for(application.user)
    cv_generating = bool(job.cv_generation_active)
    has_cv = job.cv_documents.exists()
    has_cover = job.cover_letter_documents.exists()
    sent = application.status in JobApplication.SENT_STATUSES
    return [
        {"key": "answers", "done": bool(answers and answers.is_complete)},
        {"key": "cv", "done": has_cv and not cv_generating, "generating": cv_generating},
        {"key": "cover_letter", "done": has_cover or application.cover_letter_skipped, "skipped": application.cover_letter_skipped and not has_cover},
        {"key": "send", "done": sent},
    ]


def pending_count(action_list):
    """Azioni che l'utente deve ancora fare (un CV in generazione non conta:
    si spunta da solo)."""
    return sum(1 for a in action_list if not a["done"] and not a.get("generating"))


def manual_reason(application):
    if application.job.apply_type == Job.ApplyType.EASY_APPLY:
        return "easy_apply"
    return "no_agent"


@transaction.atomic
def create_application(user, job):
    """Swipe a destra o "Candidati" (A30). Se la candidatura esiste già la
    restituisce (doppio tocco). Gli Easy Apply sono subito "Da fare a mano"."""
    ensure_available(user)
    Job.objects.select_for_update().get(pk=job.pk)
    existing = JobApplication.objects.filter(job=job).first()
    if existing is not None:
        return existing, False
    status = (
        JobApplication.Status.SUBMITTED
        if job.status == Job.Status.APPLICATION_DONE
        else JobApplication.Status.MANUAL_REQUIRED
        if job.apply_type == Job.ApplyType.EASY_APPLY
        else JobApplication.Status.TO_COMPLETE
    )
    application = JobApplication.objects.create(
        user=user, job=job, status=status,
        submitted_at=job.date_application_done if status == JobApplication.Status.SUBMITTED else None,
    )
    return application, True


def remove_application(application):
    """Swipe a sinistra o Annulla: la candidatura sparisce, il job resta com'è
    (un CV già generato o in generazione resta sul job)."""
    application.delete()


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
    else:
        application.status = (
            JobApplication.Status.MANUAL_REQUIRED
            if job.apply_type == Job.ApplyType.EASY_APPLY
            else JobApplication.Status.TO_COMPLETE
        )
        application.submitted_at = None
        application.save(update_fields=["status", "submitted_at", "updated_at"])
