"""Sprint 95 (Parte 4, strada A): accessi ai portali salvati dall'utente.

Utente e password si cifrano con Fernet (chiave `PORTAL_CREDENTIALS_KEY`,
solo nel .env): una copia del database da sola non basta a leggerli. Si
decifrano solo nel worker, nel momento dell'accesso, e non finiscono mai nei
log, in RunLog, in Langfuse o al modello AI (vedi `mask`)."""

import re
import threading
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from .models import PortalCredential

HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MASK = "[accesso salvato]"


def _fernet():
    key = settings.PORTAL_CREDENTIALS_KEY
    return Fernet(key.encode()) if key else None


def available():
    return _fernet() is not None


def encrypt(text):
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token):
    fernet = _fernet()
    if fernet is None:
        return ""
    try:
        return fernet.decrypt(token.encode()).decode()
    except InvalidToken:
        return ""


def host_of(value):
    """Sito da un indirizzo o da un nome: minuscolo, senza "www."."""
    text = (value or "").strip().lower()
    if "//" not in text:
        text = "https://" + text
    try:
        host = (urlsplit(text).hostname or "").rstrip(".")
    except ValueError:
        return ""
    return host.removeprefix("www.")


def normalize_host(value):
    """Il sito scritto dall'utente, solo se è un nome di dominio."""
    host = host_of(value)
    return host if HOST_RE.match(host) else ""


def for_host(user, url_or_host):
    """L'accesso salvato per questo sito (o un suo dominio padre), il più
    specifico."""
    host = host_of(url_or_host)
    if not host or user is None:
        return None
    matches = [c for c in PortalCredential.objects.filter(user=user) if host == c.host or host.endswith("." + c.host)]
    return max(matches, key=lambda c: len(c.host), default=None)


def saved_login(user, url_or_host):
    """C'è un accesso salvato utilizzabile per questo sito (mai rifiutato
    dopo l'ultimo salvataggio)?"""
    if not available():
        return False
    credential = for_host(user, url_or_host)
    return credential is not None and credential.last_result != PortalCredential.Result.REJECTED


def save(user, host, username, password):
    credential = PortalCredential.objects.filter(user=user, host=host).first() or PortalCredential(user=user, host=host)
    credential.username = encrypt(username)
    credential.password = encrypt(password)
    credential.last_result = PortalCredential.Result.NONE
    credential.save()
    return credential


def secrets(user):
    """Utente e password di tutti gli accessi salvati, per mascherarli."""
    values = []
    for credential in PortalCredential.objects.filter(user=user):
        values.extend(value for value in (decrypt(credential.username), decrypt(credential.password)) if len(value) >= 4)
    return sorted(set(values), key=len, reverse=True)


def mask(text, values):
    for value in values:
        text = re.sub(re.escape(value), MASK, text, flags=re.IGNORECASE)
    return text


def mark(credential, result):
    PortalCredential.objects.filter(pk=credential.pk).update(last_result=result, last_used_at=timezone.now())


def in_thread(function, *args):
    """Durante la sessione del browser (ciclo di Playwright) il database si
    usa da un altro thread, come in `tasks._db`."""
    result, error = [], []

    def target():
        try:
            result.append(function(*args))
        except Exception as exc:
            error.append(exc)
        finally:
            close_old_connections()

    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if error:
        raise error[0]
    return result[0]
