import apps.accounts.models
from django.db import migrations, models


class Migration(migrations.Migration):
    """Sprint 87 (A27): gli utenti già registrati partono da 0 e vedono il
    pop-up delle novità; chi si registra dopo parte dalla versione in vigore
    (default del modello)."""

    dependencies = [
        ("accounts", "0012_enable_auto_collection_for_pro"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="news_dismissed_version",
            field=models.PositiveSmallIntegerField(default=0),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="user",
            name="news_dismissed_version",
            field=models.PositiveSmallIntegerField(default=apps.accounts.models.current_news_version),
        ),
    ]
