import datetime
import ipaddress
import ssl
import tempfile
import threading
import time
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID
from django.test import TestCase, override_settings

from . import link_finder, tls
from .agent import Agent, RunState
from .link_finder import CareerSite, JobInfo, LinkFinder, LinkResult, language_versions
from .models import FormLinkSearch, JobApplication
from .serializers import JobApplicationSerializer
from .tests import _job, _user

# Sprint 93 (SPEC-DELTA A36): correzioni dopo le prime candidature reali. Un
# caso per ogni problema della scheda, solo con siti finti serviti in locale
# (HTTP e HTTPS con certificati generati qui), un Google finto e un modello
# finto: **mai** siti reali, Google, Apify o LinkedIn.

Status = JobApplication.Status
LinkState = JobApplication.LinkState
NOW = datetime.datetime.now(datetime.timezone.utc)


# --- certificati di prova ------------------------------------------------------

def _key():
    return ec.generate_private_key(ec.SECP256R1())


def _name(text):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def _cert(subject, key, issuer, issuer_key, ca=False, san=None, aia=None, days=(-1, 30), self_signed=False):
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(subject))
        .issuer_name(_name(subject) if self_signed else issuer.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(NOW + datetime.timedelta(days=days[0]))
        .not_valid_after(NOW + datetime.timedelta(days=days[1]))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if ca:
        builder = builder.add_extension(
            x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False, key_encipherment=False,
                          data_encipherment=False, key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
    if san:
        builder = builder.add_extension(x509.SubjectAlternativeName(san), critical=False)
    if aia:
        builder = builder.add_extension(x509.AuthorityInformationAccess(
            [x509.AccessDescription(AuthorityInformationAccessOID.CA_ISSUERS, x509.UniformResourceIdentifier(aia))]), critical=False)
    return builder.sign(key if self_signed else issuer_key, hashes.SHA256())


def _pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


class _Pages(BaseHTTPRequestHandler):
    """Sito finto: percorso -> (stato, intestazioni, corpo)."""

    pages = {}

    def log_message(self, *args):
        pass

    def _send(self, body=True):
        entry = self.pages.get(self.path.split("?")[0])
        if callable(entry):
            entry = entry(self)
        status, headers, content = entry or (404, {}, "<html><body>Not found</body></html>")
        data = content if isinstance(content, bytes) else content.encode()
        self.send_response(status)
        headers = {"Content-Type": "text/html; charset=utf-8", **headers}
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if body:
            self.wfile.write(data)

    def do_GET(self):
        self._send()

    def do_HEAD(self):
        self._send(body=False)


def _serve(pages, context=None):
    handler = type("Handler", (_Pages,), {"pages": pages})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    if context is not None:
        server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


POSTING_HTML = """<html lang="de"><head><title>Senior Product Manager (m/w/d) - Beispiel AG</title></head><body>
<h1>Senior Product Manager (m/w/d)</h1><p>Beispiel AG, Zürich. Wir suchen eine erfahrene Person für das Produktmanagement.</p>
<a href="/apply">Jetzt bewerben</a></body></html>"""
APPLY_HTML = """<html><head><title>Bewerbung</title></head><body><form>
<label>Vorname <input name="first" required></label><label>Nachname <input name="last" required></label>
<label>E-Mail <input type="email" name="mail" required></label><label>Lebenslauf <input type="file" name="cv"></label>
<button type="submit">Absenden</button></form></body></html>"""


class FakeModel:
    def __call__(self, prompt, schema, max_tokens, user_id=None):
        if schema is link_finder.VERIFY_SCHEMA:
            page = prompt.split("PAGINA", 1)[1]
            same = "Senior Product Manager" in page and "Stellenangebote" not in page and "Offres" not in page
            return {"same": "si" if same else "no", "confidence": "alta", "is_posting": same}, Decimal("0")
        if schema is link_finder.PICK_SCHEMA:
            return {"index": 0, "confidence": "alta"}, Decimal("0")
        if schema is link_finder.STEP_SCHEMA:
            return {"action": "give_up"}, Decimal("0")
        return {"id": None}, Decimal("0")


JOB = JobInfo(company="Beispiel AG", title="Senior Product Manager (m/w/d)", location="Zürich, Switzerland",
              description="Wir suchen und die der das mit für")


def _find(site=None, google=None, user_url="", job=JOB):
    searches = []

    def fake_google(queries, country=""):
        searches.extend(queries)
        return (google or (lambda q: {}))(queries), Decimal("0.005")

    with patch.object(link_finder, "ask_model", FakeModel()), patch.object(link_finder, "google_search", fake_google):
        finder = LinkFinder(job, site=site or CareerSite(), google=google is not None)
        result = finder.find(user_url=user_url)
    return result, searches, finder


# --- 1. Certificati: catena incompleta ------------------------------------------

@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"}, LINK_PAGE_PAUSE_SECONDS=0)
class CertificateTests(TestCase):
    """Sito con il solo certificato finale (manca l'intermedio): prima l'AIA
    come un browser, poi l'eccezione solo per la catena incompleta; mai per
    certificati scaduti, di altri domini o autofirmati."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root_key, cls.inter_key = _key(), _key()
        root = _cert("Test Root", cls.root_key, None, None, ca=True, self_signed=True, days=(-1, 365))
        cls.root, cls.inter = root, _cert("Test Intermediate", cls.inter_key, root, cls.root_key, ca=True, days=(-1, 365))
        # Server HTTP con l'intermedio (indirizzo AIA).
        cls.aia_server, aia_port = _serve({"/inter.der": (200, {"Content-Type": "application/pkix-cert"},
                                                           cls.inter.public_bytes(serialization.Encoding.DER))})
        cls.aia_url = f"http://127.0.0.1:{aia_port}/inter.der"
        cls.servers = [cls.aia_server]

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()
        cls.tmp.cleanup()
        super().tearDownClass()

    def _https(self, name, aia=True, days=(-1, 30), host="127.0.0.1", self_signed=False, pages=None):
        key = _key()
        san = [x509.IPAddress(ipaddress.ip_address(host))] if host[0].isdigit() else [x509.DNSName(host)]
        leaf = _cert("site", key, self.inter, self.inter_key, san=san, aia=self.aia_url if aia else None, days=days,
                     self_signed=self_signed)
        folder = Path(self.tmp.name)
        (folder / f"{name}.pem").write_bytes(_pem(leaf))
        (folder / f"{name}.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                               serialization.NoEncryption()))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        # Solo il certificato finale: la catena è incompleta.
        context.load_cert_chain(folder / f"{name}.pem", folder / f"{name}.key")
        server, port = _serve(pages or {"/": (200, {}, "<html><body>ok</body></html>")}, context)
        self.servers.append(server)
        return port

    def _trusting_root(self):
        def context():
            ctx = ssl.create_default_context(cadata=_pem(self.root).decode())
            ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
            return ctx
        return patch.object(tls, "base_context", context)

    def test_aia_completes_the_chain_and_the_connection_stays_verified(self):
        port = self._https("aia")
        with self._trusting_root():
            mode, context, note = tls.diagnose("127.0.0.1", port)
            status, _headers, body = tls.fetch(f"https://127.0.0.1:{port}/", "GET", {}, None, context)
        self.assertEqual(mode, tls.MODE_AIA)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertIn("AIA", note)
        self.assertEqual((status, body), (200, b"<html><body>ok</body></html>"))

    def test_without_aia_only_the_incomplete_chain_is_ignored(self):
        port = self._https("noaia", aia=False)
        with self._trusting_root():
            mode, context, note = tls.diagnose("127.0.0.1", port)
        self.assertEqual(mode, tls.MODE_UNVERIFIED)
        self.assertIn("non verificata", note)

    def test_expired_other_domain_and_self_signed_are_refused(self):
        expired = self._https("expired", aia=False, days=(-30, -1))
        other = self._https("other", aia=False, host="10.9.9.9")
        self_signed = self._https("self", aia=False, self_signed=True)
        with self._trusting_root():
            for port in (expired, other, self_signed):
                with self.assertRaises(tls.TlsRefused, msg=port):
                    tls.diagnose("127.0.0.1", port)

    def test_unverified_connection_only_for_reading_never_for_filling(self):
        from .browser import FormBlocked, FormSession

        port = self._https("fill", aia=False, pages={"/job": (200, {}, POSTING_HTML)})
        with self._trusting_root():
            with FormSession(f"https://127.0.0.1:{port}/job") as session, self.assertRaises(FormBlocked):
                session.open()
            events = session.tls_events
            result, _searches, _finder = _find(user_url=f"https://127.0.0.1:{port}/job")
        self.assertEqual(events[0]["mode"], "refused")
        # La ricerca la legge (pagina pubblica) e lo registra.
        self.assertEqual(result.certificate, tls.MODE_UNVERIFIED)

    def test_browser_opens_the_posting_with_the_chain_completed(self):
        port = self._https("site", pages={"/job": (200, {}, POSTING_HTML), "/apply": (200, {}, APPLY_HTML)})
        with self._trusting_root():
            result, _searches, _finder = _find(user_url=f"https://127.0.0.1:{port}/job")
        self.assertEqual(result.outcome, "form", result.note)
        self.assertEqual(result.certificate, tls.MODE_AIA)
        self.assertIn("catena completata", result.note)


# --- 2–7. Ricerca del link con siti finti -------------------------------------

CAREERS_EN = """<html lang="en"><head><title>Jobs</title>
<link rel="alternate" hreflang="de" href="/de/stellen"></head><body><h1>Open positions</h1>
<a href="/en/jobs/1">Head of Sales</a></body></html>"""
CAREERS_DE = """<html lang="de"><head><title>Stellenangebote</title></head><body><h1>Stellenangebote</h1>
<a href="/job">Senior Product Manager (m/w/d)</a></body></html>"""
CHALLENGE = (403, {}, "<html><head><title>Just a moment...</title></head><body><div id='cf-chl-widget'></div>"
                       "Checking your browser before accessing.</body></html>")
CAREERS_LOGIN = """<html lang="fr"><head><title>Carrières</title></head><body>
<a href="https://beispiel.wd3.myworkdayjobs.com/fr-FR/External/login">Connexion candidat</a>
<a href="/offres">Offres d'emploi</a></body></html>"""
OFFRES = "<html lang='fr'><head><title>Offres</title></head><body><h1>Offres</h1><a href='/job'>Chef de produit</a></body></html>"
UNCLEAR = """<html><head><title>Senior Product Manager (m/w/d)</title></head><body><h1>Senior Product Manager (m/w/d)</h1>
<p>Beispiel AG, Zürich. Wir suchen eine erfahrene Person für das Produktmanagement.</p><p>Kontakt: Personalabteilung.</p></body></html>"""


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"}, LINK_PAGE_PAUSE_SECONDS=0, LINK_MAX_GOOGLE_QUERIES=5)
class SearchWithFakeSitesTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calls = {}

        def counted(entry, name):
            def page(handler):
                cls.calls[name] = cls.calls.get(name, 0) + 1
                return entry
            return page

        cls.server, port = _serve({
            "/en/jobs": (200, {}, CAREERS_EN), "/de/stellen": (200, {}, CAREERS_DE),
            "/job": (200, {}, POSTING_HTML), "/apply": (200, {}, APPLY_HTML),
            "/cf/jobs/senior-product-manager-beispiel": counted(CHALLENGE, "challenge"),
            "/empty/jobs/senior-product-manager-beispiel": (200, {}, "<html><body></body></html>"),
            "/karriere": (200, {}, "<html><head><title>Karriere</title></head><body><h1>Karriere</h1></body></html>"),
            "/carrieres": (200, {}, CAREERS_LOGIN), "/offres": (200, {}, OFFRES),
            "/unclear": (200, {}, UNCLEAR),
        })
        cls.base = f"http://127.0.0.1:{port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        super().tearDownClass()

    def test_translated_list_is_read_through_hreflang(self):
        # Sito in inglese che dichiara la versione tedesca: l'annuncio (in
        # tedesco) si trova nella versione nella sua lingua.
        result, _s, _f = _find(site=CareerSite(careers_url=f"{self.base}/en/jobs", ats_url=f"{self.base}/en/jobs", origin="cache"))
        self.assertEqual((result.outcome, result.strategy), ("form", "ats"), result.note)
        self.assertTrue(result.url.endswith("/apply"))
        self.assertEqual(result.link_kind, "form")

    @patch.object(link_finder, "RETRY_MIN_SECONDS", 0.1)
    @patch.object(link_finder, "RETRY_MAX_SECONDS", 0.2)
    def test_found_posting_then_challenge_is_blocked_with_the_posting_link(self):
        # Annuncio trovato con site: ma il sito risponde con una pagina di
        # verifica anche dopo un nuovo tentativo: "Da fare a mano" con il
        # link all'annuncio, mai un invio automatico.
        posting = f"{self.base}/cf/jobs/senior-product-manager-beispiel"

        def google(queries):
            return {q: [{"title": "Senior Product Manager (m/w/d) - Beispiel AG", "url": posting, "description": ""}]
                    for q in queries if q.startswith("site:")}

        self.calls.clear()
        result, searches, _f = _find(site=CareerSite(careers_url=f"{self.base}/karriere", origin="cache"), google=google)
        self.assertEqual((result.outcome, result.url, result.link_kind), ("blocked", posting, "posting"), result.note)
        self.assertEqual(self.calls["challenge"], 2)
        self.assertIn("pagina di verifica", result.note)

    def test_found_posting_with_empty_page_is_unreadable(self):
        posting = f"{self.base}/empty/jobs/senior-product-manager-beispiel"

        def google(queries):
            return {q: [{"title": "Senior Product Manager (m/w/d) - Beispiel AG", "url": posting, "description": ""}]
                    for q in queries if q.startswith("site:")}

        result, _s, _f = _find(site=CareerSite(careers_url=f"{self.base}/karriere", origin="cache"), google=google)
        self.assertEqual((result.outcome, result.url, result.link_kind), ("unreadable", posting, "posting"), result.note)

    def test_unreachable_site_is_not_a_block(self):
        # Porta chiusa: errore di rete, non "Bloccato" -> "Serve il link".
        closed = ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
        port = closed.server_address[1]
        closed.server_close()
        result, _s, _f = _find(site=CareerSite(careers_url=f"http://127.0.0.1:{port}/jobs", origin="cache"))
        self.assertEqual(result.outcome, "not_found")
        self.assertIn("unreachable", result.note)

    def test_login_link_is_never_chosen_as_the_portal(self):
        result, _s, finder = _find(site=CareerSite(careers_url=f"{self.base}/carrieres", origin="cache"),
                                   job=JobInfo(company="Beispiel SA", title="Chef de produit", location="Genève, Switzerland",
                                               description="nous et les des pour une"))
        # Il link "Connexion candidat" porta a un portale noto (Workday) ma è
        # una pagina di accesso: non diventa il portale dell'azienda.
        self.assertNotIn("login", result.site.ats_url)
        self.assertEqual(result.site.ats, "")

    def test_google_login_result_is_skipped_for_the_careers_site(self):
        def google(queries):
            return {q: [{"title": "Login", "url": f"{self.base}/signin/candidate", "description": ""},
                        {"title": "Karriere", "url": f"{self.base}/karriere", "description": ""}] for q in queries}

        result, searches, _f = _find(google=google)
        self.assertEqual(result.site.careers_url, f"{self.base}/karriere")

    def test_unclear_page_is_a_posting_without_the_badge(self):
        result, _s, _f = _find(user_url=f"{self.base}/unclear")
        self.assertEqual((result.outcome, result.url, result.link_kind), ("posting", f"{self.base}/unclear", "posting"))

    def test_entry_button_opens_a_dialog_form(self):
        # "Postuler" apre il modulo in una finestra nella stessa pagina.
        self.server.RequestHandlerClass.pages["/dialog"] = (200, {}, """<html lang="fr"><head><title>Chef de produit</title></head><body>
<h1>Chef de produit</h1><p>Beispiel SA</p><button onclick="document.getElementById('f').style.display='block'">Postuler</button>
<form id="f" style="display:none"><input name="a" required placeholder="Prénom"><input name="b" required placeholder="Nom">
<input type="email" name="c" required placeholder="E-mail"><input type="file" name="cv"><button type="submit">Envoyer</button></form>
</body></html>""")
        result, _s, _f = _find(user_url=f"{self.base}/dialog")
        self.assertEqual((result.outcome, result.link_kind), ("form", "form"), result.note)


# --- 4–5. Lingue, Workday, 429 -------------------------------------------------

class LanguageAndWorkdayTests(TestCase):
    def test_language_versions_put_the_ad_language_first(self):
        snap = {"url": "https://x.example/en/jobs", "alternates": [
            {"lang": "fr", "href": "https://x.example/fr/emplois"}, {"lang": "de-CH", "href": "https://x.example/de/stellen"}]}
        versions = language_versions(snap, "de", "https://x.example/en/jobs")
        self.assertEqual(versions[0], ("de", "https://x.example/de/stellen"))

    def test_switzerland_also_searches_in_the_other_national_languages(self):
        finder = LinkFinder(JobInfo(company="Beispiel SA", title="Business Manager IT", location="Lugano, Switzerland",
                                    description="il la per che di"))
        first, fallback = finder._careers_queries()
        self.assertEqual(len(first), 1)
        self.assertEqual(len(fallback), 3)
        self.assertTrue(fallback[-1].endswith(" jobs"))

    def _response(self, status, data=None, headers=None):
        response = requests.Response()
        response.status_code = status
        response.headers.update(headers or {})
        response._content = b"{}"
        if data is not None:
            response.json = lambda: data
        return response

    @patch.object(link_finder, "RETRY_MIN_SECONDS", 0.05)
    @patch.object(link_finder, "RETRY_MAX_SECONDS", 0.1)
    def test_workday_locale_in_any_form_and_429_with_retry_after(self):
        finder = LinkFinder(JOB)
        finder.deadline = time.monotonic() + 60
        data = {"jobPostings": [{"title": "Senior Product Manager", "locationsText": "Zürich", "externalPath": "/job/Zurich/SPM_R1"}]}
        too_many = requests.HTTPError(response=self._response(429, headers={"Retry-After": "1"}))
        calls = []

        def http(url, body=None):
            calls.append(url)
            if len(calls) == 1:
                raise too_many
            return self._response(200, data)

        with patch.object(link_finder, "http_json", http):
            postings = finder._ats_api("Workday", "https://beispiel.wd3.myworkdayjobs.com/de-DE/Beispiel_Careers")
        self.assertEqual(calls[-1], "https://beispiel.wd3.myworkdayjobs.com/wday/cxs/beispiel/Beispiel_Careers/jobs")
        self.assertEqual(len(calls), 2)
        self.assertEqual(postings[0]["url"], "https://beispiel.wd3.myworkdayjobs.com/Beispiel_Careers/job/Zurich/SPM_R1")

    @patch.object(link_finder, "RETRY_MIN_SECONDS", 0.05)
    @patch.object(link_finder, "RETRY_MAX_SECONDS", 0.1)
    def test_workday_429_at_most_two_retries(self):
        finder = LinkFinder(JOB)
        finder.deadline = time.monotonic() + 60
        calls = []

        def http(url, body=None):
            calls.append(url)
            raise requests.HTTPError(response=self._response(429))

        with patch.object(link_finder, "http_json", http), self.assertRaises(requests.HTTPError):
            finder._ats_api("Workday", "https://beispiel.wd3.myworkdayjobs.com/fr_CH/External")
        self.assertEqual(len(calls), 3)

    @patch.object(link_finder, "APIFY_COST_RECHECK_SECONDS", 0.01)
    def test_apify_cost_is_read_again_after_the_run(self):
        responses = iter([
            {"data": {"id": "r", "status": "SUCCEEDED", "usageTotalUsd": 0.002, "defaultDatasetId": "d"}},
            [{"searchQuery": {"term": "q"}, "organicResults": [{"title": "t", "url": "https://x.example/", "description": ""}]}],
            {"data": {"id": "r", "status": "SUCCEEDED", "usageTotalUsd": 0.0071}},
        ])
        with patch.object(link_finder, "_apify", lambda *args, **kwargs: next(responses)):
            results, cost = link_finder.google_search(["q"])
        self.assertEqual(cost, Decimal("0.0071"))
        self.assertEqual(results["q"][0]["url"], "https://x.example/")


# --- 6. Agente: pulsante d'ingresso e domande -----------------------------------

class _FakeSession:
    def __init__(self, snapshot):
        self._snapshot = snapshot
        self.clicked = []

    def snapshot(self):
        return self._snapshot

    def click(self, element_id):
        self.clicked.append(element_id)


def _snap(fields=(), buttons=()):
    return {"url": "https://x.example/job", "title": "Job", "headings": [], "errors": [], "has_password": False, "captcha": "",
            "fields": list(fields), "buttons": list(buttons), "text": ""}


POSTULER = {"id": "b1", "key": "button:Postuler", "label": "Postuler", "kind": "button", "submit_like": True, "entry_like": True}
ENVOYER = {"id": "b2", "key": "button:Envoyer", "label": "Envoyer", "kind": "button", "submit_like": True, "entry_like": False}


class AgentEntryButtonTests(TestCase):
    def _agent(self, snapshot, plan=()):
        state = RunState(plan=list(plan))
        agent = Agent(_FakeSession(snapshot), SimpleNamespace(language="italiano", cv=None, cover_letter=None), state=state)
        agent.refresh()
        return agent

    def test_entry_button_only_before_we_fill_anything(self):
        agent = self._agent(_snap(buttons=[POSTULER, ENVOYER]))
        _text, _outcome, error = agent._execute("click", {"element_id": "b1"})
        self.assertFalse(error)
        self.assertEqual(agent.session.clicked, ["b1"])
        # Il pulsante d'invio vero resta rifiutato.
        text, _outcome, error = agent._execute("click", {"element_id": "b2"})
        self.assertTrue(error and "INVIO" in text)
        # Dopo un campo compilato da noi nella stessa pagina, anche "Postuler"
        # è rifiutato: il clic d'invio finale è solo del backend.
        agent = self._agent(_snap(buttons=[POSTULER]), plan=[{"page": 1, "op": "fill", "key": "text:a", "value": "x"}])
        text, _outcome, error = agent._execute("click", {"element_id": "b1"})
        self.assertTrue(error and "INVIO" in text)
        # Con il modulo già visibile (campi obbligatori o file) è l'invio.
        field = {"id": "f1", "key": "text:a", "label": "Prénom", "kind": "text", "required": True, "value": ""}
        agent = self._agent(_snap(fields=[field], buttons=[POSTULER]))
        self.assertTrue(agent._execute("click", {"element_id": "b1"})[2])

    def test_unsupported_with_empty_required_fields_becomes_questions(self):
        fields = [
            {"id": "f1", "key": "select:permit", "label": "Permis de travail", "kind": "select", "required": True, "value": "",
             "options": ["Oui", "Non"]},
            {"id": "f2", "key": "checkbox:move", "label": "Disponible pour déménager", "kind": "checkbox", "required": True, "value": ""},
            {"id": "f3", "key": "text:trap", "label": "Site web sans domaine", "kind": "text", "required": True, "value": ""},
        ]
        agent = self._agent(_snap(fields=fields, buttons=[ENVOYER]))
        _text, outcome, _error = agent._execute("handoff", {"reason": "unsupported", "note": "campi senza dato"})
        self.assertEqual(outcome.kind, "needs_input")
        self.assertEqual([(q["kind"], q["label"]) for q in outcome.questions],
                         [("choice", "Permis de travail"), ("yes_no", "Disponible pour déménager")])
        self.assertEqual(outcome.questions[0]["options"], ["Oui", "Non"])
        # Nessun modulo: resta "Modulo non compilabile".
        agent = self._agent(_snap())
        self.assertEqual(agent._execute("handoff", {"reason": "unsupported"})[1].kind, "handoff")


# --- 2. Esiti nella candidatura -----------------------------------------------

class OutcomeTaskTests(TestCase):
    def setUp(self):
        self.user = _user("fix93@example.com", plan="executive")
        self.job = _job(self.user)
        self.job.company, self.job.apply_type = "Beispiel AG", "external"
        self.job.save()
        self.application = JobApplication.objects.create(user=self.user, job=self.job, status=Status.TO_COMPLETE,
                                                          link_state=LinkState.SEARCHING)

    def _run(self, result, careers=""):
        from . import tasks

        class Finder:
            def __init__(self, *args, **kwargs):
                pass

            def find(self, user_url=""):
                return result

            def seconds(self):
                return 3

        site = CareerSite(careers_url=careers)
        with patch.object(link_finder, "LinkFinder", Finder), patch.object(tasks, "_site_for", return_value=(None, site)), \
                patch("apps.applications.services.maybe_start") as start, patch.object(tasks, "notify"):
            tasks._search_link(self.application)
        self.application.refresh_from_db()
        return start

    def test_blocked_after_the_posting_is_manual_with_the_posting_link(self):
        posting = "https://careers.beispiel.example/jobs/1"
        self._run(LinkResult(outcome="blocked", url=posting, link_kind="posting", note="annuncio non verificato: blocked",
                             certificate="unverified"))
        self.assertEqual((self.application.status, self.application.reason), (Status.MANUAL_REQUIRED, "site_blocked"))
        self.assertEqual((self.application.form_url, self.application.link_kind), (posting, "posting"))
        search = FormLinkSearch.objects.get()
        self.assertEqual(search.certificate, "unverified")
        self.assertIn("annuncio non verificato", search.note)
        self.assertFalse(JobApplicationSerializer(self.application, context={}).data["automatic"])

    def test_not_reached_needs_the_link_with_the_careers_site(self):
        self._run(LinkResult(outcome="not_found", note="blocked: x: HTTP 403"), careers="https://careers.beispiel.example/")
        self.assertEqual((self.application.status, self.application.careers_url), (Status.NEEDS_LINK, "https://careers.beispiel.example/"))
        data = JobApplicationSerializer(self.application, context={}).data
        self.assertEqual(data["careers_url"], "https://careers.beispiel.example/")

    def test_login_page_is_never_shown_as_the_careers_site(self):
        self._run(LinkResult(outcome="not_found"), careers="https://beispiel.example/login")
        self.assertEqual(self.application.careers_url, "")

    def test_unclear_page_goes_to_the_agent_without_the_badge(self):
        start = self._run(LinkResult(outcome="posting", url="https://careers.beispiel.example/jobs/1", link_kind="posting"))
        self.assertEqual((self.application.status, self.application.link_kind), (Status.TO_COMPLETE, "posting"))
        start.assert_called_once()
        self.assertFalse(JobApplicationSerializer(self.application, context={}).data["automatic"])

    def test_unverified_certificate_is_manual_without_sending_data(self):
        self._run(LinkResult(outcome="form", url="https://careers.beispiel.example/apply", link_kind="form", certificate="unverified"))
        self.assertEqual((self.application.status, self.application.reason), (Status.MANUAL_REQUIRED, "certificate"))

    def test_form_has_the_badge(self):
        self._run(LinkResult(outcome="form", url="https://careers.beispiel.example/apply", link_kind="form"))
        self.assertTrue(JobApplicationSerializer(self.application, context={}).data["automatic"])
