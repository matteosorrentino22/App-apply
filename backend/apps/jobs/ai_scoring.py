from django.conf import settings

from apps.common.ai import call_claude_structured
from apps.profiles.language_options import LANGUAGE_LEVEL_LABELS, LANGUAGE_NAME_LABELS

# Ogni voce di match/gap è un'etichetta cortissima più una motivazione a
# parte (prima erano un'unica stringa con la motivazione tra parentesi): la
# UI mostra solo `label` e rivela `reason` su richiesta (pulsante "espandi
# motivazioni").
_SCORE_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["label", "reason"],
    "additionalProperties": False,
}

# Verifica deterministica in scoring.py (Sprint 48): il modello identifica
# la lingua richiesta, ma il confronto con le lingue reali del profilo (e il
# conseguente cap sul punteggio) è fatto in Python, non lasciato al giudizio
# del modello — osservato in produzione che il modello, pur citando
# testualmente un requisito di lingua come gap, assegnava comunque un
# punteggio alto (media/dilutione con gli altri match positivi).
_LANGUAGE_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "required": {"type": "boolean"},
        "language": {"type": "string"},
        "international_exception": {"type": "boolean"},
    },
    "required": ["required", "language", "international_exception"],
    "additionalProperties": False,
}

SCORE_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer"},
        "score_match": {"type": "array", "items": _SCORE_ITEM_SCHEMA},
        "score_gaps": {"type": "array", "items": _SCORE_ITEM_SCHEMA},
        "score_reasoning": {"type": "string"},
        "language_check": _LANGUAGE_CHECK_SCHEMA,
        # Sprint 84 (A18): modalità di lavoro ricavata dalla descrizione.
        "work_mode": {"type": "string", "enum": ["remote", "hybrid", "on_site", "not_indicated"]},
    },
    "required": ["score", "score_match", "score_gaps", "score_reasoning", "language_check", "work_mode"],
    "additionalProperties": False,
}

# Sprint 84 (A19): con il lavoro dei desideri attivo lo schema chiede anche
# il giudizio sì/no sull'affinità con la descrizione.
SCORE_WITH_WISH_JSON_SCHEMA = {
    **SCORE_JSON_SCHEMA,
    "properties": {**SCORE_JSON_SCHEMA["properties"], "wish_match": {"type": "boolean"}},
    "required": [*SCORE_JSON_SCHEMA["required"], "wish_match"],
}

SCORING_SYSTEM_PROMPT = (
    "Valuti l'affinità tra il profilo master di un candidato e un'offerta di "
    "lavoro (titolo, azienda, località e descrizione). Assegni un punteggio "
    "intero da 1 a 10 (10 = massima affinità) con una motivazione di una "
    "riga (score_reasoning) e, solo se il punteggio è almeno 6, elenchi i "
    "punti di affinità (score_match) e le lacune principali (score_gaps) "
    "rispetto ai requisiti dell'offerta.\n"
    "Come scegliere il punteggio (Sprint 46 — scala precedente 1-5, "
    "sostituita perché troppo grezza: la maggior parte dei casi convergeva "
    "sullo stesso valore intermedio). Prima di scegliere il numero, conta "
    "esplicitamente quanti requisiti \"hard\" (competenze/esperienza/"
    "seniority dichiarati come necessari nel testo dell'offerta, non "
    "preferenziali) sono soddisfatti dal profilo e quanti mancano — il "
    "punteggio deve riflettere quel conteggio, non un giudizio complessivo "
    "a sensazione:\n"
    "- 9-10: tutti i requisiti hard sono soddisfatti, seniority e ambito "
    "coerenti, nessuna lacuna rilevante.\n"
    "- 7-8: i requisiti hard principali sono soddisfatti, manca al più un "
    "elemento secondario (una competenza preferenziale, un dettaglio di "
    "seniority) — buon match, non perfetto.\n"
    "- 5-6: manca almeno un requisito hard esplicito, oppure la seniority "
    "non è ben allineata, ma il resto del profilo è pertinente.\n"
    "- 3-4: più requisiti hard mancanti o disallineamento di ruolo/settore "
    "significativo, con qualche punto di contatto residuo.\n"
    "- 1-2: il profilo non è pertinente al ruolo (settore/funzione diversi, "
    "nessun requisito hard soddisfatto).\n"
    "Usa l'intera scala in modo differenziato: due offerte con un requisito "
    "hard mancante diverso l'una dall'altra possono avere punteggi diversi "
    "(es. 5 e 6), non lo stesso valore di default.\n"
    "Attenzione particolare alla lingua (Sprint 48): se l'offerta dichiara "
    "esplicitamente una lingua necessaria (es. \"Deutschkenntnisse\", "
    "\"fluent German required\", \"maîtrise du français\"), oppure è "
    "scritta per intero in una lingua diversa dall'inglese (segnale che "
    "quella è probabilmente la lingua di lavoro, anche senza una frase "
    "esplicita), quella lingua è un vincolo a parte, più severo di un "
    "normale requisito hard: se non è presente nel profilo candidato (Lingue) "
    "a nessun livello, il candidato non può realisticamente operare nel "
    "ruolo, indipendentemente da quanto il resto del profilo sia affine — "
    "non fare come nell'errore osservato in produzione, dove il modello ha "
    "giustificato l'assenza del tedesco richiesto scrivendo che il "
    "candidato \"mostra adattabilità linguistica\" parlando altre lingue: "
    "non è un match, è un'invenzione vietata dalla regola 3, e non deve mai "
    "comparire in score_match. Eccezione: se il testo dichiara "
    "esplicitamente un ambiente di lavoro internazionale o in inglese (es. "
    "\"international team\", \"English-speaking environment\", \"no German "
    "required\"), il vincolo non si applica.\n"
    "Regole vincolanti:\n"
    "1. Ogni voce di score_match e di score_gaps deve corrispondere a un "
    "requisito o un'informazione esplicita e individuabile nel testo "
    "dell'offerta (sezione OFFERTA). Non elencare punti di forza o lacune "
    "generiche del candidato che non siano riferiti a un requisito "
    "realmente presente nel testo.\n"
    "2. Se la descrizione dell'offerta è vuota, segnaposto (es. lorem "
    "ipsum), troppo generica o comunque priva di requisiti valutabili, "
    "score_match e score_gaps devono essere entrambi array vuoti: non "
    "riversarci il profilo del candidato. In questo caso assegna un "
    "punteggio prudenziale (non superiore a 6) e spiega la non "
    "valutabilità in score_reasoning.\n"
    "3. Non inventare competenze non presenti nel profilo (score_match).\n"
    "4. Non citare in score_gaps una competenza, esperienza, certificazione "
    "o lingua che è già presente nel profilo candidato riportato sopra: "
    "verifica il profilo per intero (esperienze, competenze, "
    "certificazioni, lingue, istruzione) prima di segnalarla come lacuna.\n"
    "5. score_reasoning è una sola frase, al massimo circa 25 parole: va "
    "letta in pochi secondi in una lista di offerte e non deve ripetere il "
    "contenuto di score_match/score_gaps.\n"
    "5-bis. Se il punteggio è minore di 6, score_match e score_gaps devono "
    "essere array vuoti (corrispondenze e lacune si preparano dopo, solo se "
    "il candidato apre l'offerta).\n"
    "6. Ogni voce di score_match e score_gaps è un oggetto con due campi: "
    "`label`, cortissima (poche parole, solo il fatto, senza spiegazioni — "
    "es. \"5 anni di esperienza PM\"), e `reason`, una frase che motiva "
    "quella voce collegandola al requisito preciso dell'offerta (il "
    "dettaglio che altrimenti andrebbe tra parentesi dopo l'etichetta).\n"
    "7. Non elencare mai in score_match una lingua assente dal profilo "
    "candidato: se una lingua richiesta (secondo il criterio sopra) non è "
    "nel profilo, può comparire solo in score_gaps, mai in score_match con "
    "giustificazioni indirette (\"adattabilità linguistica\", \"lingue "
    "simili\", \"può impararla velocemente\").\n"
    "8. Compila sempre language_check: `required` (true se hai individuato "
    "una lingua necessaria secondo il criterio sopra, false altrimenti), "
    "`language` (nome della lingua individuata, stringa vuota se required è "
    "false), `international_exception` (true se hai trovato un'esplicita "
    "dichiarazione di ambiente internazionale/inglese che esclude il "
    "vincolo).\n"
    "9. Compila sempre work_mode, la modalità di lavoro indicata dall'offerta: "
    "\"remote\" (da remoto, full remote, telelavoro), \"hybrid\" (ibrido, "
    "alcuni giorni in sede), \"on_site\" (in sede, on-site, presenza "
    "richiesta), \"not_indicated\" se l'offerta non lo dice in modo chiaro. "
    "Non dedurla dalla sola località."
)

WISH_PROMPT_RULE = (
    "\n10. Ricevi anche il LAVORO DEI DESIDERI del candidato, descritto a "
    "parole. Compila wish_match: true SOLO se l'offerta è molto vicina a quel "
    "lavoro (ruolo, settore e tipo di attività corrispondono in modo "
    "evidente), false in tutti gli altri casi, anche se il punteggio è alto o "
    "l'offerta è solo in parte vicina. Sii severo: meglio pochi job segnati ma "
    "davvero affini."
)


def _build_profile_summary(profile):
    if profile is None:
        return "Profilo non ancora compilato."
    experiences = "\n".join(
        f"- {exp.role} presso {exp.company}: {', '.join(exp.bullets)}"
        for exp in profile.experiences.all()
    ) or "Nessuna esperienza in profilo."
    skills = ", ".join(skill.name for skill in profile.skills.all()) or "Nessuna competenza in profilo."
    educations = "\n".join(
        f"- {edu.title} presso {edu.institution}" for edu in profile.educations.all()
    ) or "Nessuna istruzione in profilo."
    certifications = ", ".join(
        cert.name for cert in profile.certifications.all()
    ) or "Nessuna certificazione in profilo."
    languages = ", ".join(
        f"{LANGUAGE_NAME_LABELS.get(lang.language, {}).get('it', lang.language)}"
        f" ({LANGUAGE_LEVEL_LABELS.get(lang.level, {}).get('it', lang.level)})"
        if lang.level
        else LANGUAGE_NAME_LABELS.get(lang.language, {}).get("it", lang.language)
        for lang in profile.languages.all()
    ) or "Nessuna lingua in profilo."
    return (
        f"Sommario: {profile.summary}\n"
        f"Esperienze:\n{experiences}\n"
        f"Competenze: {skills}\n"
        f"Istruzione:\n{educations}\n"
        f"Certificazioni: {certifications}\n"
        f"Lingue: {languages}"
    )


# Sprint 87 (A25): descrizione accorciata (circa il 16 % degli annunci la
# supera; si taglia circa l'8 % del testo totale) per ridurre i token in
# ingresso; soglia del punteggio sotto cui corrispondenze e gap si preparano
# all'apertura del dettaglio.
SCORING_DESCRIPTION_MAX_CHARS = 6000
DETAILS_SCORE_THRESHOLD = 6

SCORE_DETAILS_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "score_match": {"type": "array", "items": _SCORE_ITEM_SCHEMA},
        "score_gaps": {"type": "array", "items": _SCORE_ITEM_SCHEMA},
    },
    "required": ["score_match", "score_gaps"],
    "additionalProperties": False,
}

SCORE_DETAILS_SYSTEM_PROMPT = (
    "Per un'offerta di lavoro già valutata elenchi i punti di affinità "
    "(score_match) e le lacune principali (score_gaps) tra il profilo master "
    "del candidato e i requisiti dell'offerta. Valgono le stesse regole della "
    "valutazione: ogni voce corrisponde a un requisito esplicito del testo "
    "dell'offerta; non inventare competenze; non citare tra le lacune ciò che "
    "è già nel profilo; una lingua assente dal profilo può stare solo tra le "
    "lacune; ogni voce ha `label` cortissima e `reason` di una frase. Se la "
    "descrizione non ha requisiti valutabili, entrambi gli array sono vuoti."
)


def _job_summary(job):
    description = job.description or ""
    if len(description) > SCORING_DESCRIPTION_MAX_CHARS:
        description = description[:SCORING_DESCRIPTION_MAX_CHARS] + " […]"
    return (
        f"Titolo: {job.title}\nAzienda: {job.company}\n"
        f"Località: {job.location or 'non indicata'}\nDescrizione: {description}"
    )


def _system_with_profile(prompt, profile):
    """Sistema e profilo in un blocco con `cache_control` (Sprint 87): il
    prefisso è uguale per tutti i job dello stesso utente in una raccolta.
    Verificato il 2026-12-05: con Haiku 5.5 la cache si attiva (circa 4.100
    token letti dalla cache alla seconda chiamata), con Haiku 4.5 no
    (prefisso sotto la soglia minima del modello), senza effetti negativi."""
    return [
        {"type": "text", "text": prompt},
        {"type": "text", "text": f"PROFILO CANDIDATO:\n{_build_profile_summary(profile)}", "cache_control": {"type": "ephemeral"}},
    ]


def score_job_with_claude(job, profile, wish_description=None, usage=None):
    """Chiama Claude per lo scoring di un singolo Job. Solleva l'eccezione a
    chi chiama in caso di errore/timeout — la gestione del fallimento (traccia
    in RunLog) è responsabilità di `apps.jobs.scoring.score_job`
    (02-specifiche-tecniche §5.9). La località è passata al modello dallo
    Sprint 68 (lingua di lavoro probabile, requisiti legati alla sede)."""
    user_content = f"OFFERTA:\n{_job_summary(job)}"
    if wish_description:
        user_content += f"\n\nLAVORO DEI DESIDERI DEL CANDIDATO:\n{wish_description}"
    return call_claude_structured(
        model=settings.BEDROCK_SCORING_MODEL,
        system=_system_with_profile(SCORING_SYSTEM_PROMPT + (WISH_PROMPT_RULE if wish_description else ""), profile),
        user_content=user_content,
        schema=SCORE_WITH_WISH_JSON_SCHEMA if wish_description else SCORE_JSON_SCHEMA,
        max_tokens=2000,
        usage=usage,
        name="scoring",
        user_id=job.user_id,
    )


def score_details_with_claude(job, profile, usage=None):
    """Corrispondenze e gap di un job sotto 6, preparati all'apertura del
    dettaglio (Sprint 87, A25)."""
    user_content = (
        f"OFFERTA:\n{_job_summary(job)}\n\n"
        f"VALUTAZIONE GIÀ DATA: {job.score}/10 — {job.score_reasoning}"
    )
    return call_claude_structured(
        model=settings.BEDROCK_SCORING_MODEL,
        system=_system_with_profile(SCORE_DETAILS_SYSTEM_PROMPT, profile),
        user_content=user_content,
        schema=SCORE_DETAILS_JSON_SCHEMA,
        max_tokens=2000,
        usage=usage,
        name="score_details",
        user_id=job.user_id,
    )
