from django.db import migrations

NAME = "Candidature in coda (ogni 15 minuti)"


def add_schedule(apps, schema_editor):
    # Sprint 91: manda al worker-apply le candidature in coda il cui giorno è
    # arrivato (massimale giornaliero) o il cui task si è perso, e cancella
    # screenshot e piani scaduti (apps.applications.tasks).
    IntervalSchedule = apps.get_model("django_celery_beat", "IntervalSchedule")
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
    schedule, _ = IntervalSchedule.objects.get_or_create(every=15, period="minutes")
    PeriodicTask.objects.update_or_create(
        name=NAME,
        defaults={"interval": schedule, "task": "apps.applications.tasks.dispatch_queued_applications", "enabled": True},
    )


def remove_schedule(apps, schema_editor):
    apps.get_model("django_celery_beat", "PeriodicTask").objects.filter(name=NAME).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("applications", "0003_agent"),
        ("django_celery_beat", "0019_alter_periodictasks_options"),
    ]

    operations = [migrations.RunPython(add_schedule, remove_schedule)]
