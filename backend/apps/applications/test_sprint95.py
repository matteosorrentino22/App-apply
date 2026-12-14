import socket
import threading
import time
from datetime import timedelta
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.cache import cache
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import browser, tasks
from .agent import Agent, RunState, fresh_plan, submit
from .browser import FormBlocked, FormSession
from .link_finder import LinkFinder
from .models import JobApplication
from .package import Document
from .test_sprint91 import _ready_application
from .test_sprint93 import _FakeSession, _snap
from .test_sprint94 import _QuietHandler
from .tests import _user

# Sprint 95: candidature automatiche che partono davvero. Solo i moduli finti
# `test_forms/sprint95*.html` serviti in locale (il widget anti-robot e gli
# host "esterni" sono un secondo server locale) e sessioni finte: **mai**
# siti reali.

Status = JobApplication.Status
Reason = JobApplication.Reason
FORMS = str(Path(__file__).with_name("test_forms"))


class _CdnHandler(_QuietHandler):
    def do_GET(self):
        if self.path.startswith("/cdn-challenged"):
            # Come un CDN che risponde con la verifica anti-robot alle
            # richieste di dati della pagina (R11).
            try:
                self.send_response(429)
                self.send_header("cf-mitigated", "challenge")
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<title>Just a moment...</title>")
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        super().do_GET()


def _package(cv=None):
    return SimpleNamespace(language="english", cv=cv, cover_letter=None, answered=frozenset(), text="")


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"})
class FakeFormsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_CdnHandler, directory=FORMS))
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        super().tearDownClass()

    def _fill_and_plan(self, url, value="Maria Rossi"):
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package())
            snapshot = agent.refresh()
            name = next(f for f in snapshot["fields"] if f["label"].startswith("Full name"))
            self.assertEqual(agent._execute("fill_field", {"field_id": name["id"], "value": value, "source": "profile"})[0], "ok")
            button = next(b for b in agent.refresh()["buttons"] if b["submit_like"])
            return list(agent.state.plan), {"key": button["key"], "label": button["label"]}

    def _submit(self, url, plan, button):
        with FormSession(url) as session:
            session.open()
            result = submit(session, _package(), plan, button)
            return result, session.page.evaluate("window.__sent || 0"), session.consent_closed

    # -- banner dei cookie ------------------------------------------------
    def test_cookie_banner_is_closed_on_open_with_reject(self):
        url = f"{self.base}/sprint95_consent.html"
        plan, button = self._fill_and_plan(url)
        (result, _errors, _shot), sent, closed = self._submit(url, plan, button)
        self.assertEqual(result, "submitted")
        self.assertEqual(sent, 1)
        self.assertEqual(closed, ["Reject All"])

    def test_banner_over_the_submit_button_is_closed_and_the_click_retried(self):
        # Il banner compare dopo la compilazione e copre il clic d'invio
        # (caso reale: il velo scuro del banner intercettava il clic).
        url = f"{self.base}/sprint95_consent.html?late=1"
        plan, button = self._fill_and_plan(url)
        (result, _errors, _shot), sent, closed = self._submit(url, plan, button)
        self.assertEqual(result, "submitted")
        self.assertEqual(sent, 1)
        self.assertEqual(closed, ["Reject All"])

    def test_banner_that_appears_over_a_choice_is_closed_and_the_choice_retried(self):
        # Caso reale (R4): il banner compare dopo l'apertura; i campi di testo
        # si compilano, ma il clic sulla scelta colpisce il velo del banner.
        with FormSession(f"{self.base}/sprint95_consent.html?late=radio") as session:
            session.open()
            self.assertEqual(session.consent_closed, [])
            agent = Agent(session, _package())
            radio = next(f for f in agent.refresh()["fields"] if f["kind"] == "radio")
            self.assertFalse(agent._execute("select_option", {"field_id": radio["id"], "option": "No", "source": "answers"})[2])
            self.assertEqual(session.page.evaluate("document.querySelector('input[name=rtw]:checked').value"), "No")
            self.assertEqual(session.consent_closed, ["Reject All"])

    def test_covered_button_that_is_not_a_banner_is_never_clicked(self):
        url = f"{self.base}/sprint95_consent.html?other=1"
        plan, button = self._fill_and_plan(url)
        (result, _errors, _shot), sent, closed = self._submit(url, plan, button)
        # Il clic non è mai partito: "non riuscita" con Riprova, non "inviata?".
        self.assertEqual(result, "not_clicked")
        self.assertEqual(sent, 0)
        self.assertEqual(closed, [])

    # -- widget anti-robot dell'invio ---------------------------------------
    def _with_widget_host(self):
        widget_server = ThreadingHTTPServer(("127.0.0.2", 0), partial(_QuietHandler, directory=FORMS))
        threading.Thread(target=widget_server.serve_forever, daemon=True).start()
        self.addCleanup(widget_server.shutdown)
        host = f"127.0.0.2:{widget_server.server_address[1]}"
        public = browser.is_public_url
        # Il secondo server fa la parte del widget (dominio di un captcha, già
        # escluso dagli iframe del modulo); per la rete del test è pubblico.
        patches = [
            patch.object(browser, "is_public_url", lambda url: urlsplit(url).hostname == "127.0.0.2" or public(url)),
            patch.object(browser, "CAPTCHA_WIDGET_DOMAINS", ("127.0.0.2",)),
            patch.object(browser, "EMBED_BLOCKLIST", (*browser.EMBED_BLOCKLIST, "127.0.0.2")),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        return host

    def test_invisible_captcha_of_the_form_can_answer_and_the_form_is_sent(self):
        host = self._with_widget_host()
        url = f"{self.base}/sprint95_captcha.html?captcha={host}"
        plan, button = self._fill_and_plan(url)
        self.assertEqual(button["label"], "Submit application")
        (result, _errors, _shot), sent, _closed = self._submit(url, plan, button)
        self.assertEqual(result, "submitted")
        self.assertEqual(sent, 1)

    def test_visible_challenge_after_the_click_goes_to_the_user(self):
        host = self._with_widget_host()
        url = f"{self.base}/sprint95_captcha.html?captcha={host}&challenge=1"
        plan, button = self._fill_and_plan(url)
        with FormSession(url) as session:
            session.open()
            result, _errors, screenshot = submit(session, _package(), plan, button)
            sent = session.page.evaluate("window.__sent || 0")
            # Il widget non si legge mai come parte del modulo.
            fields = session.snapshot()["fields"]
        self.assertEqual(result, "captcha")
        self.assertEqual(sent, 0)
        self.assertTrue(screenshot)
        self.assertEqual([f["label"] for f in fields if not f["label"].startswith("Full name")], [])

    def test_captcha_widget_never_becomes_the_main_page(self):
        host = self._with_widget_host()
        with FormSession(f"{self.base}/sprint95_consent.html") as session:
            session.open()
            with self.assertRaises(FormBlocked):
                session.goto(f"http://{host}/sprint95_hcaptcha_widget.html")

    # -- domande a scelta come in Phenom, convalida all'uscita dal campo ----
    def test_radio_questions_get_their_text_and_email_is_validated_on_leave(self):
        with FormSession(f"{self.base}/sprint95_phenom.html") as session:
            session.open()
            agent = Agent(session, _package())
            snapshot = agent.refresh()
            radios = [f for f in snapshot["fields"] if f["kind"] == "radio"]
            self.assertEqual(
                [(f["label"], f["options"], f["required"]) for f in radios],
                [
                    ("Do you currently hold the right to work in Switzerland?*", ["Yes", "No"], True),
                    ("How many years of professional experience do you have in freight forwarding?",
                     ["0-2 years", "3-5 years", "More than 5 years"], True),
                ],
            )
            email = next(f for f in snapshot["fields"] if f["kind"] == "text")
            self.assertEqual(agent._execute("fill_field", {"field_id": email["id"], "value": "maria@example.com", "source": "profile"})[0], "ok")
            self.assertEqual(agent._execute("select_option", {"field_id": radios[0]["id"], "option": "Yes", "source": "answers"})[0], "ok")
            self.assertEqual(agent._execute("select_option", {"field_id": radios[1]["id"], "option": "3-5 years", "source": "profile"})[0], "ok")
            button = next(b for b in agent.refresh()["buttons"] if b["submit_like"])
            text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": button["id"]})
            self.assertFalse(error, text)
            plan = list(agent.state.plan)
        with FormSession(f"{self.base}/sprint95_phenom.html") as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button)
            sent = session.page.evaluate("window.__sent || null")
        self.assertEqual(result, "submitted")
        self.assertEqual(sent, {"email": "maria@example.com", "right": "Yes", "years": "opt_2"})

    # -- pulsante che apre il modulo ------------------------------------------
    def test_replay_waits_for_the_resume_analysis_before_the_choices(self):
        # Caso reale (R3): nella ricompilazione dell'invio la scelta subito dopo
        # il caricamento del CV non cambiava stato (il sito analizzava il CV).
        cv = Document("CV Maria Rossi.pdf", b"%PDF-1.4 test")
        url = f"{self.base}/sprint95_parse_radio.html"
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package(cv=cv))
            snapshot = agent.refresh()
            upload = next(f for f in snapshot["fields"] if f["kind"] == "file")
            self.assertFalse(agent._execute("upload_file", {"field_id": upload["id"], "document": "cv"})[2])
            session.wait_quiet()
            radio = next(f for f in agent.refresh()["fields"] if f["kind"] == "radio")
            self.assertFalse(agent._execute("select_option", {"field_id": radio["id"], "option": "No", "source": "answers"})[2])
            plan = list(agent.state.plan)
            button = next(b for b in agent.refresh()["buttons"] if b["submit_like"])
        with FormSession(url) as session:
            session.open()
            result, _errors, _shot = submit(session, _package(cv=cv), plan, {"key": button["key"], "label": button["label"]})
            sent = session.page.evaluate("window.__sent || null")
        self.assertEqual(result, "submitted")
        self.assertEqual(sent, {"rtw": "No"})

    def test_a_choice_the_page_refuses_stops_the_replay_without_an_error(self):
        url = f"{self.base}/sprint95_parse_radio.html"
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package())
            agent.refresh()
            session.page.evaluate("document.querySelectorAll('input[name=rtw]').forEach(r => r.addEventListener('click', e => e.preventDefault()))")
            radio = next(f for f in agent.snapshot["fields"] if f["kind"] == "radio")
            plan = [{"page": 1, "op": "select", "key": radio["key"], "value": "No", "source": "answers"}]
            self.assertEqual(agent.replay(plan), 0)

    def test_the_uploaded_cv_has_a_short_name_the_portal_accepts(self):
        # Caso reale (R5): un portale scartava in silenzio il CV con il nome
        # "CV <nome> - <titolo dell'annuncio>.pdf" (62 caratteri).
        from apps.jobs.serializers import cv_download_filename

        from .package import build_package

        user = _user("upload95@example.com")
        user.first_name, user.last_name = "Maria Antonietta", "Rossi Bianchi"
        user.save()
        application = _ready_application(user)
        application.job.title = "Global Senior Product Lead Logistics Solutions (m/f/d)"
        application.job.save()
        self.assertGreater(len(cv_download_filename(application.job)), 58)
        package = build_package(application)
        self.assertEqual(package.cv.name, "CV Maria Antonietta Rossi Bianchi.pdf")
        with FormSession(f"{self.base}/sprint95_upload_name.html") as session:
            session.open()
            agent = Agent(session, package)
            upload = next(f for f in agent.refresh()["fields"] if f["kind"] == "file")
            self.assertFalse(agent._execute("upload_file", {"field_id": upload["id"], "document": "cv"})[2])
            self.assertEqual(session.page.evaluate("window.__uploaded || null"), package.cv.name)

    def test_replay_shows_the_name_of_the_file_uploaded_now(self):
        # Caso reale (R10): dopo R5 la ricompilazione caricava il nome breve,
        # ma il riepilogo mostrava ancora il nome lungo del piano vecchio.
        cv = Document("CV Maria Rossi.pdf", b"%PDF-1.4 test")
        with FormSession(f"{self.base}/sprint95_upload_name.html") as session:
            session.open()
            agent = Agent(session, _package(cv=cv))
            upload = next(f for f in agent.refresh()["fields"] if f["kind"] == "file")
            plan = [{"page": 1, "op": "upload", "key": upload["key"], "label": upload["label"], "document": "cv",
                     "value": "CV Maria Rossi - Global Senior Product Lead Logistics (mfd).pdf", "source": "cv"}]
            self.assertEqual(agent.replay(plan), 1)
            self.assertEqual(agent.summary()[0]["value"], "CV Maria Rossi.pdf")
            self.assertEqual(session.page.evaluate("window.__uploaded || null"), "CV Maria Rossi.pdf")

    def test_apply_for_this_role_opens_the_form_and_is_never_the_submit(self):
        cv = Document("CV Maria Rossi.pdf", b"%PDF-1.4 test")
        with FormSession(f"{self.base}/sprint95_wizard.html") as session:
            session.open()
            agent = Agent(session, _package(cv=cv))
            snapshot = agent.refresh()
            apply = next(b for b in snapshot["buttons"] if b["label"] == "Apply for this role")
            self.assertTrue(apply["entry_like"])
            hidden_cv = next(f for f in snapshot["fields"] if f["kind"] == "file")
            self.assertTrue(hidden_cv["hidden"])
            # Il CV nel campo nascosto non rende "Apply for this role" un invio.
            self.assertEqual(agent._execute("upload_file", {"field_id": hidden_cv["id"], "document": "cv"})[0], "ok")
            text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": apply["id"]})
            self.assertTrue(error and "non c'è un modulo" in text)
            self.assertIsNone(outcome)
            self.assertFalse(agent._execute("click", {"element_id": apply["id"]})[2])
            labels = [f["label"] for f in agent.snapshot["fields"]]
            self.assertIn("Full name *", labels)
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)

    def test_review_page_without_fields_at_the_end_of_a_filled_wizard_is_ready(self):
        # Caso reale (R6): l'ultimo passo di un modulo a passi è un riepilogo
        # senza campi con "Submit": la regola di R1 lo rifiutava.
        with FormSession(f"{self.base}/sprint95_review.html") as session:
            session.open()
            agent = Agent(session, _package())
            name = next(f for f in agent.refresh()["fields"] if f["label"].startswith("Full name"))
            self.assertFalse(agent._execute("fill_field", {"field_id": name["id"], "value": "Maria Rossi", "source": "profile"})[2])
            next_button = next(b for b in agent.refresh()["buttons"] if b["label"] == "Next")
            self.assertFalse(agent._execute("click", {"element_id": next_button["id"]})[2])
            snapshot = agent.refresh()
            self.assertFalse([f for f in snapshot["fields"] if not f.get("hidden")])
            submit_button = next(b for b in snapshot["buttons"] if b["label"] == "Submit")
            _text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": submit_button["id"]})
            self.assertFalse(error)
            self.assertEqual(outcome.kind, "ready")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)

    def test_month_picker_that_refuses_typed_text_is_set_from_the_calendar(self):
        # Caso reale (R8): i campi "From"/"To" di un portale tornano al valore
        # di prima quando si scrive la data; il mese si sceglie dal calendario
        # (anno dal menu o con le frecce), anche nella ricompilazione.
        url = f"{self.base}/sprint95_monthpicker.html"
        read = "['from', 'to'].map(id => document.getElementById(id).value)"
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package())
            fields = {f["label"].rstrip("*"): f for f in agent.refresh()["fields"]}
            self.assertFalse(agent._execute("fill_field", {"field_id": fields["From"]["id"], "value": "09/2018", "source": "profile"})[2])
            self.assertFalse(agent._execute("fill_field", {"field_id": fields["To"]["id"], "value": "2023-05", "source": "profile"})[2])
            self.assertEqual(session.page.evaluate(read), ["09/2018", "05/2023"])
            plan = list(agent.state.plan)
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package())
            agent.refresh()
            self.assertEqual(agent.replay(plan), 2)
            self.assertEqual(session.page.evaluate(read), ["09/2018", "05/2023"])

    def test_month_and_year_are_read_from_the_usual_formats(self):
        for value, expected in (("09/2022", (2022, 9)), ("2022-09", (2022, 9)), ("2022-09-15", (2022, 9)), ("Sep 2022", (2022, 9)), ("settembre 2022", (2022, 9)), ("Mär 2021", (2021, 3))):
            self.assertEqual(browser.month_year(value), expected, value)
        for value in ("13/2022", "15/09/2022", "Maria", ""):
            self.assertIsNone(browser.month_year(value), value)

    def test_verification_page_instead_of_the_form_is_a_block_not_an_empty_form(self):
        # Caso reale (R10): un portale rispondeva con "Just a moment…"
        # (verifica anti-robot) e l'agente lo passava a mano come "pagina
        # vuota". Si aspetta come un browser e, se resta, è site_blocked.
        from . import agent as agent_module

        with patch.object(agent_module, "CHALLENGE_WAIT_MS", 200), FormSession(f"{self.base}/sprint95_challenge.html") as session:
            session.open()
            agent = Agent(session, _package())
            agent.refresh()
            _text, outcome, error = agent._execute("handoff", {"reason": "unsupported", "note": "pagina vuota"})
        self.assertFalse(error)
        self.assertEqual(outcome.reason, "site_blocked")
        with patch.object(agent_module, "CHALLENGE_WAIT_MS", 4000), FormSession(f"{self.base}/sprint95_challenge.html?pass") as session:
            session.open()
            agent = Agent(session, _package())
            agent.refresh()
            text, outcome, error = agent._execute("handoff", {"reason": "unsupported", "note": "pagina vuota"})
            self.assertTrue(error)
            self.assertIsNone(outcome)
            self.assertIn("Full name", text)

    def test_empty_page_with_challenged_data_requests_is_a_block(self):
        # Caso reale (R11): portale a pagina singola con il documento normale
        # (200) ma le richieste di dati bloccate dal CDN con una verifica
        # (429, cf-mitigated: challenge): pagina vuota, passata a mano come
        # "modulo vuoto". È un blocco del sito, nella compilazione e nel
        # controllo del link; con i dati che arrivano il modulo si vede.
        from . import agent as agent_module
        from . import link_finder
        from .test_sprint93 import _find

        with patch.object(agent_module, "CHALLENGE_WAIT_MS", 200), FormSession(f"{self.base}/sprint95_spa.html") as session:
            session.open()
            self.assertTrue(session.challenged)
            agent = Agent(session, _package())
            agent.refresh()
            _text, outcome, error = agent._execute("handoff", {"reason": "unsupported", "note": "pagina vuota"})
        self.assertFalse(error)
        self.assertEqual(outcome.reason, "site_blocked")
        self.assertIn("richieste del sito", outcome.note)
        with self.settings(LINK_PAGE_PAUSE_SECONDS=0), patch.object(link_finder, "RETRY_MIN_SECONDS", 0), \
                patch.object(link_finder, "RETRY_MAX_SECONDS", 0):
            result, _searches, _finder = _find(user_url=f"{self.base}/sprint95_spa.html")
            self.assertEqual(result.outcome, "blocked")
            result, _searches, _finder = _find(user_url=f"{self.base}/sprint95_spa.html?ok")
            self.assertEqual(result.outcome, "form")

    def test_pasted_job_search_page_is_not_a_form(self):
        # Caso reale (R10): il link incollato era la ricerca delle offerte del
        # portale (parole chiave e filtri), accettata come modulo.
        from .test_sprint93 import _find

        with self.settings(LINK_PAGE_PAUSE_SECONDS=0):
            result, _searches, _finder = _find(user_url=f"{self.base}/sprint95_search.html")
            self.assertEqual(result.outcome, "not_found")
            result, _searches, _finder = _find(user_url=f"{self.base}/sprint95_upload_name.html")
            self.assertEqual(result.outcome, "form")

    # -- annuncio chiuso --------------------------------------------------
    def test_closed_posting_is_recognised(self):
        with FormSession(f"{self.base}/sprint95_closed.html", any_public_host=True) as session:
            session.open()
            closed = LinkFinder._closed_posting(SimpleNamespace(session=session))
        self.assertEqual(closed, "job is no longer available")
        with FormSession(f"{self.base}/sprint95_phenom.html", any_public_host=True) as session:
            session.open()
            self.assertEqual(LinkFinder._closed_posting(SimpleNamespace(session=session)), "")

    # -- sito che non risponde -----------------------------------------------
    def test_site_that_does_not_answer_is_unreachable(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with FormSession(f"http://127.0.0.1:{port}/apply") as session:
            with self.assertRaises(FormBlocked) as caught:
                session.open()
        self.assertTrue(caught.exception.unreachable)
        self.assertIn("ECONNREFUSED", caught.exception.detail)


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"})
class UnreachableTaskTests(TestCase):
    def test_application_on_a_site_that_does_not_answer_goes_to_manual(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        user = _user("reach95@example.com", plan="executive")
        application = _ready_application(user, form_url=f"http://127.0.0.1:{port}/apply")
        JobApplication.objects.filter(pk=application.pk).update(status=Status.QUEUED, run_date=timezone.localdate(), queued_at=timezone.now())
        with patch("apps.common.ai.bedrock_client", side_effect=AssertionError("niente AI")), \
                patch.object(tasks, "free_memory_mb", return_value=4000):
            self.assertEqual(tasks.run_application.run(application.pk), "unreachable")
        application.refresh_from_db()
        self.assertEqual((application.status, application.reason), (Status.MANUAL_REQUIRED, Reason.UNREACHABLE))
        self.assertIn("ECONNREFUSED", application.error)


class _Locator:
    def __init__(self, failures):
        self.failures = list(failures)
        self.clicks = 0

    def click(self):
        self.clicks += 1
        if self.failures:
            raise Exception(self.failures.pop(0))


# Log di Playwright come nel caso reale: "performing click action" e poi il
# velo che intercetta l'evento (il clic non arriva al pulsante).
INTERCEPTED = ("Locator.click: Timeout 10000ms exceeded.\nCall log:\n  - attempting click action\n"
               "  - element is visible, enabled and stable\n    - performing click action\n"
               "  - <div class=\"onetrust-pc-dark-filter\"></div> from "
               "<div id=\"onetrust-consent-sdk\">…</div> subtree intercepts pointer events\n  - retrying click action")


class ClickRetryTests(TestCase):
    def _session(self, dismissed):
        session = FormSession("https://jobs.example-ats.example/apply")
        session.dismiss_consent = lambda: dismissed
        return session

    def test_click_covered_by_the_banner_is_retried_once_after_closing_it(self):
        locator = _Locator([INTERCEPTED])
        self._session("Reject All")._click(locator)
        self.assertEqual(locator.clicks, 2)

    def test_click_still_covered_or_without_banner_is_blocked(self):
        for dismissed, failures in (("", [INTERCEPTED]), ("Reject All", [INTERCEPTED, INTERCEPTED])):
            with self.assertRaises(browser.ClickBlocked):
                self._session(dismissed)._click(_Locator(failures))

    def test_other_errors_and_clicks_already_done_are_not_blocked_clicks(self):
        done = INTERCEPTED + "\n  - performing click action\n  - click action done\n  - waiting for scheduled navigations to finish"
        for failure in ("Locator.click: Target closed", done):
            with self.assertRaises(Exception) as caught:
                self._session("Reject All")._click(_Locator([failure]))
            self.assertNotIsInstance(caught.exception, browser.ClickBlocked)


class AgentRulesTests(TestCase):
    def test_closed_posting_handoff(self):
        agent = Agent(_FakeSession(_snap()), _package(), state=RunState())
        agent.refresh()
        _text, outcome, _error = agent._execute("handoff", {"reason": "posting_closed", "note": "no longer available"})
        self.assertEqual((outcome.kind, outcome.reason), ("handoff", "posting_closed"))

    def test_resume_drops_stale_values_and_keeps_the_last_one(self):
        plan = [
            {"page": 1, "op": "fill", "key": "text:city", "value": "Old Town, Region", "source": "profile"},
            {"page": 1, "op": "fill", "key": "text:street", "value": "First Street 1", "source": "profile"},
            {"page": 1, "op": "fill", "key": "text:street", "value": "Main Street 2", "source": "profile"},
            {"page": 1, "op": "fill", "key": "text:motivation", "value": "Riformulato dal CV", "source": "cv"},
            {"page": 1, "op": "select", "key": "select:years", "value": "5", "source": "profile"},
            {"page": 1, "op": "click", "key": "button:Next", "label": "Next"},
            {"page": 2, "op": "fill", "key": "text:salary", "value": "[RAL]", "source": "answers"},
            # R7: valore ricavato dai dati ("+39" nel pacchetto), non superato.
            {"page": 2, "op": "select", "key": "select:phoneCode", "value": "Italy (+39)", "source": "answers"},
        ]
        package_text = "Indirizzo: Main Street 2, New City. Retribuzione: [RAL]. Prefisso: +39"
        kept = fresh_plan(plan, package_text)
        self.assertEqual([(e["key"], e.get("value")) for e in kept], [
            ("text:street", "Main Street 2"), ("text:motivation", "Riformulato dal CV"), ("select:years", "5"),
            ("button:Next", None), ("text:salary", "[RAL]"), ("select:phoneCode", "Italy (+39)"),
        ])

    def test_repeated_required_labels_say_which_block_they_belong_to(self):
        fields = [
            {"id": "f1", "key": "text:t0", "kind": "text", "label": "Job Title*", "required": True, "value": "Analyst"},
            {"id": "f2", "key": "text:c0", "kind": "text", "label": "Company*", "required": True, "value": "Uno"},
            {"id": "f3", "key": "text:to0", "kind": "text", "label": "To*", "required": True, "value": ""},
            {"id": "f4", "key": "text:t1", "kind": "text", "label": "Job Title*", "required": True, "value": "Consultant"},
            {"id": "f5", "key": "text:c1", "kind": "text", "label": "Company*", "required": True, "value": "Uno"},
            {"id": "f6", "key": "text:to1", "kind": "text", "label": "To*", "required": True, "value": ""},
            {"id": "f7", "key": "text:city", "kind": "text", "label": "City*", "required": True, "value": ""},
        ]
        agent = Agent(_FakeSession(_snap(fields=fields)), _package(), state=RunState())
        questions = agent._questions_for_empty_required()
        self.assertEqual([q["label"] for q in questions], ["To* (Job Title* Analyst)", "To* (Job Title* Consultant)", "City*"])
        self.assertEqual([q["field_label"] for q in questions], ["To*", "To*", "City*"])


# --- R2: codice di verifica con la pagina aperta ---------------------------------

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "sprint95"}}


class FakeOtpClaude:
    """AI simulata per `sprint95_otp.html`: email, "Send code" una volta,
    codice chiesto all'utente, Verify, poi il modulo. Non vede mai il codice."""

    def __init__(self):
        self.calls = 0
        self.stage = 0
        self.seen = []
        self.messages = SimpleNamespace(create=self.create)

    def _decide(self, messages):
        from .test_sprint91 import BUTTON_RE, FIELD_RE, FakeClaude

        page = FakeClaude._page(messages)
        fields = {label: field_id for field_id, _kind, _star, label, _opts, _value in FIELD_RE.findall(page)}
        buttons = {label: button_id for button_id, _kind, label, _submit in BUTTON_RE.findall(page)}
        steps = [
            ("Email address *", None, lambda: ("fill_field", {"field_id": fields["Email address *"], "value": "maria@example.com",
                                                              "source": "profile"})),
            (None, "Send code", lambda: ("click", {"element_id": buttons["Send code"]})),
            ("Verification code *", None, lambda: ("ask_user", {"questions": [
                {"field_id": fields["Verification code *"], "kind": "code", "question": "Codice di verifica mandato via email"}]})),
            (None, "Verify", lambda: ("click", {"element_id": buttons["Verify"]})),
            ("Full name *", None, lambda: ("fill_field", {"field_id": fields["Full name *"], "value": "Maria Rossi", "source": "profile"})),
            ("Resume *", None, lambda: ("upload_file", {"field_id": fields["Resume *"], "document": "cv"})),
            (None, "Submit application", lambda: ("ready_to_submit", {"submit_button_id": buttons["Submit application"]})),
        ]
        field, button, call = steps[min(self.stage, len(steps) - 1)]
        if (field and field not in fields) or (button and button not in buttons):
            return [("read_page", {})]
        self.stage += 1
        return [call()]

    def create(self, **kwargs):
        from .test_sprint91 import _Block

        self.calls += 1
        self.seen.append(repr(kwargs["messages"]))
        if self.calls > 30:
            from .test_sprint91 import FakeClaude

            raise AssertionError(f"l'agente gira a vuoto: {FakeClaude._page(kwargs['messages'])[-1500:]}")
        blocks = [_Block(type="tool_use", id=f"t{self.calls}-{i}", name=name, input=args)
                  for i, (name, args) in enumerate(self._decide(kwargs["messages"]))]
        usage = SimpleNamespace(input_tokens=100, output_tokens=10, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return SimpleNamespace(content=blocks, stop_reason="tool_use", usage=usage)


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"}, CACHES=LOCMEM)
class LiveCodeTests(TransactionTestCase):
    """Il worker tiene aperta la pagina del modulo finto mentre l'utente
    (un thread del test, come la PWA) scrive il codice e conferma l'invio."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=FORMS))
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        super().tearDownClass()

    def setUp(self):
        from apps.profiles.models import Profile

        self.user = _user("otp95@example.com")
        Profile.objects.create(user=self.user, email="maria@example.com")
        self.application = _ready_application(self.user, form_url=f"{self.base}/sprint95_otp.html")
        JobApplication.objects.filter(pk=self.application.pk).update(
            status=Status.QUEUED, run_date=timezone.localdate(), queued_at=timezone.now())
        _QuietHandler.requested.clear()

    def _user_side(self, code="246810", confirm=True):
        """Come la PWA: risponde alla domanda del codice e preme Invia."""
        from django.db import close_old_connections

        from . import services

        def act():
            try:
                deadline = time.monotonic() + 60
                answered = False
                while time.monotonic() < deadline:
                    application = JobApplication.objects.get(pk=self.application.pk)
                    if not answered and application.status == Status.NEEDS_INPUT and application.pending_questions:
                        self.question = application.pending_questions[0]
                        services.answer_questions(application, [{"id": "q1", "answer": code}])
                        answered = True
                    elif answered and confirm and application.status == Status.READY:
                        self.live_until = application.submit_button.get("live_until")
                        services.confirm_send(application)
                        return
                    elif application.status not in (Status.QUEUED, Status.RUNNING, Status.NEEDS_INPUT, Status.READY):
                        return
                    time.sleep(0.1)
            finally:
                close_old_connections()

        thread = threading.Thread(target=act)
        thread.start()
        return thread

    def _run(self, client):
        with patch("apps.common.ai.bedrock_client", return_value=client), patch.object(tasks, "free_memory_mb", return_value=4000), \
                patch.object(tasks, "LIVE_POLL_MS", 100), patch("apps.applications.tasks.run_application.delay") as delay:
            result = tasks.run_application.run(self.application.pk)
        self.application.refresh_from_db()
        return result, delay

    def test_code_is_asked_once_typed_by_the_system_and_the_form_is_sent_in_the_same_session(self):
        client = FakeOtpClaude()
        user = self._user_side()
        result, delay = self._run(client)
        user.join()
        self.assertEqual(result, "submitted")
        self.assertEqual(self.application.status, Status.SUBMITTED)
        self.assertEqual(self.question["kind"], "code")
        self.assertTrue(self.question["expires_at"])
        self.assertTrue(self.live_until)
        # Un solo codice mandato e un solo invio; nessun nuovo task dopo la conferma.
        self.assertEqual(sum(path.startswith("/sprint95_code_sent") for path in _QuietHandler.requested), 1)
        self.assertEqual([path for path in _QuietHandler.requested if path.startswith("/sprint95_submitted")],
                         ["/sprint95_submitted?name=Maria%20Rossi"])
        delay.assert_not_called()
        # Il codice non arriva mai al modello, nel piano, nelle risposte o nella cache.
        self.assertFalse(any("246810" in text for text in client.seen))
        self.assertNotIn("246810", repr(self.application.fill_plan))
        self.assertNotIn("246810", repr(self.application.user_answers))
        self.assertNotIn("246810", repr(self.application.summary))
        self.assertIsNone(cache.get(tasks.code_cache_key(self.application.pk)))
        self.assertTrue(any(e["op"] == "code" for e in self.application.fill_plan))
        self.assertTrue(any(e.get("sends_code") for e in self.application.fill_plan))

    def test_no_code_in_time_closes_the_page_and_never_resends(self):
        with patch.object(tasks, "LIVE_WAIT_SECONDS", 1):
            result, delay = self._run(FakeOtpClaude())
        self.assertEqual(result, "expired")
        self.assertEqual((self.application.status, self.application.reason), (Status.FAILED, Reason.SESSION_EXPIRED))
        self.assertEqual(self.application.fill_plan, [])
        self.assertEqual(self.application.pending_questions, [])
        self.assertEqual(sum(path.startswith("/sprint95_code_sent") for path in _QuietHandler.requested), 1)
        self.assertFalse(any(path.startswith("/sprint95_submitted") for path in _QuietHandler.requested))

    def test_no_confirmation_in_time_is_not_sent(self):
        user = self._user_side(confirm=False)
        with patch.object(tasks, "LIVE_WAIT_SECONDS", 3):
            result, _delay = self._run(FakeOtpClaude())
        user.join()
        self.assertEqual(result, "session_expired")
        self.assertEqual((self.application.status, self.application.reason), (Status.FAILED, Reason.SESSION_EXPIRED))
        self.assertEqual((self.application.fill_plan, self.application.submit_button), ([], {}))
        self.assertFalse(any(path.startswith("/sprint95_submitted") for path in _QuietHandler.requested))

    def test_without_a_live_session_a_code_is_handed_off(self):
        with FormSession(f"{self.base}/sprint95_otp.html") as session:
            session.open()
            agent = Agent(session, _package())
            snapshot = agent.refresh()
            email = next(f for f in snapshot["fields"] if f["label"].startswith("Email"))
            agent._execute("fill_field", {"field_id": email["id"], "value": "maria@example.com", "source": "profile"})
            send = next(b for b in agent.refresh()["buttons"] if b["label"] == "Send code")
            agent._execute("click", {"element_id": send["id"]})
            code = next(f for f in agent.refresh()["fields"] if f["label"].startswith("Verification code"))
            _text, outcome, _error = agent._execute("ask_user", {"questions": [{"field_id": code["id"], "kind": "code", "question": "Codice"}]})
        self.assertEqual((outcome.kind, outcome.reason), ("handoff", "unsupported"))


@override_settings(CACHES=LOCMEM)
class LiveServiceTests(TestCase):
    def setUp(self):
        self.user = _user("live95@example.com")
        self.application = _ready_application(self.user)

    def _waiting(self, kind="code", seconds=600):
        expires = (timezone.now() + timedelta(seconds=seconds)).isoformat()
        JobApplication.objects.filter(pk=self.application.pk).update(status=Status.NEEDS_INPUT, pending_questions=[
            {"id": "q1", "label": "Codice", "kind": kind, "options": [], "field_label": "Code", "expires_at": expires}])
        self.application.refresh_from_db()

    def test_code_goes_only_to_the_cache_and_the_worker_resumes_without_a_new_task(self):
        from . import services

        self._waiting()
        with patch("apps.applications.tasks.run_application.delay") as delay:
            services.answer_questions(self.application, [{"id": "q1", "answer": " 246810 "}])
        self.application.refresh_from_db()
        self.assertEqual((self.application.status, self.application.pending_questions), (Status.RUNNING, []))
        self.assertEqual(self.application.user_answers, [])
        self.assertEqual(cache.get(tasks.code_cache_key(self.application.pk)), "246810")
        delay.assert_not_called()

    def test_live_answers_are_kept_and_expired_questions_are_refused(self):
        from . import services

        self._waiting(kind="text")
        services.answer_questions(self.application, [{"id": "q1", "answer": "Sì"}])
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Status.RUNNING)
        self.assertEqual(self.application.user_answers[-1]["answer"], "Sì")
        self._waiting(seconds=-1)
        with self.assertRaises(ValueError):
            services.answer_questions(self.application, [{"id": "q1", "answer": "246810"}])
        self.assertIsNone(cache.get(tasks.code_cache_key(self.application.pk)))

    def test_live_confirmation_has_a_deadline_and_no_new_task(self):
        from . import services
        from .serializers import JobApplicationSerializer

        until = (timezone.now() + timedelta(minutes=5)).isoformat()
        JobApplication.objects.filter(pk=self.application.pk).update(
            status=Status.READY, submit_button={"key": "button:Submit", "label": "Submit", "live_until": until})
        self.application.refresh_from_db()
        self.assertEqual(JobApplicationSerializer(self.application).data["live_until"], until)
        with patch("apps.applications.tasks.run_application.delay") as delay, self.captureOnCommitCallbacks(execute=True):
            services.confirm_send(self.application)
        delay.assert_not_called()
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Status.SUBMITTING)
        self.assertIsNotNone(self.application.dispatched_at)
        past = (timezone.now() - timedelta(seconds=1)).isoformat()
        JobApplication.objects.filter(pk=self.application.pk).update(
            status=Status.READY, submit_button={"key": "button:Submit", "label": "Submit", "live_until": past})
        self.application.refresh_from_db()
        with self.assertRaises(ValueError):
            services.confirm_send(self.application)


class PackagePrecedenceTests(TestCase):
    def test_upload_names_stay_short(self):
        from .package import UPLOAD_NAME_MAX, upload_filename

        user = SimpleNamespace(first_name="Maria Antonietta Carlotta Federica", last_name="Rossi Bianchi Verdi Neri", email="x@example.com")
        name = upload_filename("Cover letter", user)
        self.assertLessEqual(len(name), UPLOAD_NAME_MAX)
        self.assertTrue(name.startswith("Cover letter Maria") and name.endswith(".pdf"))
        self.assertEqual(upload_filename("CV", SimpleNamespace(first_name="", last_name="", email="x@example.com")), "CV x@example.com.pdf")

    def test_standard_answer_wins_over_an_old_answer_for_the_same_question(self):
        from .models import ApplicationAnswers
        from .package import build_package

        user = _user("pkg95@example.com")
        application = _ready_application(user)
        ApplicationAnswers.objects.filter(user=user).update(custom_answers=[{"question": "Postcode", "answer": "1000"}])
        application.user_answers = [
            {"question": "Postcode", "field": "Postcode *", "answer": "9999"},
            {"question": "Notice period", "field": "", "answer": "1 month"},
            {"question": "Notice period", "field": "", "answer": "3 months"},
        ]
        application.save()
        text = build_package(application).text
        self.assertIn("1000", text)
        self.assertNotIn("9999", text)
        self.assertIn("3 months", text)
        self.assertNotIn("Risposta: 1 month", text)
