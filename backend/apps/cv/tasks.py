from celery import shared_task

from apps.jobs.models import Job

from .manual_generation import run_background_cv_generation


@shared_task
def generate_cv_in_background(job_id, charge_mode):
    """Sprint 90: generazione del CV di una candidatura nel worker (la quota o
    il credito sono già stati riservati nella richiesta)."""
    job = Job.objects.filter(pk=job_id).select_related("user").first()
    if job is None:
        return None
    document = run_background_cv_generation(job, charge_mode)
    return document.pk if document else None
