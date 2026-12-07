from django.contrib import admin

from .models import ApplicationAnswers, JobApplication


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    list_display = ("job", "user", "status", "origin", "submitted_at", "updated_at")
    list_filter = ("status", "origin")
    raw_id_fields = ("job", "user")


@admin.register(ApplicationAnswers)
class ApplicationAnswersAdmin(admin.ModelAdmin):
    # Nessun dato sensibile nell'elenco.
    list_display = ("user", "updated_at", "has_sensitive_consent")
    raw_id_fields = ("user",)

    @admin.display(description="Consenso dati sensibili", boolean=True)
    def has_sensitive_consent(self, obj):
        return obj.sensitive_consent_at is not None
