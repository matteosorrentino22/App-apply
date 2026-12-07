from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

# Dopo quanto tempo un flag `*_generation_in_progress` acceso si considera
# stantio (Sprint 69): le generazioni girano nella richiesta HTTP e gunicorn
# uccide il worker dopo 30 minuti (`--timeout 1800`), quindi oltre 35 minuti
# nessuna richiesta può essere ancora viva. Un flag senza timestamp (acceso
# prima dello Sprint 69) è considerato stantio, come per la raccolta manuale.
GENERATION_STALE_AFTER = timedelta(minutes=35)


def is_generation_active(flag, started_at, now=None):
    if not flag or started_at is None:
        return False
    return (now or timezone.now()) - started_at <= GENERATION_STALE_AFTER


class Job(models.Model):
    class Source(models.TextChoices):
        LINKEDIN = "linkedin", "LinkedIn"
        MANUAL = "manual", "Manuale"

    class Origin(models.TextChoices):
        COLLECTED = "collected", "Raccolto"
        IMPORTED = "imported", "Importato"

    class Status(models.TextChoices):
        NEW = "new", "Nuovo"
        CV_GENERATED = "cv_generated", "CV generato"
        APPLICATION_DONE = "application_done", "Candidatura fatta"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="jobs")
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.LINKEDIN)
    external_id = models.CharField(max_length=255)

    title = models.CharField(max_length=255)
    company = models.CharField(max_length=255)
    location = models.CharField(max_length=255)
    description = models.TextField()
    # Etichetta testuale della ricerca che ha prodotto il job (dal campo
    # `searchString` restituito da Apify; per le ricerche Company il nome
    # azienda; vuota per import e job manuali): è il badge mostrato in UI,
    # uno storico di ciò che l'ha prodotto quella notte, mai riscritto.
    matched_search = models.CharField(max_length=255, blank=True, default="")
    # Riferimento stabile alla ricerca di provenienza (Sprint 68), usato dal
    # filtro "Ricerca" della lista: a differenza dell'etichetta sopra non
    # cambia significato se keywords/località della ricerca vengono
    # modificate in seguito. Null per import/job manuali, per i job storici
    # non attribuibili in modo univoco dal backfill (il filtro ripiega allora
    # sul confronto testuale) e per i job di ricerche eliminate.
    matched_saved_search = models.ForeignKey(
        "searches.SavedSearch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="jobs",
    )
    # Opzionale (Sprint 43): per un job inserito manualmente l'utente può non
    # avere ancora un link di candidatura (es. si candida di persona/via
    # email) — per LinkedIn/raccolta resta sempre popolato.
    apply_url = models.URLField(max_length=1000, blank=True, default="")
    published_at = models.DateTimeField(null=True, blank=True)
    salary = models.CharField(max_length=255, blank=True, default="")

    # Tipo di contratto (Sprint 82, SPEC-DELTA A16): solo dalla raccolta via
    # Apify (`contractType`, valori di LinkedIn normalizzati); vuoto per i job
    # importati da link, inseriti a mano o raccolti prima dello Sprint 82.
    class ContractType(models.TextChoices):
        FULL_TIME = "full_time", "Full-time"
        PART_TIME = "part_time", "Part-time"
        TEMPORARY = "temporary", "Temporaneo"
        CONTRACT = "contract", "A contratto"
        INTERNSHIP = "internship", "Stage"
        VOLUNTEER = "volunteer", "Volontariato"
        OTHER = "other", "Altro"

    contract_type = models.CharField(max_length=20, choices=ContractType.choices, blank=True, default="")

    # Modalità di lavoro (Sprint 84, SPEC-DELTA A18): ricavata dall'AI durante
    # lo scoring per tutti i job raccolti; se l'AI non la trova vale quella
    # della ricerca (se impostata). Vuota = non ancora valutata (job raccolti
    # prima dello Sprint 84, importati, manuali).
    class WorkMode(models.TextChoices):
        REMOTE = "remote", "Remoto"
        HYBRID = "hybrid", "Ibrido"
        ON_SITE = "on_site", "In sede"
        NOT_INDICATED = "not_indicated", "Non indicata"

    work_mode = models.CharField(max_length=20, choices=WorkMode.choices, blank=True, default="")
    # Etichetta "Desiderio" (Sprint 84, A19): giudizio sì/no severo dell'AI
    # sull'affinità con il lavoro dei desideri, da qualunque ricerca arrivi.
    is_wish_match = models.BooleanField(default=False)
    # Sprint 87 (SPEC-DELTA A25): punteggio sotto 6 → corrispondenze e gap non
    # generati nello scoring, ma all'apertura del dettaglio (una volta sola).
    score_details_pending = models.BooleanField(default=False)

    # Sprint 90 (SPEC-DELTA A33, A34b): tipo di candidatura dalla fonte
    # (`applyType`): sul sito dell'azienda o Easy Apply di LinkedIn; vuoto per
    # i job raccolti prima, importati o manuali. La fonte dà sempre il link
    # LinkedIn anche per le candidature esterne (misura dello Sprint 90).
    class ApplyType(models.TextChoices):
        UNKNOWN = "", "Non indicato"
        EXTERNAL = "external", "Sito dell'azienda"
        EASY_APPLY = "easy_apply", "Easy Apply di LinkedIn"

    apply_type = models.CharField(max_length=20, choices=ApplyType.choices, blank=True, default="")

    # Numero di candidati riportato da LinkedIn (solo raccolta via Apify,
    # sprint corrente): quando l'annuncio è troppo recente/troppo popolare
    # per un numero esatto, LinkedIn mostra una fascia testuale ("Be among
    # the first 25 applicants" / "Over 200 applicants") invece di un intero
    # — da cui i due campi separati: `applicants_count` per il numero
    # esatto, `applicants_bucket` per l'estremo quando il numero non c'è.
    # Mai entrambi popolati insieme; entrambi vuoti se il dato manca del
    # tutto (import da link, job manuale).
    class ApplicantsBucket(models.TextChoices):
        UNDER_25 = "under_25", "Meno di 25"
        OVER_200 = "over_200", "Più di 200"

    applicants_count = models.PositiveIntegerField(null=True, blank=True)
    applicants_bucket = models.CharField(max_length=10, choices=ApplicantsBucket.choices, blank=True, default="")

    # Nome/profilo di chi ha pubblicato l'annuncio (`posterFullName`/
    # `posterProfileUrl` da Apify): LinkedIn non lo espone per tutti gli
    # annunci, resta vuoto quando assente — stessa natura di `salary`.
    recruiter_name = models.CharField(max_length=255, blank=True, default="")
    recruiter_profile_url = models.URLField(max_length=500, blank=True, default="")

    origin = models.CharField(max_length=20, choices=Origin.choices, default=Origin.COLLECTED)
    is_archived = models.BooleanField(default=False)
    # Flag organizzativo dell'utente, ortogonale a origine/archiviazione:
    # alimenta la sezione "Preferiti" (esclusi però i job già archiviati, che
    # restano visibili solo in "Archiviati" — vedi SECTION_FILTERS).
    is_favorite = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    # Stato transitorio "CV in generazione": non un valore di status, ma un flag
    # a parte che funge anche da guardia di concorrenza (§4.6, §5.2 tecniche).
    cv_generation_in_progress = models.BooleanField(default=False)
    # Stessa natura di `cv_generation_in_progress`, ma indipendente: generare
    # una cover letter non tocca lo status del job né interferisce con una
    # generazione di CV in corso sullo stesso job (Sprint 42).
    cover_letter_generation_in_progress = models.BooleanField(default=False)
    # Stessa natura delle due guardie sopra, indipendente (Sprint 50): un
    # messaggio di networking non tocca lo status del job né interferisce
    # con una generazione di CV/cover letter in corso sullo stesso job.
    referral_message_generation_in_progress = models.BooleanField(default=False)
    # Accensione dei tre flag sopra (Sprint 69): oltre GENERATION_STALE_AFTER
    # il flag non blocca più (vedi `is_generation_active`).
    cv_generation_started_at = models.DateTimeField(null=True, blank=True)
    cover_letter_generation_started_at = models.DateTimeField(null=True, blank=True)
    referral_message_generation_started_at = models.DateTimeField(null=True, blank=True)

    # Scala 1-10 dallo Sprint 47 (prima 1-5). I punteggi storici su 1-5 sono
    # stati riscalati x2 dal comando `rescale_legacy_scores` (Sprint 68), che
    # marca le righe toccate con `score_rescaled_from_legacy`.
    score = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    score_rescaled_from_legacy = models.BooleanField(default=False)
    # Scoring falliti per questo job (Sprint 68): un job senza punteggio viene
    # ritentato a ogni raccolta (Sprint 77) finché non arriva a MAX_SCORING_FAILURES
    # (apps.jobs.scoring), per non spendere chiamate AI all'infinito su
    # un'offerta che il modello non riesce a valutare.
    scoring_failures = models.PositiveSmallIntegerField(default=0)
    score_match = models.JSONField(default=list, blank=True)
    score_gaps = models.JSONField(default=list, blank=True)
    score_reasoning = models.TextField(blank=True, default="")

    date_collected = models.DateTimeField(auto_now_add=True)
    date_scored = models.DateTimeField(null=True, blank=True)
    date_cv_generated = models.DateTimeField(null=True, blank=True)
    date_application_done = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "source", "external_id"], name="unique_job_per_user_source_external_id"
            )
        ]

    def __str__(self):
        return f"{self.title} @ {self.company} ({self.user})"

    @property
    def cv_generation_active(self):
        return is_generation_active(self.cv_generation_in_progress, self.cv_generation_started_at)

    @property
    def cover_letter_generation_active(self):
        return is_generation_active(
            self.cover_letter_generation_in_progress, self.cover_letter_generation_started_at
        )

    @property
    def referral_message_generation_active(self):
        return is_generation_active(
            self.referral_message_generation_in_progress, self.referral_message_generation_started_at
        )


class DailyQuota(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="daily_quotas"
    )
    date = models.DateField()
    manual_cv_count = models.PositiveIntegerField(default=0)
    import_count = models.PositiveIntegerField(default=0)
    # Massimale separato da `manual_cv_count` (stessi tetti Free/Pro, Sprint
    # 42): generare CV e cover letter sono due budget indipendenti, l'uno
    # non consuma l'altro.
    cover_letter_count = models.PositiveIntegerField(default=0)
    # Massimale separato da `import_count` (Sprint 43): creare un job a mano
    # e importarlo da un link LinkedIn sono due budget indipendenti, anche
    # se numericamente identici (3/giorno, stesso credito di sblocco).
    manual_job_count = models.PositiveIntegerField(default=0)
    # Massimale separato da CV/cover letter (Sprint 50): budget indipendente
    # anche per i messaggi di networking/referral.
    referral_message_count = models.PositiveIntegerField(default=0)
    # Raccolta del giorno (Sprint 77: automatica o manuale, una sola):
    # massimo 1/utente/giorno, uguale per tutti i piani e senza estensione a
    # credito — il limite esiste per non sprecare chiamate Apify, che pagare
    # per superarlo vanificherebbe. `collection_done_at`: inizio della
    # raccolta di oggi, per il messaggio "già eseguita oggi alle HH:MM".
    collection_count = models.PositiveIntegerField(default=0)
    collection_done_at = models.DateTimeField(null=True, blank=True)
    # Import del CV in onboarding/profilo (Sprint 66): chiamata AI costosa,
    # tetto giornaliero uguale per tutti i piani, nessuna estensione a credito.
    cv_import_count = models.PositiveIntegerField(default=0)
    # Sprint 87 (A25): corrispondenze e gap preparati all'apertura dei job
    # sotto 6 (limite giornaliero Pro 30 / Free 10 dal `.env`).
    score_details_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "date"], name="unique_daily_quota_per_user_date")
        ]

    def __str__(self):
        return f"{self.user} — {self.date}"


class RunLog(models.Model):
    class TaskType(models.TextChoices):
        COLLECTION = "collection", "Raccolta"
        SCORING = "scoring", "Scoring"
        CV_GENERATION = "cv_generation", "Generazione CV"
        COVER_LETTER_GENERATION = "cover_letter_generation", "Generazione cover letter"
        REFERRAL_MESSAGE_GENERATION = "referral_message_generation", "Generazione messaggio di networking"
        CV_DRAFT_CHAT = "cv_draft_chat", "Chat editor CV"
        COVER_LETTER_DRAFT_CHAT = "cover_letter_draft_chat", "Chat editor cover letter"
        # Sprint 91: compilazione e invio delle candidature (agente).
        JOB_APPLICATION = "job_application", "Candidatura (agente)"

    class Status(models.TextChoices):
        SUCCESS = "success", "Successo"
        FAILURE = "failure", "Fallimento"
        # Raccolta automatica non eseguita (Sprint 77): raccolta già in corso,
        # nessuna ricerca attiva o raccolta di oggi già fatta (es. a mano).
        SKIPPED = "skipped", "Saltato"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="run_logs"
    )
    job = models.ForeignKey(
        Job, on_delete=models.SET_NULL, null=True, blank=True, related_name="run_logs"
    )
    task_type = models.CharField(max_length=30, choices=TaskType.choices)
    status = models.CharField(max_length=10, choices=Status.choices)
    message = models.TextField(blank=True, default="")
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.task_type} — {self.status} ({self.started_at})"


class JobFilterPreset(models.Model):
    """Combinazione di filtri della lista job salvata con un nome, per
    applicarla di nuovo rapidamente (sprint corrente). Mai l'intervallo di
    date (`date_from`/`date_to`): quello si inserisce sempre al momento,
    non ha senso congelarlo in un preset.

    `search_ids` è un elenco di id di `SavedSearch` (o il token "none") in
    JSON puro, non una relazione: se una ricerca salvata viene eliminata in
    seguito, il suo id semplicemente non risolve più a nulla in
    `list_service._apply_matched_search_filter` (stessa logica già usata
    per i job collegati a una ricerca sparita), e gli altri filtri del
    preset continuano a valere — niente da ripulire qui quando succede.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="job_filter_presets"
    )
    name = models.CharField(max_length=100)
    scores = models.JSONField(default=list, blank=True)
    statuses = models.JSONField(default=list, blank=True)
    search_ids = models.JSONField(default=list, blank=True)
    location = models.CharField(max_length=255, blank=True, default="")
    applicants_ranges = models.JSONField(default=list, blank=True)
    # "", "yes" o "no" — stesso valore testuale già usato dal parametro
    # query `recruiter` in JobListView, nessuna traduzione in/out serve.
    has_recruiter = models.CharField(max_length=3, blank=True, default="")
    # Sprint 82: contratto (lista di codici `Job.ContractType`) e stipendio
    # ("", "yes" o "no", come `has_recruiter`).
    contract_types = models.JSONField(default=list, blank=True)
    has_salary = models.CharField(max_length=3, blank=True, default="")
    # Sprint 84: modalità di lavoro (codici di `Job.WorkMode`).
    work_modes = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.name} ({self.user})"
