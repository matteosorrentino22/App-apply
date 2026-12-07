from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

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

    class Meta:
        model = JobApplication
        fields = [
            "id", "job", "status", "origin", "cover_letter_skipped", "submitted_at", "created_at", "updated_at",
            "actions", "pending_actions", "manual_reason",
        ]

    def _actions(self, obj):
        cache = self.context.setdefault("_actions", {})
        if obj.pk not in cache:
            cache[obj.pk] = services.actions(obj, self.context.get("answers"))
        return cache[obj.pk]

    def get_actions(self, obj):
        return self._actions(obj)

    def get_pending_actions(self, obj):
        return services.pending_count(self._actions(obj))

    def get_manual_reason(self, obj):
        return services.manual_reason(obj)


class OutcomeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[s.value for s in JobApplication.SENT_STATUSES])
