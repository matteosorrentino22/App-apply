# Link al modulo dell'azienda (Sprint 91, SPEC-DELTA A34b): la fonte dà solo
# il link LinkedIn anche per le candidature esterne, quindi il link vero si
# legge dalla pagina pubblica dell'annuncio (lo stesso endpoint guest
# dell'import da link) **solo al momento della candidatura**: una pagina per
# ogni "Candidati" di un Executive, mai in serie né in background.
import html
import re
from urllib.parse import parse_qs, unquote, urlsplit

import requests

from apps.jobs.sources.apify_linkedin import (
    LINKEDIN_GUEST_JOB_URL,
    LINKEDIN_GUEST_TIMEOUT_SECONDS,
    LINKEDIN_GUEST_USER_AGENT,
)

from .netguard import is_public_url

_JOB_ID = re.compile(r"/jobs/view/(?:[\w-]*-)?(?P<id>\d+)")
# Il pulsante "Candidati" esterno della pagina guest porta il link di
# reindirizzamento di LinkedIn (`/jobs/view/externalApply/<id>?url=…`) in un
# elemento nascosto `<code id="applyUrl"><!--"…"--></code>`; per sicurezza si
# guarda anche qualunque link `externalApply` della pagina.
_APPLY_CODE = re.compile(r'<code[^>]*id="applyUrl"[^>]*>\s*<!--\s*"?(?P<url>[^"<]+?)"?\s*-->', re.S)
_EXTERNAL_APPLY = re.compile(r'(?P<url>https?://[^"\'\s<>]*externalApply[^"\'\s<>]*)')


def linkedin_job_id(url):
    match = _JOB_ID.search(url or "")
    return match.group("id") if match else None


def _target_from_redirect(redirect_url):
    parts = urlsplit(html.unescape(redirect_url))
    values = parse_qs(parts.query).get("url")
    if not values:
        return None
    target = unquote(values[0]).strip()
    return target or None


def extract_form_url(page_html):
    candidates = []
    match = _APPLY_CODE.search(page_html or "")
    if match:
        candidates.append(match.group("url"))
    candidates.extend(m.group("url") for m in _EXTERNAL_APPLY.finditer(page_html or ""))
    for candidate in candidates:
        target = _target_from_redirect(candidate)
        if target and valid_form_url(target):
            return target
    return None


def valid_form_url(url):
    host = (urlsplit(url).hostname or "").lower()
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        return False
    return len(url) <= 2000 and is_public_url(url)


def fetch_form_url(job_url):
    """Link al modulo dell'azienda o None (pagina assente, limite di
    richieste di LinkedIn, link mancante o non valido)."""
    job_id = linkedin_job_id(job_url)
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
    return extract_form_url(response.text)
