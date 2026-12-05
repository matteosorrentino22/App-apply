"""Screening delle offerte senza AI (Sprint 87, SPEC-DELTA A24).

Dopo la raccolta e prima dello scoring: si scartano i doppioni (stesso titolo
e azienda) e i job con seniority molto lontana dal profilo; gli altri si
ordinano (prima i job delle ricerche per azienda, poi un pre-punteggio) e solo
i primi N al giorno vanno all'AI e in lista. Regole semplici e documentate,
nessuna libreria nuova; il pre-punteggio non si mostra mai. Pesi e soglie
sono tutti qui sotto.
"""

import datetime
import re
import unicodedata

from django.utils import timezone

# --- Pesi del pre-punteggio (un solo punto del codice) ----------------------
WEIGHTS = {
    # Quota di parole di un ruolo/parola chiave della ricerca presenti nel
    # titolo (il migliore tra gli elementi), × peso.
    "title_vs_search": 40,
    # Stessa misura con i ruoli delle esperienze del profilo.
    "title_vs_profile_roles": 20,
    # Competenze e tecnologie del profilo: per voce trovata nel titolo e nella
    # descrizione, con un tetto ciascuno.
    "skill_in_title": 5,
    "skill_in_title_max": 15,
    "skill_in_description": 1,
    "skill_in_description_max": 15,
    # Quota di parole del Lavoro dei desideri in titolo e descrizione.
    "wish_words": 10,
    # Seniority vicina al profilo / lontana ma non scartata.
    "seniority_close": 5,
    "seniority_far": -5,
    # Candidati (dalla fonte).
    "applicants_under_25": 5,
    "applicants_over_200": -3,
    # Pubblicato nelle ultime 24 ore.
    "fresh_24h": 3,
}

# --- Soglie della seniority (approvate dal committente il 2026-12-05) -------
# Scarto solo i casi molto lontani: stage con 3+ anni di esperienza, junior
# con 8+, ruoli direttivi con meno di 4, anni richiesti che superano di oltre
# 6 quelli del profilo. Senza date nelle esperienze non si scarta mai.
INTERN_MIN_YEARS = 3
JUNIOR_MIN_YEARS = 8
EXECUTIVE_MAX_YEARS = 4
YEARS_GAP_TO_DISCARD = 6

# Doppioni: stesso titolo e azienda tra i job dell'utente di questi ultimi giorni.
DUPLICATE_LOOKBACK_DAYS = 14

_LEVEL_PATTERNS = {
    "intern": r"\b(intern|internship|stage|stagista|stagiaire|tirocini[oa]|tirocinante|praktikum|praktikant(in)?|werkstudent(in)?|trainee|apprendista|apprentice)\b",
    "junior": r"\b(junior|jr|entry[ -]level|graduate|neolaureat[oaie]|berufseinsteiger(in)?|debutant(e)?)\b",
    "executive": r"\b(head of|director|direttore|direttrice|directeur|directrice|direktor(in)?|leiter(in)?|vp|vice[ -]president|chief|cxo|ceo|cfo|cto|coo|cmo|managing director|geschaftsfuhrer(in)?|amministratore delegato)\b",
}
_SOURCE_LEVELS = {
    "internship": "intern",
    "entry level": "junior",
    "director": "executive",
    "executive": "executive",
}
_GENDER_TAGS = r"\((?:m|w|f|d|x|h|mwd|fmd|fmx|wmd|mfd)(?:\s*/\s*(?:m|w|f|d|x|h))*\)|\b[mfwh]\s*/\s*[mfwh](?:\s*/\s*[dx])?\b"
_STOPWORDS = set(
    "and the for with per con del della dei degli delle und der die das mit fur les des pour avec los las para con una uno un une ein eine of in on at to da di il la le lo gli job jobs".split()
)


def normalize(text):
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.casefold()).strip()


def words(text):
    return {w for w in re.findall(r"[a-z0-9+#]+", normalize(text)) if len(w) >= 3 and w not in _STOPWORDS}


def duplicate_key(title, company):
    """Titolo e azienda normalizzati, senza diciture di genere ("(m/w/d)")
    e punteggiatura: lo stesso annuncio in città diverse ha la stessa chiave."""
    title = re.sub(_GENDER_TAGS, " ", normalize(title))
    clean = lambda value: re.sub(r"[^a-z0-9]+", " ", value).strip()
    return f"{clean(title)}|{clean(normalize(company))}"


def profile_years(profile, today=None):
    """Anni di esperienza dalle date delle esperienze (sovrapposizioni contate
    una volta); None se nessuna esperienza ha una data di inizio."""
    if profile is None:
        return None
    today = today or timezone.localdate()
    spans = sorted(
        (exp.start_date, exp.end_date or today)
        for exp in profile.experiences.all()
        if exp.start_date and (exp.end_date or today) >= exp.start_date
    )
    if not spans:
        return None
    total = datetime.timedelta()
    start, end = spans[0]
    for s, e in spans[1:]:
        if s <= end:
            end = max(end, e)
        else:
            total += end - start
            start, end = s, e
    total += end - start
    return total.days / 365.25


def job_level(title, experience_level=""):
    """Livello del job: "intern", "junior", "executive" o None (intermedio o
    non indicato). Prima il titolo, poi il livello della fonte."""
    text = normalize(title)
    for level, pattern in _LEVEL_PATTERNS.items():
        if re.search(pattern, text):
            return level
    return _SOURCE_LEVELS.get(normalize(experience_level))


def seniority_discard(offer, years):
    """True se il job è molto lontano dalla seniority del profilo."""
    if years is None:
        return False
    level = job_level(offer.get("title", ""), offer.get("experience_level", ""))
    if level == "intern" and years >= INTERN_MIN_YEARS:
        return True
    if level == "junior" and years >= JUNIOR_MIN_YEARS:
        return True
    if level == "executive" and years < EXECUTIVE_MAX_YEARS:
        return True
    required = offer.get("years_required")
    return required is not None and required - years > YEARS_GAP_TO_DISCARD


class ProfileTerms:
    """Parole del profilo usate dal pre-punteggio, calcolate una volta."""

    def __init__(self, profile, wish_description=""):
        self.years = profile_years(profile)
        self.roles = [words(exp.role) for exp in profile.experiences.all()] if profile else []
        skills = []
        if profile is not None:
            skills = [skill.name for skill in profile.skills.all()]
            for exp in profile.experiences.all():
                skills.extend(exp.technologies or [])
        self.skills = [normalize(s) for s in dict.fromkeys(skills) if s and len(s.strip()) >= 2]
        self.wish = words(wish_description)


def _overlap(target_words, phrases):
    best = 0.0
    for phrase in phrases:
        if phrase:
            best = max(best, len(phrase & target_words) / len(phrase))
    return best


def _contains(text, term):
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) is not None


def prescore(offer, search_items, terms, now=None):
    """Pre-punteggio di un'offerta (più alto = più adatta). Non si mostra."""
    title_words = words(offer.get("title", ""))
    title = normalize(offer.get("title", ""))
    description = normalize(offer.get("description", ""))
    score = WEIGHTS["title_vs_search"] * _overlap(title_words, [words(item) for item in search_items])
    score += WEIGHTS["title_vs_profile_roles"] * _overlap(title_words, terms.roles)
    in_title = sum(1 for skill in terms.skills if _contains(title, skill))
    in_description = sum(1 for skill in terms.skills if _contains(description, skill))
    score += min(WEIGHTS["skill_in_title_max"], in_title * WEIGHTS["skill_in_title"])
    score += min(WEIGHTS["skill_in_description_max"], in_description * WEIGHTS["skill_in_description"])
    if terms.wish:
        score += WEIGHTS["wish_words"] * len(terms.wish & (title_words | words(description))) / len(terms.wish)
    if terms.years is not None:
        level = job_level(offer.get("title", ""), offer.get("experience_level", ""))
        far = (level == "junior" and terms.years >= 4) or (level == "executive" and terms.years < 8)
        score += WEIGHTS["seniority_far"] if far else WEIGHTS["seniority_close"]
    count, bucket = offer.get("applicants_count"), offer.get("applicants_bucket")
    if bucket == "under_25" or (count is not None and count < 25):
        score += WEIGHTS["applicants_under_25"]
    elif bucket == "over_200" or (count is not None and count > 200):
        score += WEIGHTS["applicants_over_200"]
    published = offer.get("published_at")
    if published and (now or timezone.now()) - published <= datetime.timedelta(hours=24):
        score += WEIGHTS["fresh_24h"]
    return score
