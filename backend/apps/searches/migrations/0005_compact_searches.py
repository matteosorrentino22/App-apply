from django.conf import settings
from django.db import migrations, models


def copy_keywords_to_items(apps, schema_editor):
    SavedSearch = apps.get_model("searches", "SavedSearch")
    for search in SavedSearch.objects.all():
        search.items = [search.keywords] if search.keywords else []
        search.save(update_fields=["items"])


def copy_items_to_keywords(apps, schema_editor):
    SavedSearch = apps.get_model("searches", "SavedSearch")
    for search in SavedSearch.objects.all():
        search.keywords = (search.items[0] if search.items else "")[:255]
        search.save(update_fields=["keywords"])


class Migration(migrations.Migration):
    """Sprint 87 (A22): campi delle ricerche compatte e copia di `keywords` in
    `items`. L'unione delle ricerche (0006) e la rimozione di `keywords`
    (0007) stanno in migrazioni separate: su PostgreSQL modificare la tabella
    nella stessa transazione in cui si cancellano righe collegate fallisce
    ("pending trigger events", visto sulla copia dei dati di produzione)."""

    dependencies = [
        ("searches", "0004_multi_city_work_mode_job_wish"),
    ]

    operations = [
        migrations.AddField(model_name="savedsearch", name="name", field=models.CharField(blank=True, default="", max_length=100)),
        migrations.AddField(model_name="savedsearch", name="items", field=models.JSONField(default=list)),
        migrations.AddField(model_name="savedsearch", name="whole_country", field=models.BooleanField(default=False)),
        migrations.AlterField(model_name="savedsearch", name="keywords", field=models.CharField(blank=True, default="", max_length=255)),
        migrations.RunPython(copy_keywords_to_items, copy_items_to_keywords),
    ]
