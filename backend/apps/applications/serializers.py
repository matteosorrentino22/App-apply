from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from apps.common.files import signed_application_screenshot_url
from apps.jobs.serializers import JobSerializer

from . import services
from .models import MAX_CUSTOM_ANSWERS, MAX_LINKS, MAX_WORK_AUTHORIZATIONS, ApplicationAnswers, JobApplication


class WorkAuthorizationSerializer(serializers.Serializer):
    country = serializers.CharField(max_length=100)
    status = serializers.ChoiceField(choices=["yes", "no", "needs_permit"])


class CustomAnswerSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=300)
    answer = serializers.CharField(max_length=1000, allow_blank=True)


class ApplicationAnswersSerializer(serializers.ModelSerializer):
    """Risposte standard (Sprint 90, A31). `sensitive_consent` (sì/no) decide
    se i dati sensibili si salvano: senza consenso restano vuoti
    ("Preferisco non rispondere") e la revoca li cancella."""

    work_authorizations = WorkAuthorizationSerializer(many=True, required=False)
    links = serializers.ListField(child=serializers.URLField(max_length=300), required=False, max_length=MAX_LINKS)
    custom_answers = CustomAnswerSerializer(many=True, required=False)
    sensitive_consent = serializers.BooleanField(required=False, write_only=True)
    is_complete = serializers.BooleanField(read_only=True)
    has_sensitive_consent = serializers.SerializerMethodField()

    class Meta:
        model = ApplicationAnswers
        fields = [
            "work_authorizations", "visa_sponsorship", "expected_salary", "current_salary", "notice_period",
            "relocation", "travel", "preferred_work_mode", "address", "links", "driving_license", "how_heard",
            "future_selections_consent", "protected_category", "eeo_gender", "eeo_ethnicity", "eeo_disability",
            "eeo_veteran", "custom_answers", "sensitive_consent", "has_sensitive_consent", "is_complete", "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def get_has_sensitive_consent(self, obj):
        return obj.sensitive_consent_at is not None

    def validate_work_authorizations(self, value):
        if len(value) > MAX_WORK_AUTHORIZATIONS:
            raise serializers.ValidationError(_("Al massimo %(max)s paesi.") % {"max": MAX_WORK_AUTHORIZATIONS})
        return value

    def validate_custom_answers(self, value):
        if len(value) > MAX_CUSTOM_ANSWERS:
            raise serializers.ValidationError(_("Al massimo %(max)s risposte personalizzate.") % {"max": MAX_CUSTOM_ANSWERS})
        return value

    def save(self, **kwargs):
        consent = self.validated_data.pop("sensitive_consent", None)
        instance = super().save(**kwargs)
        if consent is True and instance.sensitive_consent_at is None:
            instance.sensitive_consent_at = timezone.now()
            instance.save(update_fields=["sensitive_consent_at"])
        if consent is False or (consent is None and instance.sensitive_consent_at is None):
            # Senza consenso i dati sensibili non si conservano.
            for field in ApplicationAnswers.SENSITIVE_FIELDS:
                setattr(instance, field, "")
            instance.sensitive_consent_at = None
            instance.save(update_fields=[*ApplicationAnswers.SENSITIVE_FIELDS, "sensitive_consent_at"])
        return instance


class JobApplicationSerializer(serializers.ModelSerializer):
    job = JobSerializer(read_only=True)
    actions = serializers.SerializerMethodField()
    pending_actions = serializers.SerializerMethodField()
    manual_reason = serializers.SerializerMethodField()
    # Sprint 91: stato dell'agente.
    ats = serializers.SerializerMethodField()
    uses_agent = serializers.SerializerMethodField()
    form_screenshot_url = serializers.SerializerMethodField()
    confirmation_screenshot_url = serializers.SerializerMethodField()
    starts_later = serializers.SerializerMethodField()

    class Meta:
        model = JobApplication
        fields = [
            "id", "job", "status", "origin", "cover_letter_skipped", "submitted_at", "created_at", "updated_at",
            "actions", "pending_actions", "manual_reason",
            "form_url", "form_host", "ats", "uses_agent", "pending_questions", "summary", "progress_page",
            "run_date", "starts_later", "form_screenshot_url", "confirmation_screenshot_url",
            # Sprint 92: ricerca del link e bollino "Automatica".
            "link_state", "automatic",
            # Sprint 93: tipo del link (modulo o annuncio) e sito carriere
            # noto in "Serve il link".
            "link_kind", "careers_url",
            # Sprint 95: scadenza dell'attesa con la pagina del modulo aperta.
            "live_until",
        ]

    automatic = serializers.SerializerMethodField()
    live_until = serializers.SerializerMethodField()

    def get_live_until(self, obj):
        if obj.status == JobApplication.Status.NEEDS_INPUT:
            return next((q["expires_at"] for q in obj.pending_questions or [] if q.get("expires_at")), None)
        if obj.status == JobApplication.Status.READY:
            return (obj.submit_button or {}).get("live_until")
        return None

    def get_ats(self, obj):
        from .browser import ats_name

        return obj.form_system or ats_name(obj.form_host)

    def get_automatic(self, obj):
        # Sprint 93: una pagina non riconosciuta come modulo (solo
        # l'annuncio) non ha mai il bollino.
        return services.uses_agent(obj) and obj.link_kind != JobApplication.LinkKind.POSTING

    def get_uses_agent(self, obj):
        return services.uses_agent(obj)

    def get_starts_later(self, obj):
        return bool(obj.status == JobApplication.Status.QUEUED and obj.run_date and obj.run_date > timezone.localdate())

    def get_form_screenshot_url(self, obj):
        return signed_application_screenshot_url(obj, "form_screenshot")

    def get_confirmation_screenshot_url(self, obj):
        return signed_application_screenshot_url(obj, "confirmation_screenshot")

    def _actions(self, obj):
        cache = self.context.setdefault("_actions", {})
        if obj.pk not in cache:
            cache[obj.pk] = services.actions(obj, self.context.get("answers"))
        return cache[obj.pk]

    def get_actions(self, obj):
        return self._actions(obj)

    def get_pending_actions(self, obj):
        return services.pending_count(self._actions(obj), obj)

    def get_manual_reason(self, obj):
        return services.manual_reason(obj)


class OutcomeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[s.value for s in JobApplication.SENT_STATUSES])


class QuestionAnswerSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=10)
    answer = serializers.CharField(max_length=1000, allow_blank=True)


class AnswerQuestionsSerializer(serializers.Serializer):
    answers = QuestionAnswerSerializer(many=True, max_length=20)
    save = serializers.ListField(child=serializers.CharField(max_length=10), required=False, max_length=20)


class FormLinkSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=2000, trim_whitespace=True)
