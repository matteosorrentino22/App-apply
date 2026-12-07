import html
import re

import requests
from django.conf import settings
from django.utils.dateparse import parse_datetime

# Actor Apify per la raccolta LinkedIn (02-specifiche-tecniche-v3.md §5.3).
# Non è un segreto: il token di autenticazione, quello sì, viene letto da
# variabile d'ambiente (settings.APIFY_API_TOKEN), mai cablato nell'URL.
APIFY_ACTOR = "cheap_scraper~linkedin-job-scraper"
APIFY_RUN_SYNC_URL = (
    f"https://api.apify.com/v2/acts/{APIFY_ACTOR}/run-sync-get-dataset-items"
)

# Endpoint pubblico non autenticato usato solo per l'import manuale di un
# singolo job (Sprint 24): evita di passare da Apify — con i suoi tempi
# variabili (§5.2) e il consumo di credito — per recuperare i dettagli di
# un link già noto. Verificato senza rate-limiting apprezzabile su richieste
# ripetute; nessuna chiave richiesta.
LINKEDIN_GUEST_JOB_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"
LINKEDIN_GUEST_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
LINKEDIN_GUEST_TIMEOUT_SECONDS = 15

# Il tempo di risposta della chiamata sincrona a questo actor è molto
# variabile sotto carico (osservato tra ~10s e oltre 60s per lo stesso
# identico payload): un timeout di 60s con zero retry falliva l'intero ciclo
# notturno in modo intermittente. Timeout più ampio + un retry riducono il
# fallimento a un evento raro senza introdurre una libreria di retry esterna.
REQUEST_TIMEOUT_SECONDS = 180
MAX_ATTEMPTS = 2

# Sprint 87 (SPEC-DELTA A23): una chiamata per ricerca, con `maxItems` =
# tetto della ricerca (Ruolo Pro 100 / Free 30, Azienda Pro 150 / Free 50,
# Lavoro dei desideri 30, dal `.env`). Costo misurato il 2026-12-05: circa
# 0,02 $ di avvio per chiamata (anche con 0 job) più circa 0,0007 $ per job
# restituito; nessun minimo di 150 risultati (era scritto qui per errore).
# Limite di sicurezza della fonte, mai superato dai tetti.
MAX_ITEMS_PER_CALL = 150

# Chiamata di prova del 2026-12-05 (scheda dello Sprint 87): la lista
# `locations` e il solo paese ("Italy") funzionano; la fonte **non rispetta
# l'ordine** degli elementi (lancia le combinazioni insieme e il tetto si
# riempie con quelle che arrivano prima) e accetta solo le finestre "",
# r86400 (24 ore), r604800 (7 giorni), r2592000 (30 giorni). Decisione del
# committente: una sola chiamata per ricerca, nessuna promessa di priorità
# (sceglie lo screening), 24 ore anche il lunedì. Le alternative restano qui:
# - `LOCATIONS_FIELD`: "locations" (lista in una chiamata) o "location"
#   (campo vecchio: una chiamata per località);
# - `ITEMS_STRATEGY`: "single_call" o "per_item" (una chiamata per elemento,
#   tetto diviso; circa 0,02 $ in più per ogni elemento oltre il primo);
# - `country_wide_locations()`: località per "tutto il paese".
LOCATIONS_FIELD = "locations"
ITEMS_STRATEGY = "single_call"
# Sprint 88 (A28): 7 giorni per la prima raccolta di chi si registra nel weekend.
WINDOW_TO_PUBLISHED_AT = {24: "r86400", 168: "r604800"}


def country_wide_locations(country):
    return [country]


# Sprint 84: raggio intorno a ogni città (valori ammessi dalla fonte: 5, 10,
# 15, 25, 50 miglia) e modalità di lavoro nel formato della fonte.
SEARCH_RADIUS_MILES = "25"
WORK_MODE_TO_SOURCE = {"remote": "remote", "hybrid": "hybrid", "on_site": "on-site"}

# Sprint 82: stipendio da `salaryInfo` ("$91000.00", "€45,000", "$16.75").
SALARY_VALUE_PATTERN = re.compile(r"^([^\d]*)(\d[\d,]*(?:\.\d+)?)(.*)$")
CONTRACT_TYPE_MAP = {
    "full-time": "full_time",
    "part-time": "part_time",
    "temporary": "temporary",
    "contract": "contract",
    "internship": "internship",
    "volunteer": "volunteer",
    "other": "other",
}

# Per le ricerche di tipo Company, `keyword` resta un termine neutro fisso
# invece dei nomi azienda: verificato con chiamate reali (2026-08-15) che
# metterci anche i nomi azienda fa scattare la ricerca semantica di LinkedIn,
# che aggira `companyInclude` e torna aziende non pertinenti (solo ~25% dei
# risultati erano dell'azienda cercata — lo stesso identico problema di
# sprint-23 "Bug 2"). Con keyword neutro, `companyInclude` filtra al 100%.
# Due termini invece di uno solo per un recall leggermente migliore (testato:
# "jobs" da solo 37 risultati, "jobs"+"hiring" uniti 38, entrambi al 100% di
# pertinenza) — l'actor unisce i risultati dei singoli termini deduplicando.
COMPANY_SEARCH_KEYWORDS = ["jobs", "hiring"]


class ApifyLinkedInSource:
    """Fonte offerte LinkedIn via Apify.

    Implementa l'interfaccia attesa da `apps.jobs.collection`: `fetch(searches,
    window_hours, limit)` → lista di dict normalizzati (`external_id`, `title`,
    `company`, `location`, `description`, `apply_url`, `published_at`, `salary`,
    `applicants_count`, `applicants_bucket`, `recruiter_name`,
    `recruiter_profile_url`).
    """

    def fetch(self, searches, window_hours, limit):
        """Tutte le offerte di tutti i gruppi; solleva l'errore del primo
        gruppo fallito. La raccolta usa `fetch_groups`, che invece isola gli
        errori per gruppo."""
        offers = []
        for group in self.fetch_groups(searches, window_hours):
            if group["error"] is not None:
                raise group["error"]
            offers.extend(group["offers"])
        return offers

    def fetch_groups(self, searches, window_hours):
        """Una chiamata per ricerca attiva (Sprint 87, A23, al posto dei gruppi
        per tipo × città dello sprint-39). Un errore su una ricerca non fa
        perdere le altre (Sprint 68): ogni elemento del risultato è
        `{"label", "offers", "error", "search"}`. Ogni offerta porta
        `saved_search_id` (la ricerca della chiamata) e `search_type`."""
        results = []
        for search in searches:
            label = self._label(search)
            try:
                offers = self._fetch_search(search, window_hours)
            except Exception as exc:
                results.append({"label": label, "offers": [], "error": exc, "search": search})
                continue
            results.append({"label": label, "offers": offers, "error": None, "search": search})
        return results

    def _label(self, search):
        where = search.country if search.whole_country else f"{', '.join(search.cities)} · {search.country}"
        kind = "desiderio" if search.is_wish else search.search_type
        return f"{kind} #{search.pk} · {len(search.items)} elementi · {where}" + (
            f" · {search.work_mode}" if search.work_mode else ""
        )

    def _locations(self, search):
        if search.whole_country:
            return country_wide_locations(search.country)
        return [f"{city}, {search.country}" for city in search.cities]

    def build_payloads(self, search, window_hours, max_results):
        """Payload della fonte per una ricerca: di solito uno solo (tutti gli
        elementi e tutte le località); più di uno solo se le costanti in cima
        lo chiedono (una località o un elemento per chiamata)."""
        from apps.searches.models import SavedSearch

        is_company = search.search_type == SavedSearch.SearchType.COMPANY
        locations = self._locations(search)
        location_sets = [locations] if LOCATIONS_FIELD == "locations" else [[loc] for loc in locations]
        if is_company or ITEMS_STRATEGY == "single_call":
            item_sets = [list(search.items)]
        else:
            item_sets = [[item] for item in search.items]
        calls = [(items, locs) for items in item_sets for locs in location_sets]
        # Tetto diviso tra le chiamate, con il resto alle prime (priorità).
        base, extra = divmod(max_results, len(calls))
        payloads = []
        for index, (items, locs) in enumerate(calls):
            limit = min(MAX_ITEMS_PER_CALL, base + (1 if index < extra else 0))
            if limit < 1:
                continue
            payload = {
                "keyword": COMPANY_SEARCH_KEYWORDS if is_company else items,
                "publishedAt": self._published_at_filter(window_hours),
                "maxItems": limit,
                "saveOnlyUniqueItems": True,
            }
            if LOCATIONS_FIELD == "locations":
                payload["locations"] = locs
            else:
                payload["location"] = locs[0]
            if not search.whole_country:
                # Sprint 84 (A17): raggio di 25 miglia (~40 km) intorno a ogni città.
                payload["distance"] = SEARCH_RADIUS_MILES
            if is_company:
                payload["companyInclude"] = items
            if search.work_mode:
                # Sprint 84 (A18, solo Pro): filtro della fonte, non garantito
                # con il motore di ricerca "AI" di LinkedIn (la modalità del job
                # la ricava comunque l'AI nello scoring).
                payload["workType"] = [WORK_MODE_TO_SOURCE[search.work_mode]]
            payloads.append(payload)
        return payloads

    def _fetch_search(self, search, window_hours):
        from apps.searches.models import SavedSearch, max_results_per_search

        is_company = search.search_type == SavedSearch.SearchType.COMPANY
        offers = []
        seen = set()
        for payload in self.build_payloads(search, window_hours, max_results_per_search(search)):
            raw_items = self._post_with_retry(payload).json()
            for item in raw_items:
                if is_company:
                    # `searchString` varrebbe qui "jobs"/"hiring" (il keyword
                    # neutro): sostituito con l'azienda reale del job.
                    item["searchString"] = item.get("companyName") or item.get("company") or ""
                offer = self._normalize_item(item)
                if offer["external_id"] in seen:
                    continue
                seen.add(offer["external_id"])
                offer["saved_search_id"] = search.pk
                offer["search_type"] = search.search_type
                offer["from_wish"] = search.is_wish
                if search.is_wish:
                    # Ricerca nascosta del lavoro dei desideri (Sprint 84): le
                    # keyword non devono comparire ("Trovato con: …").
                    offer["matched_search"] = ""
                offers.append(offer)
        return offers

    def fetch_by_url(self, url):
        """Recupera i dettagli di una singola offerta a partire dal suo link
        (import manuale, Sprint 14) con una richiesta diretta a LinkedIn,
        senza passare da Apify (Sprint 24 — vedi nota sull'endpoint guest
        sopra). Ritorna `None` se il job non esiste più o il link non è
        riconoscibile."""
        job_id = self._extract_job_id(url)
        if job_id is None:
            return None

        try:
            response = requests.get(
                LINKEDIN_GUEST_JOB_URL.format(id=job_id),
                headers={"User-Agent": LINKEDIN_GUEST_USER_AGENT},
                timeout=LINKEDIN_GUEST_TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            return None

        if response.status_code != 200:
            return None

        return self._parse_guest_posting(response.text, url, job_id)

    def _extract_job_id(self, url):
        match = re.search(r"/jobs/view/(?:[\w-]*-)?(?P<id>\d+)", url or "")
        return match.group("id") if match else None

    def _parse_guest_posting(self, page_html, url, job_id):
        title = self._extract_tag_text(
            page_html, r'class="[^"]*topcard__title[^"]*">(.*?)</h2>'
        )
        company = self._extract_tag_text(
            page_html, r'topcard__org-name-link[^>]*>(.*?)</a>'
        )
        location = self._extract_tag_text(
            page_html, r'class="topcard__flavor topcard__flavor--bullet">(.*?)</span>'
        )
        description = self._extract_description(page_html)

        if not title or not description:
            return None

        return {
            "external_id": job_id,
            "title": title,
            "company": company,
            "location": location,
            "description": description,
            "apply_url": url,
            "published_at": None,
            "salary": "",
            "matched_search": "",
            # La pagina guest pubblica di LinkedIn non mostra né il numero di
            # candidati né chi ha pubblicato l'annuncio (info riservate agli
            # utenti loggati): dato semplicemente non disponibile per import
            # da link, a differenza della raccolta via actor Apify.
            "applicants_count": None,
            "applicants_bucket": "",
            "recruiter_name": "",
            "recruiter_profile_url": "",
        }

    def _extract_tag_text(self, page_html, pattern):
        match = re.search(pattern, page_html, re.S)
        if not match:
            return ""
        return html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()

    def _extract_description(self, page_html):
        match = re.search(
            r'show-more-less-html__markup[^"]*">(.*?)</div>', page_html, re.S
        )
        if not match:
            return ""
        text = match.group(1)
        text = re.sub(r"<br\s*/?>", "\n", text)
        text = re.sub(r"</li>", "\n", text)
        text = re.sub(r"<li[^>]*>", "- ", text)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        return text.strip()

    def _post_with_retry(self, payload):
        last_error = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = requests.post(
                    APIFY_RUN_SYNC_URL,
                    headers={"Authorization": f"Bearer {settings.APIFY_API_TOKEN}"},
                    json=payload,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                last_error = exc
        raise last_error

    @staticmethod
    def _experience_level(value):
        """`experienceLevel` della fonte (stringa o lista): "Internship",
        "Entry level", "Associate", "Mid-Senior level", "Director",
        "Executive"; "Not Applicable" (il caso più frequente) = vuoto."""
        if isinstance(value, list):
            value = value[0] if value else ""
        value = str(value or "").strip()
        return "" if value.casefold() in ("", "not applicable") else value

    @staticmethod
    def _years_required(value):
        """Anni di esperienza richiesti (il massimo trovato) da
        `yearsOfExperience`, lista di `{years: "3+", context}`; None se assente."""
        found = []
        for entry in value if isinstance(value, list) else []:
            match = re.search(r"\d+", str((entry or {}).get("years", "")) if isinstance(entry, dict) else str(entry))
            if match:
                found.append(int(match.group()))
        return max(found) if found else None

    def _published_at_filter(self, window_hours):
        """Finestra degli annunci nel formato della fonte (solo 24 ore, 7 o
        30 giorni)."""
        if window_hours in WINDOW_TO_PUBLISHED_AT:
            return WINDOW_TO_PUBLISHED_AT[window_hours]
        if window_hours <= 24:
            return "r86400"
        if window_hours <= 24 * 7:
            return "r604800"
        return "r2592000"

    def _normalize_item(self, item):
        applicants_count, applicants_bucket = self._parse_applicants_count(
            item.get("applicationsCount")
        )
        return {
            "external_id": str(item.get("id") or item.get("jobId") or ""),
            "title": item.get("title") or item.get("jobTitle") or "",
            "company": item.get("company") or item.get("companyName") or "",
            "location": item.get("location") or "",
            "description": item.get("description") or item.get("jobDescription") or "",
            "apply_url": item.get("applyUrl") or item.get("jobUrl") or item.get("link") or "",
            "published_at": self._parse_published_at(
                item.get("publishedAt") or item.get("postedAt")
            ),
            # Sprint 82: la fonte usa `salaryInfo` (lista di stringhe), non
            # `salary`: prima lo stipendio restava sempre vuoto.
            "salary": self._format_salary(item.get("salaryInfo")) or (item.get("salary") or ""),
            "contract_type": self._normalize_contract_type(item.get("contractType")),
            "matched_search": item.get("searchString") or "",
            "applicants_count": applicants_count,
            "applicants_bucket": applicants_bucket,
            "recruiter_name": item.get("posterFullName") or "",
            "recruiter_profile_url": item.get("posterProfileUrl") or "",
            # Sprint 87 (A24): solo per lo screening, non salvati sul job.
            "experience_level": self._experience_level(item.get("experienceLevel")),
            "years_required": self._years_required(item.get("yearsOfExperience")),
            # Sprint 90: EXTERNAL / EASY_APPLY → external / easy_apply.
            "apply_type": {"EXTERNAL": "external", "EASY_APPLY": "easy_apply"}.get(str(item.get("applyType") or "").upper(), ""),
        }

    def _format_salary(self, raw_value):
        """`salaryInfo` di Apify è una lista di 1 o 2 stringhe (es.
        ["$91000.00", "$136500.00"]): diventa "$91.000 – $136.500" (simbolo
        della fonte, decimali ".00" tolti, migliaia con il punto, decimali
        veri con la virgola). Nessun periodo né conversione di valuta (la
        fonte non li indica, SPEC-DELTA A16). Stringhe non riconosciute
        restano come sono; il risultato sta nei 255 caratteri di `salary`."""
        if isinstance(raw_value, str):
            raw_value = [raw_value]
        if not isinstance(raw_value, list):
            return ""
        parts = []
        for value in raw_value[:2]:
            if not isinstance(value, str) or not value.strip():
                continue
            match = SALARY_VALUE_PATTERN.match(value.strip())
            if not match:
                parts.append(value.strip())
                continue
            prefix, number, suffix = match.groups()
            amount = float(number.replace(",", ""))
            if amount.is_integer():
                text = f"{int(amount):,}".replace(",", ".")
            else:
                whole, decimals = f"{amount:,.2f}".split(".")
                text = f"{whole.replace(',', '.')},{decimals}"
            parts.append(f"{prefix}{text}{suffix}".strip())
        return " – ".join(parts)[:255]

    def _normalize_contract_type(self, raw_value):
        """`contractType` di Apify (valori di LinkedIn: "Full-time",
        "Part-time", "Temporary", "Contract", "Internship", "Volunteer",
        "Other") → codice di `Job.ContractType`; vuoto se assente o ignoto."""
        if not isinstance(raw_value, str):
            return ""
        return CONTRACT_TYPE_MAP.get(raw_value.strip().casefold(), "")

    def _parse_applicants_count(self, raw_value):
        """`applicationsCount` da Apify è una stringa: un intero puro quando
        LinkedIn mostra il numero esatto, altrimenti una delle due fasce
        testuali fisse osservate ("Be among the first 25 applicants" /
        "Over 200 applicants") quando non lo mostra. Ritorna
        (applicants_count, applicants_bucket): sempre uno dei due None/vuoto,
        entrambi None/vuoti se il formato non è nessuno dei tre casi noti."""
        if not isinstance(raw_value, str):
            return None, ""
        raw_value = raw_value.strip()
        if raw_value.isdigit():
            return int(raw_value), ""
        if "first 25" in raw_value:
            return None, "under_25"
        if "Over 200" in raw_value:
            return None, "over_200"
        return None, ""

    def _parse_published_at(self, raw_value):
        """Converte la data restituita da Apify in un `datetime` prima che
        arrivi a `Job.objects.create()` (campo `DateTimeField`, non accetta
        una stringa grezza)."""
        if not isinstance(raw_value, str):
            return None
        return parse_datetime(raw_value)
