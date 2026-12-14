# Browser dell'agente delle candidature (Sprint 91, proposta §6–§8):
# Playwright + Chromium headless nel servizio `worker-apply`, un browser alla
# volta, contesto pulito a ogni esecuzione (nessun cookie salvato, nessun
# login). Tutte le richieste passano dal controllo SSRF di `netguard`; i
# documenti (pagine e iframe) solo verso i domini del modulo, con i
# reindirizzamenti seguiti un passo alla volta (il route di Playwright non
# vede i reindirizzamenti) e i download, i service worker e i permessi
# disattivati.
#
# Nessuna query al database qui dentro: il ciclo di Playwright gira nel
# thread e Django rifiuterebbe l'ORM ("async context"). Chi usa la sessione
# legge i dati prima e scrive dopo.
import logging
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from django.conf import settings

from . import tls
from .netguard import host_matches, is_public_url, registrable_domain

logger = logging.getLogger(__name__)

SNAPSHOT_JS = (Path(__file__).with_name("snapshot.js")).read_text()
NAVIGATION_TIMEOUT_MS = 45_000
ACTION_TIMEOUT_MS = 10_000
MAX_REDIRECTS = 10

# Domini degli ATS più diffusi: un modulo aperto su un sito dell'azienda può
# stare in un iframe o reindirizzare a uno di questi.
KNOWN_ATS_DOMAINS = (
    "greenhouse.io", "lever.co", "myworkdayjobs.com", "myworkday.com", "workday.com", "smartrecruiters.com",
    "ashbyhq.com", "workable.com", "recruitee.com", "personio.de", "personio.com", "teamtailor.com",
    "bamboohr.com", "jobvite.com", "icims.com", "successfactors.com", "successfactors.eu", "taleo.net",
    "oraclecloud.com", "breezy.hr", "jazzhr.com", "applytojob.com", "join.com", "inrecruiting.com",
    "zohorecruit.com", "zohorecruit.eu", "softgarden.io", "rippling.com", "pinpointhq.com", "comeet.com",
    # Sprint 92: ATS frequenti negli annunci svizzeri e tedeschi.
    "umantis.com", "dvinci-hr.com", "dvinci.de", "jobalino.ch", "abacuscity.ch", "prospective.ch", "myworkdaysite.com",
    "softgarden.de", "refline.ch",
    # Sprint 94: modulo in iframe sul sito di un'azienda svizzera.
    "dualoo.com",
)
ATS_NAMES = {
    "greenhouse.io": "Greenhouse", "lever.co": "Lever", "myworkdayjobs.com": "Workday", "myworkday.com": "Workday",
    "workday.com": "Workday", "smartrecruiters.com": "SmartRecruiters", "ashbyhq.com": "Ashby",
    "workable.com": "Workable", "recruitee.com": "Recruitee", "personio.de": "Personio", "personio.com": "Personio",
    "teamtailor.com": "Teamtailor", "bamboohr.com": "BambooHR", "jobvite.com": "Jobvite", "icims.com": "iCIMS",
    "successfactors.com": "SuccessFactors", "successfactors.eu": "SuccessFactors", "taleo.net": "Taleo",
    "oraclecloud.com": "Oracle", "inrecruiting.com": "InRecruiting", "softgarden.io": "softgarden",
    "umantis.com": "Umantis", "dvinci-hr.com": "d.vinci", "dvinci.de": "d.vinci", "join.com": "JOIN",
    "jobalino.ch": "jobalino", "abacuscity.ch": "Abacus", "prospective.ch": "prospective", "myworkdaysite.com": "Workday",
    "softgarden.de": "softgarden", "refline.ch": "Refline", "jobs.sap.com": "SuccessFactors", "dualoo.com": "dualoo",
}
# Nomi dei servizi compose: anche se un reindirizzamento di una risorsa
# sfuggisse al controllo, il browser non li risolve.
HOST_RESOLVER_RULES = ",".join(
    f"MAP {name} ~NOTFOUND" for name in ("db", "redis", "web", "worker", "worker-apply", "beat", "caddy", "frontend", "localhost")
)
# Sprint 94: anche immagini e font, per la memoria di Chromium (script,
# AJAX e i file caricati nel modulo passano).
BLOCKED_RESOURCES = {"image", "font", "media", "websocket", "eventsource", "manifest"}
# Sprint 94: un iframe nella pagina dell'annuncio può contenere il modulo di
# un ATS qualunque, ma non captcha, pubblicità, video, social, chat o banner
# dei cookie.
EMBED_BLOCKLIST = (
    "google.com", "gstatic.com", "googleapis.com", "recaptcha.net", "hcaptcha.com", "cloudflare.com",
    "doubleclick.net", "googlesyndication.com", "googletagmanager.com", "google-analytics.com",
    "youtube.com", "youtube-nocookie.com", "vimeo.com", "facebook.com", "facebook.net", "twitter.com", "x.com",
    "linkedin.com", "instagram.com", "tiktok.com", "intercom.io", "zendesk.com", "zdassets.com", "tawk.to",
    "crisp.chat", "livechatinc.com", "hubspot.com", "cookiebot.com", "usercentrics.eu", "onetrust.com",
    "cookielaw.org", "trustarc.com", "didomi.io", "hotjar.com", "maps.google.com", "openstreetmap.org",
)
# Sprint 95: widget dei captcha (iframe) che il modulo usa per il proprio
# invio, anche invisibili (es. Lever chiama hCaptcha al clic su "Submit" e
# invia solo quando il widget risponde). Si lasciano caricare come in un
# browser normale, senza mai leggerli né risolverli: se chiedono una prova
# visibile, la candidatura va all'utente (motivo captcha).
CAPTCHA_WIDGET_DOMAINS = ("hcaptcha.com", "recaptcha.net", "challenges.cloudflare.com")
CAPTCHA_PATH_RE = re.compile(r"^/recaptcha/")
# Sprint 95: errori di rete all'apertura (il sito non risponde al nostro
# server): motivo "unreachable", non un errore nostro.
UNREACHABLE_RE = re.compile(
    r"ERR_(CONNECTION_(REFUSED|RESET|CLOSED|TIMED_OUT|FAILED)|NAME_NOT_RESOLVED|TIMED_OUT|ADDRESS_UNREACHABLE|"
    r"INTERNET_DISCONNECTED|NETWORK_CHANGED|EMPTY_RESPONSE)|ECONNREFUSED|ECONNRESET|ETIMEDOUT|ENOTFOUND|EAI_AGAIN|"
    r"EHOSTUNREACH|ENETUNREACH|socket hang up|[Tt]imeout \d+ms exceeded|timed out"
)
# Sprint 95: banner dei cookie che coprono il modulo (es. il velo scuro di
# OneTrust intercetta il clic d'invio). Solo dentro i contenitori del
# consenso: prima "rifiuta"/"solo necessari", poi "chiudi", infine "accetta".
CONSENT_JS = """() => {
  const visible = (el) => {
    const style = window.getComputedStyle(el)
    const rect = el.getBoundingClientRect()
    return style.visibility !== 'hidden' && style.display !== 'none' && rect.width > 0 && rect.height > 0
  }
  const BOXES = '#onetrust-consent-sdk, #onetrust-banner-sdk, #onetrust-pc-sdk, #CybotCookiebotDialog, #usercentrics-root, ' +
    '#didomi-host, #truste-consent-track, .osano-cm-window, .cc-window, #cookie-law-info-bar, ' +
    '[id*="cookie" i], [class*="cookie" i], [id*="consent" i], [class*="consent" i], [aria-label*="cookie" i]'
  const IDS = ['#onetrust-reject-all-handler', '.ot-pc-refuse-all-handler', '#CybotCookiebotDialogBodyButtonDecline',
    '#CybotCookiebotDialogBodyLevelButtonLevelOptinDeclineAll']
  const REJECT = /^(reject( all| all cookies)?|decline( all)?|refuse( all)?|deny( all)?|only (necessary|essential|required)( cookies)?|(use |allow |accept )?(only )?(strictly )?(necessary|essential|required) (cookies )?only|necessary cookies|continue without accepting|alle ablehnen|ablehnen|nur (notwendige|erforderliche|essenzielle)( cookies)?( akzeptieren| zulassen)?|rifiuta( tutti| tutto)?|solo (cookie )?(necessari|essenziali|tecnici)|tout refuser|refuser( tout)?|continuer sans accepter|rechazar( todo| todas)?)$/i
  const CLOSE = /^(close|dismiss|chiudi|schliessen|schließen|fermer|cerrar|×|✕|x)$/i
  const ACCEPT = /^(accept( all)?( cookies)?|allow( all)?( cookies)?|agree|i agree|ok|got it|alle akzeptieren|akzeptieren|zustimmen|alle zulassen|accetta( tutti| tutto)?|accetto|tout accepter|accepter|j'accepte|aceptar( todo| todas)?)$/i
  const label = (el) => (el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim()
  const boxes = Array.from(document.querySelectorAll(BOXES)).filter((box) => box !== document.body && box !== document.documentElement && visible(box))
  if (!boxes.length) return ''
  const buttons = []
  for (const box of boxes) {
    for (const el of box.querySelectorAll('button, a[role="button"], [role="button"], input[type="button"], input[type="submit"]')) {
      if (visible(el) && !buttons.includes(el)) buttons.push(el)
    }
  }
  const pick = IDS.map((sel) => document.querySelector(sel)).find((el) => el && visible(el)) ||
    buttons.find((el) => REJECT.test(label(el))) || buttons.find((el) => CLOSE.test(label(el)) ||
    CLOSE.test(el.getAttribute('aria-label') || '')) || buttons.find((el) => ACCEPT.test(label(el)))
  if (!pick) return ''
  pick.click()
  return label(pick) || 'close'
}"""
FORM_LIKE_JS = """() => {
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 }
  const fields = Array.from(document.querySelectorAll('input, textarea, select')).filter((el) =>
    !['hidden', 'submit', 'button', 'reset', 'image', 'search'].includes((el.type || '').toLowerCase()) && visible(el))
  return fields.length >= 2 || Boolean(document.querySelector('input[type=file]'))
}"""
THANKS_RE = re.compile(
    r"thank you|thanks for applying|application (has been )?(received|submitted)|we('| ha)ve received|"
    r"grazie per (la tua|aver)|candidatura (è stata )?(inviata|ricevuta)|abbiamo ricevuto|"
    r"vielen dank|bewerbung (ist )?eingegangen|merci pour votre candidature|gracias por (tu|su) (candidatura|solicitud)|"
    # Sprint 94: conferme dei moduli in AJAX (es. WordPress) in fondo alla pagina.
    r"merci pour votre message|(candidature|message) a (bien )?été (envoyée?|reçue?|transmise?|enregistrée?)|"
    r"avons bien reçu|inviata con successo|erfolgreich (übermittelt|gesendet|versendet|eingereicht)|"
    r"successfully (submitted|sent)|submitted successfully",
    re.I,
)


def ats_name(host):
    for domain, name in ATS_NAMES.items():
        if host_matches(host, (domain,)):
            return name
    return ""


class FormBlocked(Exception):
    """Pagina non raggiungibile o fuori dai domini permessi."""

    unreachable = False
    detail = ""


class ElementNotFound(Exception):
    pass


class SignInFailed(Exception):
    """Sprint 95 (strada A): accesso non eseguito (campo o pulsante non
    utilizzabile). Mai con il testo dell'errore di Playwright, che potrebbe
    contenere i valori scritti."""


class ValueNotAccepted(Exception):
    """Sprint 94: il campo è rimasto vuoto dopo la compilazione."""


class ClickBlocked(Exception):
    """Sprint 95: un altro elemento copre il pulsante e Playwright non ha mai
    fatto il clic (nemmeno dopo aver chiuso il banner dei cookie)."""


def _not_dispatched(exc):
    # Playwright riprova il clic finché l'elemento sotto il puntatore non è
    # il pulsante: se scade così, il clic non è mai arrivato al pulsante (nel
    # log compare anche "performing click action", ma l'evento è fermato
    # prima di raggiungere la pagina; un clic fatto ha "click action done").
    text = str(exc)
    return "intercepts pointer events" in text and "click action done" not in text


_DAY_FIRST_DATE_RE = re.compile(r"^\s*(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\s*$")


def iso_date(value):
    # Sprint 94: i campi <input type="date"> accettano solo AAAA-MM-GG; le
    # date nelle risposte sono spesso GG-MM-AAAA (o con / e .).
    match = _DAY_FIRST_DATE_RE.match(value)
    if not match:
        return value
    day, month, year = (int(part) for part in match.groups())
    return f"{year:04d}-{month:02d}-{day:02d}" if 1 <= day <= 31 and 1 <= month <= 12 else value


# Sprint 95 (R8): mese e anno da "09/2022", "2022-09", "Sep 2022"…
_MONTH_PREFIXES = {
    **{name: index for index, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)},
    **{name: index for index, name in enumerate(("gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"), 1)},
    "mär": 3, "mai": 5, "okt": 10, "dez": 12,
}


def month_year(value):
    text = (value or "").strip().lower()
    if match := re.fullmatch(r"(\d{1,2})\s*[-/.]\s*(\d{4})", text):
        month, year = int(match[1]), int(match[2])
    elif match := re.fullmatch(r"(\d{4})\s*[-/.]\s*(\d{1,2})(?:\s*[-/.]\s*\d{1,2})?", text):
        year, month = int(match[1]), int(match[2])
    elif match := re.fullmatch(r"([^\W\d_]{3,})\.?\s+(\d{4})", text):
        month, year = _MONTH_PREFIXES.get(match[1][:3], 0), int(match[2])
    else:
        return None
    return (year, month) if 1 <= month <= 12 and 1900 <= year <= 2100 else None


def _allowed_private_hosts():
    # Solo per i test con moduli finti in locale (mai in produzione).
    return set(getattr(settings, "APPLY_ALLOW_PRIVATE_HOSTS", ()) or ())


def request_allowed(url):
    host = (urlsplit(url).hostname or "").lower()
    if host and host in _allowed_private_hosts():
        return True
    return is_public_url(url)


class FormSession:
    """Una sessione del browser su un modulo. Uso:

    with FormSession(form_url) as session:
        snapshot = session.snapshot()
    """

    def __init__(self, start_url, any_public_host=False):
        self.start_url = start_url
        host = (urlsplit(start_url).hostname or "").lower()
        self.allowed_domains = {registrable_domain(host), host, *KNOWN_ATS_DOMAINS}
        # Sprint 92: la ricerca del link passa dal sito carriere all'ATS, quindi
        # le pagine possono stare su qualunque host pubblico (resta il blocco
        # SSRF). La compilazione resta sui domini del modulo.
        self.any_public_host = any_public_host
        self.document_status = None
        self.document_headers = {}
        self.blocked = []
        # Sprint 94: host degli iframe accettati (modulo di un ATS qualunque
        # nella pagina dell'annuncio) e quelli che sembrano un modulo.
        self.embedded_hosts = set()
        self._embedded_forms = set()
        # Sprint 93: host con la catena del certificato incompleta e come
        # sono stati aperti ({host: (modo, contesto)}), con le note per Admin.
        self.tls_hosts = {}
        self.tls_events = []
        self._opening = False
        self._redirects = 0
        # Sprint 95: richieste che scrivono (POST, PUT…) verso i domini del
        # modulo, per sapere se un invio è partito; errore di rete
        # dell'ultima apertura; banner dei cookie chiusi.
        self.writes = []
        self.fetch_error = ""
        self.consent_closed = []
        # Sprint 95 (R11): risposte marcate dal CDN come verifica anti-robot
        # (`cf-mitigated: challenge`) per i dati della pagina: (stato, host).
        self.challenged = []
        self._playwright = None
        self._browser = None
        self.page = None

    # -- ciclo di vita ---------------------------------------------------
    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--no-first-run",
                "--disable-extensions",
                "--disable-background-networking",
                "--disable-sync",
                "--metrics-recording-only",
                "--mute-audio",
                f"--host-resolver-rules={HOST_RESOLVER_RULES}",
            ],
        )
        context = self._browser.new_context(
            accept_downloads=False,
            service_workers="block",
            permissions=[],
            viewport={"width": 1280, "height": 1600},
            java_script_enabled=True,
            bypass_csp=False,
            ignore_https_errors=False,
        )
        context.set_default_timeout(ACTION_TIMEOUT_MS)
        context.set_default_navigation_timeout(NAVIGATION_TIMEOUT_MS)
        context.route("**/*", self._guard)
        # Finestre nuove (target=_blank, window.open): si chiudono; se
        # puntano a un dominio permesso si apre lo stesso indirizzo qui.
        context.on("page", self._on_new_page)
        self.page = context.new_page()
        self.page.on("dialog", lambda dialog: dialog.dismiss())
        # Sprint 94: richieste in corso, per aspettare le risposte AJAX
        # ("networkidle" scatta una volta sola, al primo caricamento).
        self._inflight = set()
        self.page.on("request", lambda request: self._inflight.add(request))
        self.page.on("requestfinished", lambda request: self._inflight.discard(request))
        self.page.on("requestfailed", lambda request: self._inflight.discard(request))
        # Sprint 95 (R11): un portale a pagina singola resta vuoto se il CDN
        # risponde con una verifica alle sue richieste di dati (documento 200).
        self.page.on("response", self._on_response)
        return self

    def _on_response(self, response):
        try:
            if response.headers.get("cf-mitigated") == "challenge" and response.request.resource_type in (
                "document", "fetch", "xhr",
            ):
                self.challenged.append((response.status, (urlsplit(response.url).hostname or "").lower()))
        except Exception:
            pass

    def __exit__(self, *exc):
        try:
            if self._browser is not None:
                self._browser.close()
        finally:
            if self._playwright is not None:
                self._playwright.stop()
        return False

    def _on_new_page(self, new_page):
        if self.page is None or new_page is self.page:
            return
        target = new_page.url
        try:
            new_page.close()
        except Exception:
            pass
        if target and target != "about:blank" and self._document_allowed(target):
            try:
                self.goto(target)
            except FormBlocked:
                pass

    # -- rete ------------------------------------------------------------
    def _document_allowed(self, url):
        host = (urlsplit(url).hostname or "").lower()
        if self.any_public_host:
            return request_allowed(url)
        return request_allowed(url) and (host_matches(host, self.allowed_domains) or host in _allowed_private_hosts())

    def _embed_allowed(self, request, host):
        """Sprint 94: iframe di primo livello nella pagina dell'annuncio (già
        su un dominio permesso), su un host pubblico che non sia un widget.
        Solo i documenti dell'iframe: la pagina principale resta sui domini
        del modulo."""
        if host_matches(host, EMBED_BLOCKLIST):
            return False
        try:
            frame = request.frame
            main = self.page.main_frame
            if frame is main or frame.parent_frame is not main or not self._document_allowed(main.url):
                return False
        except Exception:
            return False
        self.embedded_hosts.add(host)
        return True

    def _captcha_widget(self, request, url, host):
        """Sprint 95: iframe di un widget captcha (mai la pagina principale)."""
        if not (host_matches(host, CAPTCHA_WIDGET_DOMAINS) or (host_matches(host, ("google.com",)) and CAPTCHA_PATH_RE.match(urlsplit(url).path))):
            return False
        try:
            return request.frame is not self.page.main_frame
        except Exception:
            return False

    def _is_main(self, request):
        try:
            return self.page is not None and request.frame == self.page.main_frame
        except Exception:
            return False

    def form_writes(self, since=0):
        """Sprint 95: richieste che scrivono verso i domini del modulo (o
        degli iframe del modulo) dopo la posizione `since`."""
        hosts = self.writes[since:]
        return [h for h in hosts if (host_matches(h, self.allowed_domains) or h in self.embedded_hosts or h in _allowed_private_hosts())
                and not host_matches(h, CAPTCHA_WIDGET_DOMAINS)]

    def _guard(self, route):
        request = route.request
        url = request.url
        if url.startswith(("data:", "blob:", "about:")):
            return route.continue_()
        if not request_allowed(url):
            self.blocked.append(urlsplit(url).hostname or url[:60])
            return route.abort("blockedbyclient")
        if request.resource_type in BLOCKED_RESOURCES:
            return route.abort("blockedbyclient")
        host = (urlsplit(url).hostname or "").lower()
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            self.writes.append(host)
        if request.resource_type != "document":
            if host in self.tls_hosts:
                return self._fulfill_with_tls(route, request, url, host, document=False)
            return route.continue_()
        if not self._document_allowed(url) and not self._captcha_widget(request, url, host) and not self._embed_allowed(request, host):
            self.blocked.append(host or url[:60])
            return route.abort("blockedbyclient")
        if host in self.tls_hosts:
            return self._fulfill_with_tls(route, request, url, host, document=True)
        # Documento: la richiesta la fa Playwright senza seguire i
        # reindirizzamenti, così ogni passo torna qui ed è controllato.
        try:
            response = route.fetch(max_redirects=0)
        except Exception as exc:
            # Sprint 93: forse la catena del certificato è incompleta.
            if urlsplit(url).scheme == "https" and self._repair_tls(url, host):
                return self._fulfill_with_tls(route, request, url, host, document=True)
            if UNREACHABLE_RE.search(str(exc)) and self._is_main(request):
                self.fetch_error = f"{host}: {str(exc)[:150]}"
            return route.abort("failed")
        if not self._document_response(request, url, response.status, response.headers):
            return route.abort("blockedbyclient")
        return route.fulfill(response=response)

    def _document_response(self, request, url, status, headers):
        """Stato e reindirizzamenti di un documento; False se va bloccato."""
        try:
            main_frame = self.page is not None and request.frame == self.page.main_frame
        except Exception:
            main_frame = False
        if main_frame:
            self.document_status = status
            self.document_headers = {k.lower(): v for k, v in (headers or {}).items()}
        location = (headers or {}).get("location")
        if 300 <= status < 400 and location:
            target = urljoin(url, location)
            if not request_allowed(target):
                self.blocked.append(urlsplit(target).hostname or target[:60])
                return False
            # Durante l'apertura del link (spesso un link di tracciamento) i
            # reindirizzamenti fissano i domini del modulo; dopo, no.
            if self._opening and main_frame:
                self._redirects += 1
                if self._redirects > MAX_REDIRECTS:
                    return False
                host = (urlsplit(target).hostname or "").lower()
                self.allowed_domains.update({host, registrable_domain(host)})
        return True

    def _repair_tls(self, url, host):
        """Strada 1 (intermedio dall'AIA) o 2 (solo catena incompleta, mai
        certificati scaduti, di altri domini o autofirmati): vedi tls.py."""
        parts = urlsplit(url)
        try:
            found = tls.diagnose(host, parts.port or 443, allowed=request_allowed)
        except tls.TlsRefused as exc:
            self.tls_events.append({"host": host, "mode": "refused", "note": f"{host}: {exc}"[:200]})
            return False
        except Exception as exc:
            logger.info("Controllo del certificato non riuscito (%s)", type(exc).__name__)
            return False
        if found is None:
            return False
        mode, context, note = found
        if mode == tls.MODE_UNVERIFIED and not self.any_public_host:
            # La connessione non verificata serve solo a leggere pagine
            # pubbliche nella ricerca del link: compilazione e invio (CV e
            # dati dell'utente) solo con la catena verificata.
            note = f"{host}: catena incompleta, niente dati su una connessione non verificata"
            self.tls_events.append({"host": host, "mode": "refused", "note": note})
            return False
        self.tls_hosts[host] = (mode, context)
        self.tls_events.append({"host": host, "mode": mode, "note": note[:200]})
        logger.info("Certificato: %s", note)
        return True

    def _fulfill_with_tls(self, route, request, url, host, document):
        _mode, context = self.tls_hosts[host]
        try:
            headers = request.all_headers()
        except Exception:
            headers = dict(request.headers)
        try:
            status, response_headers, body = tls.fetch(url, request.method, headers, request.post_data_buffer, context)
        except Exception as exc:
            logger.info("Pagina con il certificato riparato non letta (%s)", type(exc).__name__)
            return route.abort("failed")
        if document and not self._document_response(request, url, status, response_headers):
            return route.abort("blockedbyclient")
        return route.fulfill(status=status, headers=response_headers, body=body)

    # -- navigazione -----------------------------------------------------
    def goto(self, url, timeout_ms=None, settle_ms=5000):
        self.fetch_error = ""
        self.challenged = []
        try:
            self.page.goto(url, wait_until="domcontentloaded", **({"timeout": timeout_ms} if timeout_ms else {}))
        except Exception as exc:
            blocked = FormBlocked(str(exc)[:200])
            # Sprint 95: il sito non risponde (connessione rifiutata, scaduta,
            # nome inesistente): non è un errore nostro né un blocco anti-bot.
            blocked.unreachable = bool(self.fetch_error or UNREACHABLE_RE.search(str(exc)))
            blocked.detail = self.fetch_error or str(exc)[:200]
            raise blocked from exc
        self.settle(settle_ms)
        if not self._document_allowed(self.page.url):
            raise FormBlocked("dominio non permesso")

    def open(self):
        self._opening = True
        try:
            self.goto(self.start_url)
        finally:
            self._opening = False
        self.dismiss_consent()

    def dismiss_consent(self):
        """Sprint 95: chiude il banner dei cookie della pagina (solo i
        contenitori del consenso). Restituisce il testo del pulsante premuto."""
        try:
            clicked = self.page.main_frame.evaluate(CONSENT_JS)
        except Exception:
            return ""
        if clicked:
            self.consent_closed.append(clicked[:40])
            self.page.wait_for_timeout(600)
        return clicked

    def _click(self, locator):
        try:
            locator.click()
        except Exception as exc:
            if not _not_dispatched(exc):
                raise
            # Banner dei cookie sopra il pulsante: si chiude e si riprova una volta.
            if not self.dismiss_consent():
                raise ClickBlocked(str(exc)[:200]) from exc
            try:
                locator.click()
            except Exception as again:
                if _not_dispatched(again):
                    raise ClickBlocked(str(again)[:200]) from again
                raise

    def wait_quiet(self, timeout_ms=15000, quiet_ms=700):
        """Sprint 94: aspetta che non ci siano richieste di pagina, script o
        AJAX in corso per `quiet_ms` (al massimo `timeout_ms`)."""
        deadline = time.monotonic() + timeout_ms / 1000
        quiet_since = None
        while time.monotonic() < deadline:
            busy = any(r.resource_type in ("document", "script", "xhr", "fetch") for r in list(self._inflight))
            now = time.monotonic()
            if busy:
                quiet_since = None
            elif quiet_since is None:
                quiet_since = now
            elif now - quiet_since >= quiet_ms / 1000:
                return True
            self.page.wait_for_timeout(100)
        return False

    def settle(self, timeout_ms=5000):
        try:
            self.page.wait_for_load_state("networkidle", timeout=timeout_ms)
        except Exception:
            pass
        time.sleep(0.3)

    # -- lettura della pagina --------------------------------------------
    def _frames(self):
        frames = [self.page.main_frame]
        for frame in self.page.frames:
            if frame is self.page.main_frame:
                continue
            if frame.url and self._document_allowed(frame.url):
                frames.append(frame)
            elif frame.url and self._embedded_form(frame):
                frames.append(frame)
        return frames

    def _embedded_form(self, frame):
        """Sprint 94: iframe di un altro host nella pagina dell'annuncio, solo
        se contiene un modulo (una volta visto, l'host resta: gli id dei campi
        non cambiano tra una lettura e l'altra)."""
        host = (urlsplit(frame.url).hostname or "").lower()
        if host not in self.embedded_hosts or not request_allowed(frame.url):
            return False
        try:
            if frame.parent_frame is not self.page.main_frame:
                return False
            if host not in self._embedded_forms and frame.evaluate(FORM_LIKE_JS):
                self._embedded_forms.add(host)
        except Exception:
            return False
        return host in self._embedded_forms

    def snapshot(self):
        """Campi e pulsanti di pagina e iframe del modulo, uniti."""
        merged = None
        for index, frame in enumerate(self._frames()):
            try:
                data = frame.evaluate(SNAPSHOT_JS, f"f{index}")
            except Exception:
                continue
            if merged is None:
                merged = data
                continue
            merged["fields"].extend(data["fields"])
            merged["buttons"].extend(data["buttons"])
            merged["errors"].extend(data["errors"])
            merged["has_password"] = merged["has_password"] or data["has_password"]
            merged["captcha"] = merged["captcha"] or data["captcha"]
            if len(merged["text"]) < 2500:
                merged["text"] = (merged["text"] + " " + data["text"])[:2500]
        return merged or {"url": self.page.url, "title": "", "headings": [], "fields": [], "buttons": [], "errors": [], "has_password": False, "captcha": "", "text": ""}

    def _locator(self, element_id):
        for frame in self._frames():
            locator = frame.locator(f'[data-aa-id="{element_id}"]')
            if locator.count():
                return frame, locator.first
        raise ElementNotFound(element_id)

    # -- azioni ----------------------------------------------------------
    def fill(self, element_id, value, kind="text"):
        frame, locator = self._locator(element_id)
        if kind == "combobox":
            self._click(locator)
            locator.fill(value)
            time.sleep(0.8)
            option = frame.locator('[role="option"]').filter(has_text=value).first
            if option.count():
                option.click()
            else:
                locator.press("Enter")
            return
        if locator.evaluate("el => el.isContentEditable"):
            self._click(locator)
            locator.press("Control+A")
            locator.type(value)
            self._blur(locator)
            return
        is_date = locator.evaluate("el => el.type") == "date"
        if is_date:
            value = iso_date(value)
        try:
            locator.fill(value)
        except Exception:
            if is_date:  # formato non valido per <input type="date">
                raise ValueNotAccepted(element_id)
            raise
        # Sprint 95: alcuni ATS (es. Phenom) convalidano il campo solo quando
        # lo si lascia ("change"/"blur"): senza, l'email resta "non valida".
        self._blur(locator)
        try:
            accepted = locator.input_value(timeout=2000)
        except Exception:
            return  # campo sostituito dal sito dopo la compilazione: non si controlla
        target = month_year(value)
        if target and month_year(accepted) != target and self._pick_month(frame, locator, *target) is not None:
            if month_year(locator.input_value(timeout=2000)) != target:
                raise ValueNotAccepted(element_id)
            return
        if value.strip() and not accepted:
            raise ValueNotAccepted(element_id)

    def _pick_month(self, frame, locator, year, month):
        # Sprint 95 (R8): selettore di mesi (react-datepicker, es. Phenom) che
        # non accetta il testo scritto e rimette il valore di prima: si apre,
        # si sceglie l'anno (menu dell'intestazione o frecce) e si clicca il
        # mese. None se il campo non ha un selettore di mesi.
        if not locator.evaluate("el => !!el.closest('.react-datepicker-wrapper, .react-datepicker__input-container')"):
            return None
        self._click(locator)
        popup = frame.locator(".react-datepicker:visible").first
        try:
            popup.wait_for(state="visible", timeout=3000)
        except Exception:
            return None
        if not popup.locator(".react-datepicker__month-text").count():
            locator.press("Escape")
            return None

        def shown():
            # "month 2022-01": l'anno mostrato, indipendente dalla lingua.
            listbox = popup.locator(".react-datepicker__month[aria-label]").first
            found = re.search(r"(\d{4})-\d{2}", (listbox.get_attribute("aria-label") or "") if listbox.count() else "")
            return int(found[1]) if found else None

        if shown() != year:
            for select in popup.locator("select").all():
                try:
                    select.select_option(str(year), timeout=2000)
                    break
                except Exception:
                    continue
        for _ in range(80):
            current = shown()
            if current in (None, year):
                break
            direction = "previous" if current > year else "next"
            arrow = popup.locator(f'button[aria-label^="{direction.title()}"], .react-datepicker__navigation--{direction}').first
            if not arrow.count():
                break
            arrow.click()
        cell = popup.locator(f".react-datepicker__month-text.react-datepicker__month-{month - 1}").first
        if shown() not in (None, year) or not cell.count() or "disabled" in (cell.get_attribute("class") or ""):
            locator.press("Escape")
            return False
        cell.click()
        self._blur(locator)
        return True

    @staticmethod
    def _blur(locator):
        try:
            locator.blur(timeout=2000)
        except Exception:
            pass

    def select(self, element_id, option, kind="select"):
        frame, locator = self._locator(element_id)
        if kind == "radio":
            name = locator.get_attribute("name")
            radios = frame.locator(f'input[type="radio"][name="{name}"]') if name else locator
            for index in range(radios.count()):
                radio = radios.nth(index)
                # Sprint 95: lo stesso testo dell'opzione mostrato all'agente
                # (snapshot.js lo segna su ogni pulsante radio).
                label = radio.evaluate(
                    "el => (el.dataset.aaOption || (el.labels && el.labels[0] && el.labels[0].innerText) || el.value || '').replace(/\\s+/g, ' ').trim()"
                )
                if label.lower() == option.lower() or (option.lower() in label.lower() and len(option) > 2):
                    try:
                        radio.check(force=True)
                    except Exception:
                        # Sprint 95: la scelta non ha cambiato stato. Un banner
                        # dei cookie comparso dopo l'apertura copre la pagina
                        # (il clic forzato colpisce il velo, R4) o il sito è
                        # occupato (analisi del CV appena caricato, R3): si
                        # chiude il banner, si aspetta la pagina ferma e si
                        # riprova, poi con un clic dal DOM.
                        self.dismiss_consent()
                        self.wait_quiet(timeout_ms=15000)
                        try:
                            radio.check(force=True)
                        except Exception as exc:
                            radio.evaluate("el => el.click()")
                            if not radio.is_checked():
                                raise ValueNotAccepted(f"{element_id}: {option}") from exc
                    return
            raise ElementNotFound(f"{element_id}: {option}")
        if kind == "combobox":
            return self.fill(element_id, option, kind="combobox")
        try:
            locator.select_option(label=option)
        except Exception:
            locator.select_option(value=option)

    def check(self, element_id, checked=True):
        _, locator = self._locator(element_id)
        try:
            locator.set_checked(checked, force=True)
        except Exception:
            # Sprint 94: caselle personalizzate (input coperto da un elemento
            # grafico che non cambia stato al clic di Playwright): clic dal DOM,
            # poi controllo dello stato.
            if locator.is_checked() != checked:
                # Sprint 95 (R4): anche un banner dei cookie comparso dopo.
                self.dismiss_consent()
                locator.evaluate("el => el.click()")
            if locator.is_checked() != checked:
                raise

    def password_visible(self):
        for frame in self._frames():
            try:
                if frame.locator('input[type="password"]:visible').count():
                    return True
            except Exception:
                continue
        return False

    def sign_in(self, username_id, button_id, username, password):
        """Sprint 95 (Parte 4, strada A): accesso con le credenziali salvate
        dall'utente, scritte dal sistema (mai dal modello). True se dopo il
        clic il campo password non c'è più (accesso riuscito)."""
        try:
            frame, user_field = self._locator(username_id)
            user_field.fill(username)
            password_field = frame.locator('input[type="password"]:visible').first
            if not password_field.count():
                raise ElementNotFound("password")
            password_field.fill(password)
            _, button = self._locator(button_id)
            self._click(button)
        except Exception:
            raise SignInFailed() from None
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and self.password_visible():
            time.sleep(0.5)
        self.wait_quiet(timeout_ms=10000)
        return not self.password_visible()

    def upload(self, element_id, path):
        _, locator = self._locator(element_id)
        locator.set_input_files(path)

    def click(self, element_id):
        _, locator = self._locator(element_id)
        url_before = self.page.url
        # Sprint 94: un link che apre una nuova scheda (es. "Jetzt bewerben"
        # verso l'ATS) si apre qui, se il dominio è permesso: la nuova scheda
        # nasce vuota e il suo indirizzo arriva dopo.
        href = locator.evaluate("el => { const a = el.closest('a[href]'); return a && a.target === '_blank' ? a.href : '' }")
        if href and href.startswith(("http://", "https://")) and self._document_allowed(href):
            self.goto(href)
            return self.page.url != url_before
        self._click(locator)
        self.settle()
        return self.page.url != url_before

    def screenshot(self):
        try:
            return self.page.screenshot(full_page=True, type="png")
        except Exception:
            logger.warning("Screenshot del modulo non riuscito")
            return b""

    def page_text(self):
        parts = []
        for frame in self._frames():
            try:
                parts.append(frame.evaluate("() => document.body ? document.body.innerText : ''")[:200000])
            except Exception:
                pass
        return " ".join(parts)

    def looks_confirmed(self, snapshot, url_before, text_before=None):
        """Dopo il clic di invio: testo di ringraziamento o un indirizzo da
        conferma, e nessun errore di validazione visibile."""
        # Sprint 94: un messaggio di conferma in un riquadro role="alert" non
        # è un errore.
        if [error for error in snapshot["errors"] if not THANKS_RE.search(error)]:
            return False
        text = " ".join([snapshot["title"], *snapshot["headings"], snapshot["text"]])
        if THANKS_RE.search(text):
            return True
        if text_before is not None:
            # Sprint 94: conferma comparsa in fondo a una pagina lunga, oltre
            # l'estratto del testo: conta solo se prima del clic non c'era.
            def count(value):
                return sum(1 for _ in THANKS_RE.finditer(value))

            if count(self.page_text()) > count(text_before):
                return True
        path = urlsplit(snapshot["url"]).path.lower()
        return snapshot["url"] != url_before and any(word in path for word in ("thank", "confirm", "success", "submitted", "grazie"))
