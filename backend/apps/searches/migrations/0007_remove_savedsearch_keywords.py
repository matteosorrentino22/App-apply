from django.db import migrations


class Migration(migrations.Migration):
    """Sprint 87 (A22): `keywords` sostituito da `items` (la proprietà
    `SavedSearch.keywords` resta per compatibilità: il primo elemento)."""

    dependencies = [
        ("searches", "0006_merge_compact_searches"),
    ]

    operations = [
        migrations.RemoveField(model_name="savedsearch", name="keywords"),
    ]
