import uuid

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
    copiate nei moduli di candidatura; dallo Sprint 91 le usa anche l'agente
    che compila i moduli. I **dati sensibili** (categorie protette, domande EEO) si salvano solo con
    il consenso esplicito separato (`sensitive_consent_at`); revocando il
    consenso si cancellano. Dati personali: informativa 1.4, export,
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


def application_screenshot_upload_to(instance, filename):
    # Nome casuale come gli altri file degli utenti (apps/common/files.py).
    return f"application_screenshots/{uuid.uuid4().hex}.png"


class JobApplication(models.Model):
    """Una candidatura per job (OneToOne: guardia di concorrenza naturale).
    Dallo Sprint 91 (SPEC-DELTA A32) l'agente compila i moduli esterni:
    In coda → In compilazione → Servono risposte / Pronta da inviare → Invio
    in corso → Inviata. Il clic finale lo fa il backend, solo dopo la
    conferma dell'utente."""

    class Status(models.TextChoices):
        TO_COMPLETE = "to_complete", "Da completare"
        QUEUED = "queued", "In coda"
        RUNNING = "running", "In compilazione"
        NEEDS_INPUT = "needs_input", "Servono risposte"
        READY = "ready_to_submit", "Pronta da inviare"
        # Sprint 92 (A35): l'agente non ha trovato il modulo, serve il link
        # dall'utente (o "La faccio a mano").
        NEEDS_LINK = "needs_link", "Serve il link"
        SUBMITTING = "submitting", "Invio in corso"
        FAILED = "failed", "Non riuscita"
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

    class LinkKind(models.TextChoices):
        NONE = "", "—"
        FORM = "form", "Modulo"
        POSTING = "posting", "Annuncio"

    class Reason(models.TextChoices):
        # Perché una candidatura è "Da fare a mano" o "Non riuscita".
        NONE = "", "—"
        EASY_APPLY = "easy_apply", "Easy Apply di LinkedIn"
        NO_FORM_LINK = "no_form_link", "Link al modulo non trovato"
        NOT_EXTERNAL = "not_external", "Tipo di candidatura non indicato"
        LOGIN_REQUIRED = "login_required", "Il sito chiede un accesso"
        # Sprint 92: il sito risponde 403/429 o con una pagina di verifica.
        SITE_BLOCKED = "site_blocked", "Il sito blocca l'assistente"
        # Sprint 93: annuncio trovato ma pagina vuota o illeggibile (senza blocco).
        UNREADABLE = "unreadable", "Annuncio non leggibile"
        # Sprint 93: catena del certificato non verificabile neanche con
        # l'AIA: la pagina si legge ma non ci mandiamo i dati dell'utente.
        CERTIFICATE = "certificate", "Certificato del sito non verificabile"
        # Sprint 95: il sito non risponde al nostro server (connessione
        # rifiutata o scaduta) e l'annuncio chiuso.
        UNREACHABLE = "unreachable", "Il sito non risponde"
        POSTING_CLOSED = "posting_closed", "Annuncio chiuso"
        USER_CHOICE = "user_choice", "Scelta dell'utente"
        CAPTCHA = "captcha", "Verifica anti-robot"
        ASSESSMENT = "assessment", "Test o colloquio registrato"
        UNSUPPORTED = "unsupported", "Modulo non compilabile"
        CANCELLED = "cancelled", "Annullata dall'utente"
        SUBMIT_UNVERIFIED = "submit_unverified", "Invio non confermato dal sito"
        # Sprint 94: dopo un invio non confermato l'utente dice che l'email di
        # conferma non è arrivata: la candidatura si può riprovare.
        NOT_RECEIVED = "not_received", "Email di conferma non arrivata"
        SERVER_BUSY = "server_busy", "Server occupato per 24 ore"
        # Sprint 95: codice di verifica, risposte o conferma non arrivati in
        # tempo con la pagina del modulo aperta.
        SESSION_EXPIRED = "session_expired", "Tempo scaduto con la pagina aperta"
        # Sprint 95 (Parte 4, strada A): il portale non ha accettato l'accesso
        # salvato dall'utente (un solo tentativo per compilazione).
        LOGIN_REJECTED = "login_rejected", "Accesso salvato non accettato"
        # Sprint 95 (R16): dopo il clic confermato il portale ha aperto un altro
        # passo del modulo (non inviata): con Riprova la compilazione continua.
        NEXT_STEP = "next_step", "Altro passo del modulo dopo il clic"
        LIMIT = "limit", "Rete di sicurezza superata"
        ERROR = "error", "Errore tecnico"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="job_applications")
    job = models.OneToOneField("jobs.Job", on_delete=models.CASCADE, related_name="application")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TO_COMPLETE)
    origin = models.CharField(max_length=20, choices=Origin.choices, default=Origin.APPLICATIONS)
    cover_letter_skipped = models.BooleanField(default=False)
    # Data di invio (dalla migrazione: `Job.date_application_done`).
    submitted_at = models.DateTimeField(null=True, blank=True)

    class LinkState(models.TextChoices):
        # Sprint 92 (A35): ricerca del link al modulo.
        NONE = "", "—"
        SEARCHING = "searching", "Lo stiamo cercando"
        CHECKING = "checking", "Link dell'utente in controllo"
        DONE = "done", "Ricerca finita"

    # Link al modulo dell'azienda: dallo Sprint 92 lo cerca l'agente
    # (`link_finder.py`) o lo incolla l'utente; per le candidature "Da fare a
    # mano" è il link diretto al modulo (o al sito carriere se il sito blocca).
    form_url = models.URLField(max_length=2000, blank=True, default="")
    form_host = models.CharField(max_length=255, blank=True, default="")
    # Sistema del modulo (ATS riconosciuto dall'host, o vuoto: sito proprio).
    form_system = models.CharField(max_length=60, blank=True, default="")
    link_state = models.CharField(max_length=10, choices=LinkState.choices, blank=True, default="")
    link_requested_at = models.DateTimeField(null=True, blank=True)
    # Sprint 93 (A36b): che cosa è `form_url` ("form" il modulo, "posting"
    # l'annuncio: modulo non ancora visto) e il sito carriere conosciuto,
    # mostrato in "Serve il link". Mai una pagina carriere chiamata "modulo".
    link_kind = models.CharField(max_length=10, choices=LinkKind.choices, blank=True, default="")
    careers_url = models.CharField(max_length=2000, blank=True, default="")
    reason = models.CharField(max_length=20, choices=Reason.choices, blank=True, default="")
    # Piano di compilazione per la ripresa e l'invio (§7.2 della proposta):
    # [{page, op, key, label, value, source, document}] e, per pagina, il
    # pulsante per andare avanti ({page, op: "next", key, label}).
    fill_plan = models.JSONField(default=list, blank=True)
    # Pulsante di invio individuato dall'agente: {key, label}.
    submit_button = models.JSONField(default=dict, blank=True)
    # Riepilogo campo → valore → fonte mostrato prima della conferma.
    summary = models.JSONField(default=list, blank=True)
    # Domande per l'utente: [{id, label, kind, options, required}].
    pending_questions = models.JSONField(default=list, blank=True)
    # Risposte date dall'utente per questa candidatura: [{question, answer}].
    user_answers = models.JSONField(default=list, blank=True)
    progress_page = models.PositiveSmallIntegerField(default=0)
    form_screenshot = models.FileField(upload_to=application_screenshot_upload_to, blank=True)
    confirmation_screenshot = models.FileField(upload_to=application_screenshot_upload_to, blank=True)
    # Giorno (Europe/Rome) su cui la candidatura conta nel massimale
    # giornaliero dell'agente; oltre il massimale si mette in coda per i
    # giorni successivi.
    run_date = models.DateField(null=True, blank=True)
    queued_at = models.DateTimeField(null=True, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    runs = models.PositiveSmallIntegerField(default=0)
    steps = models.PositiveIntegerField(default=0)
    ai_cost = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    error = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    SENT_STATUSES = (Status.SUBMITTED, Status.INTERVIEW, Status.OFFER, Status.REJECTED)
    # Stati in cui l'agente lavora (o aspetta il suo turno).
    AGENT_ACTIVE_STATUSES = (Status.QUEUED, Status.RUNNING, Status.SUBMITTING)

    class Meta:
        ordering = ["-updated_at", "-pk"]

    def __str__(self):
        return f"Candidatura {self.get_status_display()} — {self.job}"


class PortalCredential(models.Model):
    """Sprint 95 (Parte 4, strada A): accesso a un portale salvato
    dall'utente (per sito). Utente e password sono cifrati con Fernet
    (`credentials.py`, chiave solo nel .env) e non vanno mai nei log, in
    RunLog, in Langfuse o al modello AI: l'accesso lo scrive il sistema."""

    class Result(models.TextChoices):
        NONE = "", "Mai usato"
        OK = "ok", "Accesso riuscito"
        REJECTED = "rejected", "Accesso non accettato"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="portal_credentials")
    # Sito del portale (vale anche per i suoi sottodomini).
    host = models.CharField(max_length=253)
    username = models.TextField()
    password = models.TextField()
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_result = models.CharField(max_length=10, choices=Result.choices, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["host"]
        constraints = [models.UniqueConstraint(fields=["user", "host"], name="portal_credential_user_host")]

    def __str__(self):
        return self.host


def company_key(name):
    """Chiave della cache per azienda: nome senza forma giuridica,
    minuscolo, solo lettere e cifre."""
    import re
    import unicodedata

    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[®™]", " ", text)
    text = re.sub(r"\b(ag|sa|gmbh|sarl|s a|ltd|inc|llc|plc|spa|srl|kg|se|group|holding|international|switzerland|schweiz|suisse|svizzera)\b", " ", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())[:255]


class CompanyCareerSite(models.Model):
    """Cache per azienda (Sprint 92, A35): sito carriere e ATS a cui rimanda,
    condivisi tra tutti gli utenti (nessun dato degli utenti). Le voci
    "fisse" sono la lista dei grandi portali, modificabile da Admin: non
    scadono e la ricerca non le sovrascrive."""

    class Source(models.TextChoices):
        SEARCH = "search", "Ricerca Google"
        USER_LINK = "user_link", "Link incollato da un utente"
        FIXED = "fixed", "Lista fissa (Admin)"

    company_key = models.CharField(max_length=255, unique=True)
    company = models.CharField(max_length=255)
    careers_url = models.URLField(max_length=1000, blank=True, default="")
    ats = models.CharField(max_length=60, blank=True, default="")
    ats_url = models.URLField(max_length=1000, blank=True, default="")
    fixed = models.BooleanField(default=False, help_text="Lista fissa dei grandi portali: non scade e non viene sovrascritta.")
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.SEARCH)
    checked_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["company"]
        verbose_name = "sito carriere (cache per azienda)"
        verbose_name_plural = "siti carriere (cache per azienda)"

    def save(self, *args, **kwargs):
        if not self.company_key:
            self.company_key = company_key(self.company)
        super().save(*args, **kwargs)

    def is_fresh(self, now=None):
        from datetime import timedelta

        from django.utils import timezone

        if self.fixed:
            return True
        if self.checked_at is None:
            return False
        return (now or timezone.now()) - self.checked_at < timedelta(days=settings.LINK_CACHE_DAYS)

    def __str__(self):
        return self.company


class FormLinkSearch(models.Model):
    """Misura di ogni ricerca del link (Sprint 92, A35) per l'Admin: esito,
    strategia, sistema del modulo, passi, tempo e costi. Nessun dato
    dell'utente oltre al collegamento con la candidatura."""

    class Outcome(models.TextChoices):
        FORM = "form", "Modulo senza account"
        ACCOUNT = "account", "Account obbligatorio"
        CAPTCHA = "captcha", "Verifica anti-robot"
        BLOCKED = "blocked", "Sito che blocca"
        # Sprint 93: annuncio trovato, modulo non ancora visto (lo apre la
        # compilazione) / annuncio trovato ma illeggibile.
        POSTING = "posting", "Annuncio trovato, modulo non visto"
        UNREADABLE = "unreadable", "Annuncio non leggibile"
        # Sprint 95.
        CLOSED = "closed", "Annuncio chiuso"
        NOT_FOUND = "not_found", "Non trovato"
        ERROR = "error", "Errore tecnico"

    class Strategy(models.TextChoices):
        NONE = "", "—"
        ATS = "ats", "Ricerca nell'ATS"
        SITE = "site", "Google site:"
        NAVIGATION = "navigation", "Navigazione"
        USER = "user", "Link dell'utente"

    application = models.ForeignKey(JobApplication, null=True, blank=True, on_delete=models.SET_NULL, related_name="link_searches")
    company = models.CharField(max_length=255, blank=True, default="")
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    strategy = models.CharField(max_length=12, choices=Strategy.choices, blank=True, default="")
    # Da dove veniva il sito carriere: cache, lista fissa, Google o nessuno.
    careers_from = models.CharField(max_length=10, blank=True, default="")
    confidence = models.CharField(max_length=6, blank=True, default="")
    system = models.CharField(max_length=60, blank=True, default="")
    form_host = models.CharField(max_length=255, blank=True, default="")
    steps = models.PositiveSmallIntegerField(default=0)
    seconds = models.PositiveIntegerField(default=0)
    google_queries = models.PositiveSmallIntegerField(default=0)
    apify_cost = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    ai_cost = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    note = models.CharField(max_length=1000, blank=True, default="")
    # Sprint 93: certificato del sito ("chain_completed" intermedio dall'AIA,
    # "unverified" catena incompleta accettata, "refused" rifiutato).
    certificate = models.CharField(max_length=16, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "ricerca del link al modulo"
        verbose_name_plural = "ricerche del link al modulo"

    def __str__(self):
        return f"{self.company} · {self.get_outcome_display()}"
