# Link al modulo dell'azienda incollato dall'utente (Sprint 92, A35): deve
# essere un indirizzo pubblico (blocco SSRF di `netguard`) e non di
# LinkedIn. La lettura del link dalla pagina pubblica dell'annuncio su
# LinkedIn (Sprint 91, A34b) è stata tolta: nei log di produzione non ha
# mai restituito un link (la pagina guest non lo contiene più).
from urllib.parse import urlsplit

from .netguard import is_public_url

MAX_FORM_URL = 2000


def is_linkedin_url(url):
    try:
        host = (urlsplit((url or "").strip()).hostname or "").lower()
    except ValueError:
        return False
    if not host and "linkedin." in (url or "").lower():
        return True
    return host == "linkedin.com" or host.endswith(".linkedin.com") or host == "lnkd.in"


def valid_form_url(url):
    return bool(url) and len(url) <= MAX_FORM_URL and not is_linkedin_url(url) and is_public_url(url)
