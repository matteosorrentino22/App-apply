# Sprint 93 (SPEC-DELTA A36c): siti con la catena del certificato incompleta.
#
# Chromium completa da solo la catena scaricando il certificato intermedio
# dall'indirizzo indicato nel certificato del sito (AIA); la lettura dei
# documenti del browser dell'agente passa invece da `route.fetch` di
# Playwright (per controllare ogni reindirizzamento, browser.py), che non lo
# fa e fallisce. Qui si fa come un browser normale, nell'ordine deciso dal
# committente:
#   1. si scarica l'intermedio dall'AIA e la connessione resta verificata
#      fino a una radice fidata del sistema;
#   2. se non basta, si ignora l'errore SOLO per la catena incompleta o non
#      verificabile di quell'host: mai per certificati scaduti, emessi per un
#      altro dominio o autofirmati.
# Ogni caso viene registrato (note della ricerca in Admin, RunLog).
import datetime
import http.client
import ipaddress
import logging
import socket
import ssl
import urllib.request
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, pkcs7
from cryptography.x509.oid import AuthorityInformationAccessOID, ExtensionOID

logger = logging.getLogger(__name__)

# Codici OpenSSL di una catena incompleta o non verificabile: 2 issuer non
# trovato, 20 issuer locale non trovato, 21 primo certificato non
# verificabile. Tutti gli altri (scaduto 10, autofirmato 18/19, nome 62…)
# fanno rifiutare il sito.
CHAIN_ERRORS = {2, 20, 21}
AIA_MAX_BYTES = 64_000
TIMEOUT = 10
HOP_BY_HOP = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "upgrade", "te", "trailer", "host",
              "content-length", "accept-encoding"}
MODE_AIA = "chain_completed"
MODE_UNVERIFIED = "unverified"


class TlsRefused(Exception):
    """Certificato non accettabile (scaduto, di un altro dominio,
    autofirmato o catena non riparabile)."""


def base_context():
    """Contesto verificato con le radici del sistema (sostituito nei test).
    Senza PARTIAL_CHAIN: un intermedio aggiunto non diventa una radice, la
    catena deve arrivare comunque a una radice fidata."""
    context = ssl.create_default_context()
    context.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    return context


def _connect(host, port, context):
    sock = socket.create_connection((host, port), timeout=TIMEOUT)
    try:
        return context.wrap_socket(sock, server_hostname=host)
    except Exception:
        sock.close()
        raise


def _leaf(host, port):
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with _connect(host, port, context) as conn:
        return x509.load_der_x509_certificate(conn.getpeercert(binary_form=True))


def _aia_urls(cert):
    try:
        access = cert.extensions.get_extension_for_oid(ExtensionOID.AUTHORITY_INFORMATION_ACCESS).value
    except x509.ExtensionNotFound:
        return []
    return [
        item.access_location.value for item in access
        if item.access_method == AuthorityInformationAccessOID.CA_ISSUERS
        and isinstance(item.access_location, x509.UniformResourceIdentifier)
    ][:3]


def _parse_certs(data):
    for loader in (
        lambda d: [x509.load_der_x509_certificate(d)],
        lambda d: [x509.load_pem_x509_certificate(d)],
        pkcs7.load_der_pkcs7_certificates,
        pkcs7.load_pem_pkcs7_certificates,
    ):
        try:
            certs = loader(data)
        except Exception:
            continue
        if certs:
            return certs
    return []


def _download(url, allowed):
    if urlsplit(url).scheme not in ("http", "https") or not allowed(url):
        return []
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as response:  # noqa: S310 (solo http/https pubblici)
            data = response.read(AIA_MAX_BYTES + 1)
    except Exception as exc:
        logger.info("Certificato intermedio non scaricato (%s)", type(exc).__name__)
        return []
    return _parse_certs(data) if len(data) <= AIA_MAX_BYTES else []


def _hostname_matches(cert, host):
    try:
        names = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
    except x509.ExtensionNotFound:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        return address in names.get_values_for_type(x509.IPAddress)
    host = host.lower().rstrip(".")
    for name in names.get_values_for_type(x509.DNSName):
        name = name.lower().rstrip(".")
        if name == host:
            return True
        if name.startswith("*.") and host.count(".") == name.count(".") and host.endswith(name[1:]):
            return True
    return False


def check_leaf(cert, host, now=None):
    """Condizioni dell'eccezione (strada 2): valido oggi, emesso per questo
    host, non autofirmato."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not (cert.not_valid_before_utc <= now <= cert.not_valid_after_utc):
        raise TlsRefused("certificato scaduto o non ancora valido")
    if not _hostname_matches(cert, host):
        raise TlsRefused("certificato emesso per un altro dominio")
    if cert.issuer == cert.subject:
        raise TlsRefused("certificato autofirmato")


def diagnose(host, port=443, allowed=lambda url: True):
    """None se la connessione verificata funziona già (l'errore era un
    altro); altrimenti (modo, contesto, nota). TlsRefused se il certificato
    non si può accettare."""
    try:
        _connect(host, port, base_context()).close()
        return None
    except ssl.SSLCertVerificationError as exc:
        code, message = exc.verify_code, exc.verify_message
    except (OSError, ssl.SSLError):
        return None
    if code not in CHAIN_ERRORS:
        raise TlsRefused(f"certificato non valido: {message}")
    leaf = _leaf(host, port)
    for url in _aia_urls(leaf):
        certs = _download(url, allowed)
        if not certs:
            continue
        context = base_context()
        context.load_verify_locations(cadata="".join(c.public_bytes(Encoding.PEM).decode() for c in certs))
        try:
            _connect(host, port, context).close()
        except ssl.SSLError:
            continue
        return MODE_AIA, context, f"{host}: catena completata con l'intermedio dall'AIA"
    check_leaf(leaf, host)
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return MODE_UNVERIFIED, context, f"{host}: catena incompleta, connessione non verificata"


def fetch(url, method, headers, body, context):
    """Una richiesta senza seguire i reindirizzamenti (li ricontrolla il
    browser): (status, intestazioni, corpo)."""
    parts = urlsplit(url)
    conn = http.client.HTTPSConnection(parts.hostname, parts.port or 443, context=context, timeout=TIMEOUT * 3)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    clean = {k: v for k, v in headers.items() if k.lower() not in HOP_BY_HOP and not k.startswith(":")}
    clean["Accept-Encoding"] = "identity"
    try:
        conn.request(method, path, body=body, headers=clean)
        response = conn.getresponse()
        data = response.read()
        result = {}
        for key, value in response.getheaders():
            key = key.lower()
            if key in HOP_BY_HOP or key == "content-encoding":
                continue
            result[key] = f"{result[key]}\n{value}" if key in result else value
        return response.status, result, data
    finally:
        conn.close()
