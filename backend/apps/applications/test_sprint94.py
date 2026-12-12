import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.jobs.models import Job

from . import services
from .agent import Agent, RunState, submit
from . import browser
from .browser import FormBlocked, FormSession, iso_date
from .link_finder import LinkFinder
from .models import JobApplication
from .package import Document, build_package
from .test_sprint91 import _ready_application
from .test_sprint93 import APPLY_HTML, ENVOYER, POSTING_HTML, _FakeSession, _find, _serve, _snap
from .tests import _job, _user

# Sprint 94: correzioni piccole emerse dalla prova delle candidature reali.
# Solo i moduli finti `test_forms/sprint94*.html` serviti in locale e
# sessioni finte: **mai** siti reali.

Status = JobApplication.Status


class _QuietHandler(SimpleHTTPRequestHandler):
    requested = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        _QuietHandler.requested.append(self.path)
        if self.path.startswith("/parse"):
            # "Analisi del CV" lenta del modulo finto sprint94_parse.html.
            time.sleep(1.5)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b"{}")
            except (BrokenPipeError, ConnectionResetError):
                pass  # sessione del browser già chiusa
            return
        super().do_GET()


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"})
class FakeFormFieldsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        handler = partial(_QuietHandler, directory=str(Path(__file__).with_name("test_forms")))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        super().tearDownClass()

    def test_date_long_list_covered_checkbox_and_upload_that_clears_the_field(self):
        package = SimpleNamespace(language="français", cv=Document("CV Maria Rossi.pdf", b"%PDF-1.4 test"), cover_letter=None,
                                  answered=frozenset())
        with FormSession(f"{self.base}/sprint94.html") as session:
            session.open()
            agent = Agent(session, package)
            snapshot = agent.refresh()
            by_label = {f["label"].split(" *")[0]: f for f in snapshot["fields"]}

            # Data: GG-MM-AAAA diventa AAAA-MM-GG; un valore rifiutato è un errore, non "ok".
            dob = by_label["Date de naissance"]
            self.assertEqual(dob["type"], "date")
            self.assertEqual(agent._execute("fill_field", {"field_id": dob["id"], "value": "22-09-1998", "source": "answers"})[0], "ok")
            self.assertEqual(session.page.input_value("#dob"), "1998-09-22")
            text, _outcome, error = agent._execute("fill_field", {"field_id": dob["id"], "value": "settembre 1998", "source": "answers"})
            self.assertTrue(error and "AAAA-MM-GG" in text)
            agent._execute("fill_field", {"field_id": dob["id"], "value": "22/09/1998", "source": "answers"})

            # Elenco oltre le 80 opzioni: si può scegliere anche un'opzione non elencata.
            country = by_label["Country"]
            self.assertTrue(country["truncated"])
            self.assertNotIn("Switzerland", country["options"])
            self.assertEqual(agent._execute("select_option", {"field_id": country["id"], "option": "Switzerland", "source": "answers"})[0], "ok")
            self.assertEqual(session.page.input_value("#country"), "ch")

            # Casella coperta da un elemento grafico: clic dal DOM.
            privacy = next(f for f in snapshot["fields"] if f["kind"] == "checkbox")
            self.assertEqual(agent._execute("set_checkbox", {"field_id": privacy["id"], "checked": True, "source": "chosen"})[0], "ok")
            self.assertTrue(session.page.is_checked("#privacy"))

            # Domanda personalizzata: l'etichetta è la domanda, non il nome tecnico.
            question = next(f for f in snapshot["fields"] if f["kind"] == "textarea")
            self.assertEqual(question["label"], "Are you available to work on a hybrid basis? ✱")
            agent._execute("fill_field", {"field_id": question["id"], "value": "Yes", "source": "answers"})

            # Il sito svuota il campo file dopo il caricamento e mostra il nome:
            # il CV conta come caricato.
            cv = by_label["Importer un CV"]
            self.assertEqual(agent._execute("upload_file", {"field_id": cv["id"], "document": "cv"})[0], "ok")
            snapshot = agent.refresh()
            self.assertEqual(next(f for f in snapshot["fields"] if f["kind"] == "file")["value"], "")
            submit = next(b for b in snapshot["buttons"] if b["label"] == "Envoyer ma candidature")
            text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": submit["id"]})
            submitted = session.page.evaluate("window.__submitted || 0")
        self.assertFalse(error, text)
        self.assertEqual(outcome.kind, "ready")
        self.assertEqual(submitted, 0)

    def test_required_file_never_uploaded_still_blocks(self):
        package = SimpleNamespace(language="français", cv=None, cover_letter=None, answered=frozenset())
        with FormSession(f"{self.base}/sprint94.html") as session:
            session.open()
            agent = Agent(session, package)
            snapshot = agent.refresh()
            for f in snapshot["fields"]:
                if f.get("type") == "date":
                    agent._execute("fill_field", {"field_id": f["id"], "value": "1998-09-22", "source": "answers"})
                elif f["kind"] == "select":
                    agent._execute("select_option", {"field_id": f["id"], "option": "Country 002", "source": "answers"})
                elif f["kind"] == "checkbox":
                    agent._execute("set_checkbox", {"field_id": f["id"], "checked": True, "source": "chosen"})
            submit = next(b for b in snapshot["buttons"] if b["label"] == "Envoyer ma candidature")
            text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": submit["id"]})
        self.assertTrue(error and "Importer un CV" in text)
        self.assertIsNone(outcome)

    def _send(self, name):
        with FormSession(f"{self.base}/sprint94_ajax.html") as session:
            session.open()
            agent = Agent(session, SimpleNamespace(language="français", cv=None, cover_letter=None, answered=frozenset()))
            snapshot = agent.refresh()
            session.page.fill("#name", name)
            url_before, text_before = snapshot["url"], session.page_text()
            session.click(next(b for b in snapshot["buttons"] if b["submit_like"])["id"])
            after = agent.refresh()
            return session.looks_confirmed(after, url_before, text_before), after

    def test_final_click_waits_for_the_resume_analysis_and_refills_cleared_fields(self):
        package = SimpleNamespace(language="english", cv=Document("CV Maria Rossi.pdf", b"%PDF-1.4 test"), cover_letter=None,
                                  answered=frozenset())
        with FormSession(f"{self.base}/sprint94_parse.html") as session:
            session.open()
            agent = Agent(session, package)
            snapshot = agent.refresh()
            ids = {f["label"].split(" *")[0]: f["id"] for f in snapshot["fields"]}
            agent._execute("upload_file", {"field_id": ids["Resume/CV"], "document": "cv"})
            agent._execute("fill_field", {"field_id": ids["Full name"], "value": "Maria Rossi", "source": "profile"})
            agent._execute("fill_field", {"field_id": ids["Current location"], "value": "Rome", "source": "profile"})
            plan = list(agent.state.plan)
        button = next(b for b in snapshot["buttons"] if b["submit_like"])
        # Nuova sessione, come nell'invio dopo la conferma dell'utente.
        with FormSession(f"{self.base}/sprint94_parse.html") as session:
            session.open()
            result, _errors, _screenshot = submit(session, package, plan, {"key": button["key"], "label": button["label"]})
            sent = session.page.evaluate("window.__sent || null")
        self.assertEqual(result, "submitted")
        self.assertEqual(sent, {"name": "Maria Rossi", "location": "Rome"})

    def test_ajax_confirmation_at_the_bottom_of_a_long_page(self):
        confirmed, after = self._send("Rossi")
        self.assertNotIn("Merci pour votre message", after["text"])  # oltre l'estratto
        self.assertTrue(confirmed)
        # Errore di validazione nello stesso riquadro: non è una conferma.
        confirmed, _after = self._send("")
        self.assertFalse(confirmed)

    def test_link_to_a_new_tab_opens_in_the_same_page(self):
        with FormSession(f"{self.base}/sprint94_blank.html") as session:
            session.open()
            agent = Agent(session, SimpleNamespace(language="deutsch", cv=None, cover_letter=None, answered=frozenset()))
            link = next(b for b in agent.refresh()["buttons"] if b["label"] == "Jetzt bewerben")
            self.assertFalse(agent._execute("click", {"element_id": link["id"]})[2])
            self.assertTrue(session.page.url.endswith("/sprint94_parse.html"))
            self.assertTrue(any(f["label"].startswith("Full name") for f in agent.snapshot["fields"]))

    def test_form_in_an_iframe_of_any_ats_without_images_and_fonts(self):
        # L'ATS non in elenco è un secondo server locale (127.0.0.2, un altro
        # host); il video incorporato ha un host finto, mai contattato. Per la
        # rete del test sono "pubblici".
        handler = partial(_QuietHandler, directory=str(Path(__file__).with_name("test_forms")))
        ats_server = ThreadingHTTPServer(("127.0.0.2", 0), handler)
        threading.Thread(target=ats_server.serve_forever, daemon=True).start()
        self.addCleanup(ats_server.shutdown)
        ats = f"127.0.0.2:{ats_server.server_address[1]}"
        foreign = {"127.0.0.2", "player.vimeo.com"}
        public = browser.is_public_url
        package = SimpleNamespace(language="english", cv=Document("CV Maria Rossi.pdf", b"%PDF-1.4 test"), cover_letter=None,
                                  answered=frozenset())
        _QuietHandler.requested.clear()
        with patch.object(browser, "is_public_url", lambda url: (urlsplit(url).hostname in foreign) or public(url)):
            with FormSession(f"{self.base}/sprint94_embed.html?ats={ats}") as session:
                session.open()
                agent = Agent(session, package)
                snapshot = agent.refresh()
                # Solo il modulo dell'ATS, non il video (stesso contenuto, host bloccato).
                names = [f for f in snapshot["fields"] if f["label"].startswith("Full name")]
                self.assertEqual(len(names), 1, session.blocked)
                self.assertEqual(session.embedded_hosts, {"127.0.0.2"})
                self.assertIn("player.vimeo.com", session.blocked)
                ids = {f["label"].split(" *")[0]: f["id"] for f in snapshot["fields"]}
                self.assertEqual(agent._execute("fill_field", {"field_id": ids["Full name"], "value": "Maria Rossi", "source": "profile"})[0], "ok")
                agent._execute("fill_field", {"field_id": ids["Email"], "value": "maria@example.com", "source": "profile"})
                self.assertEqual(agent._execute("upload_file", {"field_id": ids["Resume/CV"], "document": "cv"})[0], "ok")
                url_before, text_before = snapshot["url"], session.page_text()
                session.click(next(b for b in snapshot["buttons"] if b["submit_like"])["id"])
                after = agent.refresh()
                self.assertTrue(session.looks_confirmed(after, url_before, text_before))
                frame = next(f for f in session.page.frames if f.url.startswith(f"http://{ats}/"))
                self.assertEqual(frame.evaluate("window.__sent"), {"name": "Maria Rossi", "cv": "CV Maria Rossi.pdf"})
                self.assertTrue(session.page.evaluate("window.__scriptRan === true"))
                # La pagina principale resta sui domini del modulo.
                with self.assertRaises(FormBlocked):
                    session.goto(f"http://{ats}/sprint94_embed_form.html")
        # Immagini e font mai scaricati; script e pagine sì.
        self.assertIn("/sprint94_embed.js", _QuietHandler.requested)
        self.assertIn("/sprint94_embed_form.html", _QuietHandler.requested)
        self.assertNotIn("/sprint94_big.png", _QuietHandler.requested)
        self.assertNotIn("/sprint94_font.woff2", _QuietHandler.requested)

    def test_turnstile_widget_inside_a_form_is_not_a_verification_page(self):
        def reason(page):
            with FormSession(f"{self.base}/{page}", any_public_host=True) as session:
                session.open()
                return LinkFinder._block_reason(SimpleNamespace(session=session))

        self.assertEqual(reason("sprint94_turnstile.html"), "")
        self.assertIn("pagina di verifica", reason("sprint94_turnstile_only.html"))


class IsoDateTests(TestCase):
    def test_day_first_dates_become_iso(self):
        self.assertEqual(iso_date("22-09-1998"), "1998-09-22")
        self.assertEqual(iso_date("2/9/1998"), "1998-09-02")
        self.assertEqual(iso_date("22.09.1998"), "1998-09-22")
        self.assertEqual(iso_date("1998-09-22"), "1998-09-22")
        self.assertEqual(iso_date("09-31-1998"), "09-31-1998")  # mese impossibile: lasciato com'è


class QuestionsLoopTests(TestCase):
    def _agent(self, fields, answered=()):
        agent = Agent(_FakeSession(_snap(fields=fields, buttons=[ENVOYER])),
                      SimpleNamespace(language="italiano", cv=None, cover_letter=None, answered=frozenset(answered)), state=RunState())
        agent.refresh()
        return agent

    def test_already_answered_field_keeps_the_handoff(self):
        field = {"id": "f1", "key": "text:dob", "label": "Date de naissance *", "kind": "text", "required": True, "value": ""}
        outcome = self._agent([field])._execute("handoff", {"reason": "unsupported", "note": "il campo non tiene il valore"})[1]
        self.assertEqual(outcome.kind, "needs_input")
        # Seconda volta, dopo la risposta dell'utente: niente giro senza fine.
        outcome = self._agent([field], answered={"date de naissance *"})._execute("handoff", {"reason": "unsupported", "note": "x"})[1]
        self.assertEqual((outcome.kind, outcome.reason), ("handoff", "unsupported"))

    def test_long_or_truncated_lists_become_a_text_question(self):
        countries = [f"Country {i}" for i in range(80)]
        fields = [{"id": "f1", "key": "select:country", "label": "Country *", "kind": "select", "required": True, "value": "",
                   "options": countries, "truncated": True}]
        outcome = self._agent(fields)._execute("handoff", {"reason": "unsupported"})[1]
        self.assertEqual((outcome.questions[0]["kind"], outcome.questions[0]["options"]), ("text", []))


class AnsweredInThePackageTests(TestCase):
    def test_answers_keep_the_field_label_and_reach_the_package(self):
        user = _user("answers94@example.com")
        application = _ready_application(user)
        JobApplication.objects.filter(pk=application.pk).update(
            status=Status.NEEDS_INPUT,
            pending_questions=[{"id": "q1", "label": "Qual è la tua data di nascita?", "kind": "text", "options": [],
                                "field_label": "Date de naissance *"}],
        )
        application.refresh_from_db()
        with patch("apps.applications.tasks.run_application.delay"):
            services.answer_questions(application, [{"id": "q1", "answer": "1998-09-22"}])
        application.refresh_from_db()
        self.assertEqual(application.user_answers[-1]["field"], "Date de naissance *")
        package = build_package(application)
        self.assertIn("qual è la tua data di nascita?", package.answered)
        self.assertIn("date de naissance *", package.answered)
        self.assertIn("(campo: Date de naissance *)", package.text)


# --- Blocco del doppio invio --------------------------------------------------


class DoubleSendLockTests(APITestCase):
    """Dopo un invio non confermato (o con il job già inviato) nessuna nuova
    compilazione né invio finché l'utente non risponde."""

    def setUp(self):
        self.user = _user("lock94@example.com")
        self.client.force_authenticate(self.user)
        self.application = _ready_application(self.user)
        JobApplication.objects.filter(pk=self.application.pk).update(status=Status.MANUAL_REQUIRED, reason="submit_unverified")
        self.url = f"/api/jobs/{self.application.job_id}/application/"

    def test_nothing_starts_again_until_the_user_answers(self):
        with patch("apps.applications.tasks.run_application.delay") as delay, \
                patch("apps.applications.tasks.find_form_link.delay") as search, self.captureOnCommitCallbacks(execute=True):
            # Link incollato di nuovo, riprova, invio, rimozione: tutto 409.
            response = self.client.post(self.url + "form-link/", {"url": "https://93.184.216.34/jobs/2"}, format="json")
            self.assertEqual(response.status_code, 409)
            self.assertIn("email di conferma", response.data["detail"])
            self.assertEqual(self.client.post(self.url + "retry/").status_code, 409)
            self.assertEqual(self.client.post(self.url + "send/").status_code, 409)
            self.assertEqual(self.client.delete(self.url).status_code, 409)
            with self.assertRaises(services.SendLocked):
                services.enqueue(self.application)
        delay.assert_not_called()
        search.assert_not_called()
        self.application.refresh_from_db()
        self.assertEqual((self.application.status, self.application.reason), (Status.MANUAL_REQUIRED, "submit_unverified"))

    def test_yes_means_sent(self):
        data = self.client.post(self.url + "submitted/").data
        self.assertEqual(data["status"], "submitted")
        self.assertEqual(Job.objects.get(pk=self.application.job_id).status, Job.Status.APPLICATION_DONE)
        self.assertEqual(self.client.post(self.url + "not-received/").status_code, 409)

    def test_no_allows_a_retry(self):
        data = self.client.post(self.url + "not-received/").data
        self.assertEqual((data["status"], data["manual_reason"]), ("failed", "not_received"))
        self.assertEqual(self.client.post(self.url + "not-received/").status_code, 409)
        with patch("apps.applications.tasks.run_application.delay") as delay, self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(self.url + "retry/").data["status"], "queued")
        delay.assert_called_once_with(self.application.pk)

    def test_job_already_sent_blocks_filling_and_sending(self):
        from . import tasks

        JobApplication.objects.filter(pk=self.application.pk).update(status=Status.TO_COMPLETE, reason="")
        Job.objects.filter(pk=self.application.job_id).update(status=Job.Status.APPLICATION_DONE, date_application_done=timezone.now())
        application = JobApplication.objects.select_related("job").get(pk=self.application.pk)
        self.assertFalse(services.agent_prerequisites_met(application))
        for status in (Status.TO_COMPLETE, Status.READY):
            JobApplication.objects.filter(pk=application.pk).update(status=status)
            with self.assertRaises(services.SendLocked):
                (services.confirm_send if status == Status.READY else services.enqueue)(JobApplication.objects.get(pk=application.pk))
        response = self.client.post(self.url + "form-link/", {"url": "https://93.184.216.34/jobs/2"}, format="json")
        self.assertEqual(response.status_code, 409)
        # Un task già in coda non compila né invia: la candidatura risulta inviata.
        JobApplication.objects.filter(pk=application.pk).update(status=Status.SUBMITTING, queued_at=timezone.now())
        with patch("apps.applications.browser.FormSession", side_effect=AssertionError("nessuna sessione")):
            self.assertEqual(tasks.run_application.run(application.pk), "already_sent")
        application.refresh_from_db()
        self.assertEqual(application.status, Status.SUBMITTED)
        self.assertIsNotNone(application.submitted_at)


# --- Pagine di errore o di manutenzione ----------------------------------------

MAINTENANCE_HTML = """<html><head><title>Workday</title></head><body><h1>Workday is currently unavailable</h1>
<p>We are performing scheduled maintenance. Please try again later.</p></body></html>"""


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"}, LINK_PAGE_PAUSE_SECONDS=0)
class ErrorPagesTests(TestCase):
    """Mai una pagina di errore o di manutenzione come link del modulo (sito
    finto in locale)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server, port = _serve({
            "/apply-redirect": (302, {"Location": "/maintenance-page.html"}, ""),
            "/maintenance-page.html": (200, {}, MAINTENANCE_HTML),
            "/down": (503, {}, "<html><body>Please come back later.</body></html>"),
            "/text-only": (200, {}, "<html><head><title>Karriere</title></head><body><h1>Seite nicht gefunden</h1></body></html>"),
            "/job": (200, {}, POSTING_HTML), "/apply": (200, {}, MAINTENANCE_HTML.replace("Workday", "Bewerbung")),
            "/job-ok": (200, {}, POSTING_HTML.replace('href="/apply"', 'href="/form"')), "/form": (200, {}, APPLY_HTML),
            # Annuncio vero di un "Maintenance Manager": non è una pagina di manutenzione.
            "/maintenance-manager": (200, {}, APPLY_HTML.replace("<title>Bewerbung", "<title>Maintenance Manager - Beispiel AG")),
        })
        cls.base = f"http://127.0.0.1:{port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        super().tearDownClass()

    def test_error_and_maintenance_pages_are_never_the_form_link(self):
        for path in ("/apply-redirect", "/down", "/text-only", "/missing"):
            result, _s, _f = _find(user_url=f"{self.base}{path}")
            self.assertEqual((result.outcome, result.url, result.link_kind), ("unreadable", f"{self.base}{path}", "posting"), path)
            self.assertIn("pagina di errore o manutenzione", result.note)
        # "Candidati" porta a una pagina di manutenzione: resta l'annuncio.
        result, _s, _f = _find(user_url=f"{self.base}/job")
        self.assertEqual((result.outcome, result.url, result.link_kind), ("unreadable", f"{self.base}/job", "posting"))
        self.assertIn("dopo 'Candidati'", result.note)

    def test_normal_pages_still_work(self):
        result, _s, _f = _find(user_url=f"{self.base}/job-ok")
        self.assertEqual((result.outcome, result.url, result.link_kind), ("form", f"{self.base}/form", "form"), result.note)
        result, _s, _f = _find(user_url=f"{self.base}/maintenance-manager")
        self.assertEqual((result.outcome, result.link_kind), ("form", "form"), result.note)
