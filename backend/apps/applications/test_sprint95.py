import socket
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

from django.test import TestCase, override_settings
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


def _package(cv=None):
    return SimpleNamespace(language="english", cv=cv, cover_letter=None, answered=frozenset(), text="")


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"})
class FakeFormsTests(TestCase):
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
                    ("How many years of professional experience do you have in freight forwarding?*",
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
        ]
        package_text = "Indirizzo: Main Street 2, New City. Retribuzione: [RAL]"
        kept = fresh_plan(plan, package_text)
        self.assertEqual([(e["key"], e.get("value")) for e in kept], [
            ("text:street", "Main Street 2"), ("text:motivation", "Riformulato dal CV"), ("select:years", "5"),
            ("button:Next", None), ("text:salary", "[RAL]"),
        ])
