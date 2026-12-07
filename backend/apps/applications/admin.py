from django.contrib import admin

from .models import ApplicationAnswers, JobApplication


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    # Sprint 91: motivo, sito del modulo, passi e costo AI dell'agente.
    list_display = ("job", "user", "status", "reason", "form_host", "run_date", "steps", "ai_cost", "submitted_at", "updated_at")
    list_filter = ("status", "reason", "origin")
    raw_id_fields = ("job", "user")
    readonly_fields = ("queued_at", "dispatched_at", "started_at", "finished_at", "runs", "steps", "ai_cost", "error")


@admin.register(ApplicationAnswers)
class ApplicationAnswersAdmin(admin.ModelAdmin):
    # Nessun dato sensibile nell'elenco.
    list_display = ("user", "updated_at", "has_sensitive_consent")
    raw_id_fields = ("user",)

    @admin.display(description="Consenso dati sensibili", boolean=True)
    def has_sensitive_consent(self, obj):
        return obj.sensitive_consent_at is not None
