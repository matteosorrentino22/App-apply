import datetime

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone as django_timezone


def current_news_version():
    from .news import NEWS_VERSION

    return NEWS_VERSION


class User(AbstractUser):
    class Plan(models.TextChoices):
        FREE = "free", "Free"
        PRO = "pro", "Pro"
        # Sprint 90 (SPEC-DELTA A29): tutto il Pro più le Candidature.
        EXECUTIVE = "executive", "Executive"

    # Piani con le funzioni del Pro (massimali, raccolta automatica, modalità,
    # lavoro dei desideri…): Pro ed Executive.
    PRO_TIER_PLANS = (Plan.PRO, Plan.EXECUTIVE)

    @property
    def has_pro_features(self):
        return self.plan in self.PRO_TIER_PLANS

    @property
    def has_applications(self):
        """Sprint 90 (A29): Candidature solo per Executive."""
        return self.plan == self.Plan.EXECUTIVE

    class InterfaceLanguage(models.TextChoices):
        IT = "it", "Italiano"
        EN = "en", "English"

    class CvLanguageMode(models.TextChoices):
        ENGLISH = "english", "English"
        JOB_LANGUAGE = "job_language", "Lingua dell'offerta"

    # L'email è l'identificativo di accesso (§3.7, §4.1 tecniche); lo username
    # nativo resta valorizzato uguale all'email in fase di registrazione (§5 vista).
    email = models.EmailField("email address", unique=True)
    plan = models.CharField(max_length=10, choices=Plan.choices, default=Plan.FREE)
    timezone = models.CharField(max_length=50, default="Europe/Rome")
    interface_language = models.CharField(
        max_length=2, choices=InterfaceLanguage.choices, default=InterfaceLanguage.IT
    )
    cv_language_mode = models.CharField(
        max_length=20, choices=CvLanguageMode.choices, default=CvLanguageMode.JOB_LANGUAGE
    )
    cv_include_photo = models.BooleanField(default=False)
    objective_statement = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=django_timezone.now)
    # Inizializzati a created_at in save(): niente scheduler o migrazione dati
    # a parte, l'inattività/notifica partono dalla creazione dell'utente (§4.1, §4.12 funzionali).
    last_activity_reset = models.DateTimeField(null=True, blank=True)
    last_notified_at = models.DateTimeField(null=True, blank=True)
    # Guardia anti-spam per il promemoria di inattività (Sprint 17): senza
    # questo timestamp, il task (che gira ogni ~15 minuti) rinvierebbe la
    # notifica a ogni giro per tutta la durata dell'inattività, non solo una
    # volta. Si azzera implicitamente perché confrontato con
    # last_activity_reset: dopo una nuova "candidatura fatta" (che aggiorna
    # last_activity_reset), il promemoria può ripartire da capo.
    last_inactivity_notified_at = models.DateTimeField(null=True, blank=True)
    extra_credit = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    # Guardia di concorrenza per la raccolta manuale (sezione Home): stesso
    # schema di `Job.cv_generation_in_progress`, ma per utente invece che per
    # job, per evitare doppie chiamate ad Apify sullo stesso account.
    collection_in_progress = models.BooleanField(default=False)
    # Timestamp di quando `collection_in_progress` è stato impostato: se un
    # riavvio del server interrompe la raccolta a metà, il `finally` che
    # rimette il flag a `False` non viene mai eseguito e l'account resta
    # bloccato su "raccolta già in corso" a tempo indeterminato (bug
    # osservato in produzione, sprint corrente). Usato solo per calcolare
    # se il flag è "stantio" (`COLLECTION_STALE_AFTER` in apps.jobs.tasks) e
    # va quindi ignorato, non per altro.
    collection_started_at = models.DateTimeField(null=True, blank=True)
    # Sprint 67. Indirizzo confermato dal link inviato via email: con l'invio
    # email non configurato i nuovi account nascono già verificati, e gli
    # utenti esistenti prima dello sprint sono stati marcati verificati
    # dalla migrazione 0010.
    email_verified = models.BooleanField(default=False)
    # Preferenza notifiche (Sprint 67): con False i task di notifica saltano
    # l'utente; spegnendola si eliminano anche le sottoscrizioni push.
    notifications_enabled = models.BooleanField(default=True)
    # Raccolta automatica (Sprint 77, solo Pro): una al giorno all'orario
    # scelto nel fuso `timezone`, al posto del ciclo notturno delle 02:00;
    # consuma la stessa quota giornaliera della raccolta manuale.
    # `auto_collection_last_local_date` è la data locale dell'ultima
    # raccolta automatica avviata: il task che gira ogni 15 minuti non la
    # ripete nello stesso giorno.
    auto_collection_enabled = models.BooleanField(default=False)
    auto_collection_time = models.TimeField(default=datetime.time(7, 0))
    auto_collection_last_local_date = models.DateField(null=True, blank=True)
    # Sprint 87 (SPEC-DELTA A27): ultima versione del pop-up delle novità che
    # l'utente ha chiuso con "Non mostrare più". Chi si registra dopo un
    # rilascio parte dalla versione in vigore (non vede le novità passate):
    # vedi `apps.accounts.news.NEWS_VERSION` e il default sotto.
    news_dismissed_version = models.PositiveSmallIntegerField(default=current_news_version)
    # Sprint 88 (SPEC-DELTA A28): prima raccolta di chi completa l'onboarding
    # nel weekend (annunci degli ultimi 7 giorni), una sola volta per utente.
    first_collection_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        super().save(*args, **kwargs)
        if is_new and (self.last_activity_reset is None or self.last_notified_at is None):
            self.last_activity_reset = self.last_activity_reset or self.created_at
            self.last_notified_at = self.last_notified_at or self.created_at
            super().save(update_fields=["last_activity_reset", "last_notified_at"])


class AuthToken(models.Model):
    """Token di accesso dell'API (Sprint 66), sostituisce il Token di DRF:
    uno per login/dispositivo, revocabile singolarmente (logout) o tutti
    insieme (`revoke_all_tokens`), scade per inattività
    (`settings.AUTH_TOKEN_IDLE_DAYS`). Nel DB c'è solo lo SHA-256 del token:
    un dump del database non basta a entrare negli account. SHA-256 senza
    salt è sufficiente perché il token è casuale a 256 bit, non una password."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="auth_tokens")
    key_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(default=django_timezone.now)
    user_agent = models.CharField(max_length=200, blank=True, default="")

    def __str__(self):
        return f"AuthToken({self.user}, {self.created_at:%Y-%m-%d})"


class LegalAcceptance(models.Model):
    """Registro delle accettazioni (Sprint 67): informativa privacy, termini
    di servizio e dichiarazione dell'età minima, con la versione accettata.
    Solo inserimenti: una nuova versione aggiunge righe, quelle vecchie
    restano come storico (si cancellano solo con l'account)."""

    class Document(models.TextChoices):
        PRIVACY = "privacy", "Informativa privacy"
        TERMS = "terms", "Termini di servizio"
        AGE = "age", "Dichiarazione età minima"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="legal_acceptances")
    document = models.CharField(max_length=10, choices=Document.choices)
    version = models.CharField(max_length=20)
    accepted_at = models.DateTimeField(default=django_timezone.now)

    class Meta:
        ordering = ["accepted_at", "id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("LegalAcceptance è append-only: le righe esistenti non si modificano.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} — {self.document} {self.version}"
