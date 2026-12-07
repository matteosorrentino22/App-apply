from django.conf import settings
from django.db import models

# Candidature (Sprint 90, SPEC-DELTA A29–A31, A33): solo piano Executive.
# Gli stati della candidatura sono distinti dai tre stati del job: il job
# passa a "Candidatura fatta" solo quando l'utente conferma l'invio.

MAX_CUSTOM_ANSWERS = 50
MAX_LINKS = 5
MAX_WORK_AUTHORIZATIONS = 10


class ApplicationAnswers(models.Model):
    """Risposte standard (una scheda per utente), compilate una volta e
    copiate nei moduli di candidatura. Nello Sprint 90 non vanno all'AI.
    I **dati sensibili** (categorie protette, domande EEO) si salvano solo con
    il consenso esplicito separato (`sensitive_consent_at`); revocando il
    consenso si cancellano. Dati personali: informativa 1.3, export,
    cancellazione con l'account."""

    class YesNo(models.TextChoices):
        UNSET = "", "—"
        YES = "yes", "Sì"
        NO = "no", "No"

    class Relocation(models.TextChoices):
        UNSET = "", "—"
        YES = "yes", "Sì"
        NO = "no", "No"
        MAYBE = "maybe", "Da valutare"

    class SensitiveChoice(models.TextChoices):
        PREFER_NOT = "", "Preferisco non rispondere"
        YES = "yes", "Sì"
        NO = "no", "No"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="application_answers")
    # [{country, status: yes / no / needs_permit}]
    work_authorizations = models.JSONField(default=list, blank=True)
    visa_sponsorship = models.CharField(max_length=3, choices=YesNo.choices, blank=True, default="")
    expected_salary = models.CharField(max_length=80, blank=True, default="")
    current_salary = models.CharField(max_length=80, blank=True, default="")
    notice_period = models.CharField(max_length=80, blank=True, default="")
    relocation = models.CharField(max_length=5, choices=Relocation.choices, blank=True, default="")
    travel = models.CharField(max_length=40, blank=True, default="")
    preferred_work_mode = models.CharField(max_length=10, blank=True, default="")
    address = models.CharField(max_length=255, blank=True, default="")
    links = models.JSONField(default=list, blank=True)
    driving_license = models.CharField(max_length=60, blank=True, default="")
    how_heard = models.CharField(max_length=100, blank=True, default="LinkedIn")
    future_selections_consent = models.CharField(max_length=3, choices=YesNo.choices, blank=True, default="")
    # Dati sensibili: vuoti ("Preferisco non rispondere") senza consenso.
    sensitive_consent_at = models.DateTimeField(null=True, blank=True)
    protected_category = models.CharField(max_length=3, choices=SensitiveChoice.choices, blank=True, default="")
    eeo_gender = models.CharField(max_length=60, blank=True, default="")
    eeo_ethnicity = models.CharField(max_length=60, blank=True, default="")
    eeo_disability = models.CharField(max_length=60, blank=True, default="")
    eeo_veteran = models.CharField(max_length=60, blank=True, default="")
    # [{question, answer}]
    custom_answers = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    SENSITIVE_FIELDS = ("protected_category", "eeo_gender", "eeo_ethnicity", "eeo_disability", "eeo_veteran")

    @property
    def is_complete(self):
        """Campi obbligatori di §5 della proposta."""
        return bool(
            self.work_authorizations and self.visa_sponsorship and self.expected_salary
            and self.notice_period and self.relocation
        )

    def __str__(self):
        return f"Risposte standard ({self.user})"


class JobApplication(models.Model):
    """Una candidatura per job (OneToOne: guardia di concorrenza naturale)."""

    class Status(models.TextChoices):
        TO_COMPLETE = "to_complete", "Da completare"
        MANUAL_REQUIRED = "manual_required", "Da fare a mano"
        SUBMITTED = "submitted", "Inviata"
        INTERVIEW = "interview", "Colloquio"
        OFFER = "offer", "Offerta"
        REJECTED = "rejected", "Rifiutata"

    class Origin(models.TextChoices):
        # Creata dalla sezione Candidature (swipe o "Candidati").
        APPLICATIONS = "applications", "Candidature"
        # Creata segnando "Candidatura fatta" dal dettaglio, o dalla
        # migrazione dei job già segnati (Sprint 90).
        MANUAL_MARK = "manual_mark", "Candidatura fatta"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="job_applications")
    job = models.OneToOneField("jobs.Job", on_delete=models.CASCADE, related_name="application")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TO_COMPLETE)
    origin = models.CharField(max_length=20, choices=Origin.choices, default=Origin.APPLICATIONS)
    cover_letter_skipped = models.BooleanField(default=False)
    # Data di invio (dalla migrazione: `Job.date_application_done`).
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    SENT_STATUSES = (Status.SUBMITTED, Status.INTERVIEW, Status.OFFER, Status.REJECTED)

    class Meta:
        ordering = ["-updated_at", "-pk"]

    def __str__(self):
        return f"Candidatura {self.get_status_display()} — {self.job}"
