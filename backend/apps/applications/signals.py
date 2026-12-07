# Sprint 91: la candidatura parte da sola appena il CV del job è pronto
# (generato in background, dal dettaglio o dall'editor), e gli screenshot si
# cancellano dal disco insieme alla candidatura (account, job, rimozione).
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.accounts.signals import _delete_file_after_commit
from apps.cv.models import CVDocument

from .models import JobApplication


@receiver(post_save, sender=CVDocument)
def start_application_when_cv_ready(sender, instance, created, **kwargs):
    if not created:
        return
    from .services import maybe_start_for_job

    job = instance.job
    transaction.on_commit(lambda: maybe_start_for_job(job))


@receiver(post_delete, sender=JobApplication)
def delete_application_screenshots(sender, instance, **kwargs):
    _delete_file_after_commit(instance.form_screenshot)
    _delete_file_after_commit(instance.confirmation_screenshot)
