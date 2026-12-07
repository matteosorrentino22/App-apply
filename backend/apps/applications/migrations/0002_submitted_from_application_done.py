from django.db import migrations


def create_submitted(apps, schema_editor):
    """Sprint 90 (A30): i job già segnati "Candidatura fatta" compaiono tra le
    candidature Inviate, con la data di invio presa da
    `Job.date_application_done` (per tutti i piani: la sezione è visibile solo
    a Executive)."""
    Job = apps.get_model("jobs", "Job")
    JobApplication = apps.get_model("applications", "JobApplication")
    existing = set(JobApplication.objects.values_list("job_id", flat=True))
    rows = [
        JobApplication(
            user_id=job.user_id, job_id=job.pk, status="submitted", origin="manual_mark",
            submitted_at=job.date_application_done,
        )
        for job in Job.objects.filter(status="application_done").only("pk", "user_id", "date_application_done")
        if job.pk not in existing
    ]
    JobApplication.objects.bulk_create(rows, batch_size=500)


def remove_migrated(apps, schema_editor):
    apps.get_model("applications", "JobApplication").objects.filter(origin="manual_mark").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("applications", "0001_initial"),
        ("jobs", "0026_job_apply_type"),
    ]

    operations = [migrations.RunPython(create_submitted, remove_migrated)]
