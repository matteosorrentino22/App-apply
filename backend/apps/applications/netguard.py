# Blocco SSRF dell'agente delle candidature (Sprint 91, proposta §8): il
# browser gira nella rete Docker accanto a `db`, `redis` e `web`. Si accettano
# solo http(s) sulle porte 80/443 verso host che risolvono **solo** a
# indirizzi pubblici; nomi senza punto (servizi compose, `localhost`) e
# indirizzi privati, di loopback, link-local (metadati del provider),
# riservati o multicast sono rifiutati.
import ipaddress
import socket
from functools import lru_cache
from urllib.parse import urlsplit

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {None, 80, 443}


def _is_public_ip(value):
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


@lru_cache(maxsize=512)
def _host_is_public(host):
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return _is_public_ip(host)
    except ValueError:
        pass
    if "." not in host or host.endswith((".local", ".internal", ".localhost")):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError, OSError):
        return False
    addresses = {info[4][0] for info in infos}
    return bool(addresses) and all(_is_public_ip(address) for address in addresses)


def is_public_url(url):
    try:
        parts = urlsplit(url or "")
        port = parts.port
    except ValueError:
        return False
    if parts.scheme not in ALLOWED_SCHEMES or port not in ALLOWED_PORTS:
        return False
    if parts.username or parts.password:
        return False
    return _host_is_public(parts.hostname)


def registrable_domain(host):
    """Ultimi due livelli del nome (tre per i domini come `co.uk`): basta per
    tenere il browser sul sito del modulo senza una lista dei suffissi."""
    labels = (host or "").lower().rstrip(".").split(".")
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in {"co", "com", "ac", "gov", "org", "net"}:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def host_matches(host, domains):
    host = (host or "").lower().rstrip(".")
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)
