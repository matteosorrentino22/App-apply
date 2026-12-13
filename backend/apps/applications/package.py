# "Pacchetto candidatura" (proposta §4, Sprint 91): tutto ciò che l'agente
# può usare per compilare un modulo, letto dal database **prima** di aprire
# il browser (vedi la nota in browser.py). I dati sensibili entrano solo con
# il consenso separato; senza, l'agente risponde "Preferisco non rispondere".
import json
from dataclasses import dataclass, field
from datetime import date

from apps.jobs.serializers import _build_full_name_for_filename, _sanitize_filename_part

from .models import ApplicationAnswers

MAX_CV_CHARS = 12_000
MAX_COVER_CHARS = 6_000


@dataclass
class Document:
    name: str
    content: bytes
    mime_type: str = "application/pdf"

    def as_upload(self):
        return {"name": self.name, "mimeType": self.mime_type, "buffer": self.content}


@dataclass
class Package:
    text: str
    cv: Document | None = None
    cover_letter: Document | None = None
    has_sensitive_consent: bool = False
    language: str = "it"
    extra: dict = field(default_factory=dict)
    # Sprint 94: domande e campi a cui l'utente ha già risposto per questa
    # candidatura (l'agente non le ripropone se il campo resta vuoto).
    answered: frozenset = frozenset()


def _months(start, end):
    return (end.year - start.year) * 12 + end.month - start.month


def years_of_experience(experiences, today=None):
    """Anni di esperienza totali dalle date del profilo, contando una sola
    volta i periodi sovrapposti (calcolo deterministico, non dell'AI)."""
    today = today or date.today()
    periods = sorted(
        (e.start_date, e.end_date or today) for e in experiences if e.start_date and (e.end_date or today) >= e.start_date
    )
    months, current_start, current_end = 0, None, None
    for start, end in periods:
        if current_end is None or start > current_end:
            if current_end is not None:
                months += _months(current_start, current_end)
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    if current_end is not None:
        months += _months(current_start, current_end)
    return round(months / 12, 1)


def _document_bytes(document):
    try:
        with document.pdf_file.open("rb") as handle:
            return handle.read()
    except (OSError, ValueError):
        return None


def _section(title, rows):
    rows = [row for row in rows if row]
    return f"## {title}\n" + ("\n".join(rows) if rows else "(nessun dato)")


def _answers_rows(answers, consent):
    if answers is None:
        return ["(risposte standard non compilate)"]
    labels = {
        "visa_sponsorship": "Serve la sponsorizzazione del visto",
        "expected_salary": "RAL attesa",
        "current_salary": "RAL attuale",
        "notice_period": "Preavviso / disponibilità",
        "relocation": "Disponibile a trasferirsi",
        "travel": "Disponibilità a viaggiare",
        "preferred_work_mode": "Modalità di lavoro preferita",
        "address": "Indirizzo",
        "driving_license": "Patente",
        "how_heard": "Come ci hai conosciuto",
        "future_selections_consent": "Consenso a essere ricontattato per selezioni future",
    }
    rows = []
    for item in answers.work_authorizations or []:
        rows.append(f"- Autorizzazione al lavoro in {item.get('country')}: {item.get('status')}")
    for name, label in labels.items():
        value = getattr(answers, name)
        if value:
            rows.append(f"- {label}: {value}")
    for link in answers.links or []:
        rows.append(f"- Link: {link}")
    if consent:
        sensitive = {
            "protected_category": "Categoria protetta",
            "eeo_gender": "Genere (EEO)",
            "eeo_ethnicity": "Origine etnica (EEO)",
            "eeo_disability": "Disabilità (EEO)",
            "eeo_veteran": "Veterano (EEO)",
        }
        for name, label in sensitive.items():
            rows.append(f"- {label}: {getattr(answers, name) or 'Preferisco non rispondere'}")
    else:
        rows.append(
            "- Dati sensibili (categorie protette, genere, origine, disabilità, veterani): NESSUN consenso. "
            "Rispondi sempre 'Preferisco non rispondere' o l'opzione equivalente; se non esiste, usa handoff."
        )
    for item in answers.custom_answers or []:
        rows.append(f"- Domanda: {item.get('question')} → Risposta: {item.get('answer')}")
    return rows


# Sprint 95 (R5): alcuni portali scartano in silenzio i file con un nome
# lungo (uno dal 59° carattere, senza errori nella pagina): nei moduli il
# file ha un nome breve, senza il titolo dell'annuncio.
UPLOAD_NAME_MAX = 50


def upload_filename(prefix, user):
    stem = _sanitize_filename_part(f"{prefix} {_build_full_name_for_filename(user)}")
    return f"{stem[:UPLOAD_NAME_MAX - 4].rstrip(' -_.')}.pdf"


def current_user_answers(application, answers):
    """Sprint 95: risposte date per questa candidatura ancora valide. Della
    stessa domanda resta l'ultima risposta; una domanda salvata anche tra le
    risposte standard usa quella standard, che l'utente può aver corretto
    dopo (prima una risposta vecchia della candidatura prevaleva)."""
    standard = {str(item.get("question", "")).strip().lower() for item in (answers.custom_answers if answers else None) or []}
    latest = {}
    for item in application.user_answers or []:
        key = (str(item.get("question", "")).strip().lower(), str(item.get("field", "")).strip().lower())
        latest.pop(key, None)
        latest[key] = item
    return [item for (question, _field), item in latest.items() if question not in standard]


def build_package(application):
    job = application.job
    user = application.user
    profile = getattr(user, "profile", None)
    answers = ApplicationAnswers.objects.filter(user=user).first()
    consent = bool(answers and answers.sensitive_consent_at)
    experiences = list(profile.experiences.all().order_by("-start_date")) if profile else []

    candidate = [
        f"- Nome: {user.first_name}",
        f"- Cognome: {user.last_name}",
        f"- Email: {(profile.email if profile and profile.email else user.email)}",
    ]
    if profile:
        candidate += [
            f"- Telefono: {profile.phone}" if profile.phone else "",
            f"- Città: {profile.city}" if profile.city else "",
            f"- Paese (ISO): {profile.country_code}" if profile.country_code else "",
            f"- LinkedIn: {profile.linkedin_url}" if profile.linkedin_url else "",
            f"- Presentazione: {profile.summary[:1500]}" if profile.summary else "",
        ]
    candidate.append(f"- Anni di esperienza totali (calcolati dalle date): {years_of_experience(experiences)}")

    experience_rows = []
    for e in experiences:
        period = f"{e.start_date or '?'} → {e.end_date or 'oggi'}"
        bullets = "; ".join(str(b) for b in (e.bullets or [])[:6])[:900]
        experience_rows.append(f"- {e.role} presso {e.company} ({e.location or '—'}), {period}. {bullets}")
    education_rows = (
        [f"- {e.title}, {e.institution} ({e.start_date or '?'} → {e.end_date or '?'})" for e in profile.educations.all()]
        if profile
        else []
    )
    skill_rows = [f"- {s.name}" for s in profile.skills.all()] if profile else []
    language_rows = [f"- {l.language}: {l.level or '—'}" for l in profile.languages.all()] if profile else []
    certification_rows = [f"- {c.name}" for c in profile.certifications.all()] if profile else []

    cv_document = job.cv_documents.order_by("-generated_at").first()
    cover_document = job.cover_letter_documents.order_by("-generated_at").first()
    cv_text = json.dumps(cv_document.content_json, ensure_ascii=False)[:MAX_CV_CHARS] if cv_document else ""
    cover_text = json.dumps(cover_document.content_json, ensure_ascii=False)[:MAX_COVER_CHARS] if cover_document else ""

    user_answers = [
        f"- Domanda: {item.get('question')}"
        + (f" (campo: {item['field']})" if item.get("field") and item.get("field") != item.get("question") else "")
        + f" → Risposta: {item.get('answer')}"
        for item in current_user_answers(application, answers)
    ]
    text = "\n\n".join(
        [
            "# PACCHETTO CANDIDATURA (dati affidabili dell'utente)",
            _section("Offerta", [f"- Ruolo: {job.title}", f"- Azienda: {job.company}", f"- Luogo: {job.location}"]),
            _section("Candidato", candidate),
            _section("Esperienze", experience_rows),
            _section("Istruzione", education_rows),
            _section("Competenze", skill_rows),
            _section("Lingue", language_rows),
            _section("Certificazioni", certification_rows),
            _section("Risposte standard", _answers_rows(answers, consent)),
            _section("Risposte date dall'utente per questa candidatura", user_answers),
            _section("CV generato per questa offerta (JSON)", [cv_text] if cv_text else ["(nessun CV)"]),
            _section(
                "Cover letter per questa offerta (JSON)",
                [cover_text] if cover_text else ["(nessuna cover letter: se il modulo la richiede obbligatoria, usa ask_user con kind cover_letter)"],
            ),
        ]
    )

    cv_bytes = _document_bytes(cv_document) if cv_document else None
    cover_bytes = _document_bytes(cover_document) if cover_document else None
    return Package(
        text=text,
        cv=Document(upload_filename("CV", user), cv_bytes) if cv_bytes else None,
        cover_letter=Document(upload_filename("Cover letter", user), cover_bytes) if cover_bytes else None,
        has_sensitive_consent=consent,
        language=user.interface_language or "it",
        answered=frozenset(
            label.strip().lower()
            for item in application.user_answers or []
            for label in (item.get("question"), item.get("field"))
            if label and label.strip()
        ),
    )
