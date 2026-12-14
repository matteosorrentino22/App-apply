import io
import json
import threading
import zipfile
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APITestCase

from . import credentials, services
from .agent import Agent, submit
from .browser import FormSession
from .models import JobApplication, PortalCredential
from .test_sprint91 import _ready_application
from .test_sprint94 import _QuietHandler
from .tests import _user

# Sprint 95 (Parte 4, strada A): accessi ai portali salvati dall'utente. Solo
# il portale finto `test_forms/sprint95_login.html` in locale, con
# credenziali finte e una chiave generata per i test: **mai** siti reali.

FORMS = str(Path(__file__).with_name("test_forms"))
KEY = Fernet.generate_key().decode()
EMAIL, PASSWORD = "maria@example.com", "S3cret pass!"
Status = JobApplication.Status
Reason = JobApplication.Reason


def _package():
    return SimpleNamespace(language="english", cv=None, cover_letter=None, answered=frozenset(), text="")


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"}, PORTAL_CREDENTIALS_KEY=KEY)
class PortalSignInTests(TransactionTestCase):
    # Il database si legge da un altro thread durante la sessione del browser:
    # serve una transazione vera, come in LiveCodeTests.
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=FORMS))
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/sprint95_login.html"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        super().tearDownClass()

    def setUp(self):
        self.user = _user("portal95@example.com")

    def _sign_in(self, session, agent):
        snapshot = agent.refresh()
        self.assertTrue(snapshot["has_password"])
        email = next(f for f in snapshot["fields"] if f["label"].startswith("Email"))
        button = next(b for b in snapshot["buttons"] if b["label"] == "Sign In")
        return agent._execute("sign_in", {"username_field_id": email["id"], "button_id": button["id"]})

    def test_apply_link_on_the_review_page_is_the_submit_and_never_clicked_by_the_agent(self):
        # Caso reale (R12): dopo l'accesso il portale mostra il link "Apply"
        # (apre il riepilogo) e poi "Application Review and Submit", dove
        # l'invio è un altro link "Apply". L'agente non lo può premere: lo
        # preme solo il backend dopo la conferma, una volta.
        credentials.save(self.user, "127.0.0.1", EMAIL, PASSWORD)
        url = self.url.replace("sprint95_login.html", "sprint95_review_link.html")
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            self.assertFalse(self._sign_in(session, agent)[2])
            opener = next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")
            text, _outcome, error = agent._execute("click", {"element_id": opener["id"]})
            self.assertFalse(error, text)
            self.assertIn("Application Review and Submit", text)
            self.assertIn('"Apply" (INVIO)', text)
            final = next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")
            text, _outcome, error = agent._execute("click", {"element_id": final["id"]})
            self.assertTrue(error)
            self.assertIn("INVIO", text)
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)
            edit = next(b for b in agent.snapshot["buttons"] if b["label"] == "Edit profile")
            self.assertNotIn("INVIO", agent._execute("read_page", {})[0].split(f"[{edit['id']}]")[1].split("\n")[0])
            text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": final["id"]})
            self.assertFalse(error, text)
            self.assertEqual(outcome.kind, "ready")
            plan = list(agent.state.plan)
        with FormSession(url) as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button, user_id=self.user.pk)
            self.assertEqual(result, "submitted")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 1)
        # Portale che dopo l'accesso va subito al riepilogo: il clic "Apply"
        # del piano non si ripete sulla pagina d'invio (nessun invio).
        with FormSession(url + "?direct") as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button, user_id=self.user.pk)
            self.assertEqual(result, "mismatch")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)

    def test_review_page_data_from_the_old_portal_profile_are_corrected_before_ready(self):
        # Caso reale (R13): il riepilogo mostrava il profilo salvato sul
        # portale, vecchio (paese "Italy"), diverso dai dati dell'utente. Il
        # modello riceve l'avviso di confrontarli; "Edit profile" non è un
        # invio, la correzione entra nel piano e vale anche all'invio.
        credentials.save(self.user, "127.0.0.1", EMAIL, PASSWORD)
        url = self.url.replace("sprint95_login.html", "sprint95_review_link.html")
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            self.assertFalse(self._sign_in(session, agent)[2])
            opener = next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")
            text = agent._execute("click", {"element_id": opener["id"]})[0]
            self.assertIn("PAGINA DI REVISIONE E INVIO", text)
            self.assertIn("Country: Italy", text)
            edit = next(b for b in agent.snapshot["buttons"] if b["label"] == "Edit profile")
            text, _outcome, error = agent._execute("click", {"element_id": edit["id"]})
            self.assertFalse(error, text)
            self.assertNotIn("PAGINA DI REVISIONE E INVIO", text)
            country = next(f for f in agent.snapshot["fields"] if f["label"].startswith("Country"))
            self.assertFalse(agent._execute("select_option", {"field_id": country["id"], "option": "Switzerland", "source": "profile"})[2])
            # Caso reale (R14): il profilo si salva con "Submit". Non è l'invio:
            # la pagina d'invio è il riepilogo già visto, qui ready_to_submit no.
            self.assertIn("MODIFICA DAL RIEPILOGO", agent._execute("read_page", {})[0])
            save = next(b for b in agent.snapshot["buttons"] if b["label"] == "Submit")
            text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": save["id"]})
            self.assertTrue(error)
            self.assertIsNone(outcome)
            text, _outcome, error = agent._execute("click", {"element_id": save["id"]})
            self.assertFalse(error, text)
            self.assertEqual(session.page.evaluate("window.__profileSaves || 0"), 1)
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)
            back = next(b for b in agent.snapshot["buttons"] if b["label"] == "Back to application")
            self.assertFalse(agent._execute("click", {"element_id": back["id"]})[2])
            opener = next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")
            text = agent._execute("click", {"element_id": opener["id"]})[0]
            self.assertIn("Country: Switzerland", text)
            final = next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")
            text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": final["id"]})
            self.assertFalse(error, text)
            plan = list(agent.state.plan)
        self.assertEqual([entry["op"] for entry in plan], ["sign_in", "click", "click", "select", "click", "click", "click"])
        with FormSession(url) as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button, user_id=self.user.pk)
            self.assertEqual(result, "submitted")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 1)
            self.assertEqual(session.page.evaluate("window.__profileSaves || 0"), 1)
            self.assertEqual(session.page.evaluate("window.__country"), "Switzerland")

    def test_after_saving_the_profile_a_real_submit_is_protected_again(self):
        # R14: la modifica vale per un solo salvataggio; dopo, un "Submit"
        # di un modulo è di nuovo l'invio (mai premuto dall'agente).
        credentials.save(self.user, "127.0.0.1", EMAIL, PASSWORD)
        url = self.url.replace("sprint95_login.html", "sprint95_review_link.html")
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            self.assertFalse(self._sign_in(session, agent)[2])
            agent._execute("click", {"element_id": next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")["id"]})
            agent._execute("click", {"element_id": next(b for b in agent.snapshot["buttons"] if b["label"] == "Edit profile")["id"]})
            save = next(b for b in agent.snapshot["buttons"] if b["label"] == "Submit")
            self.assertFalse(agent._execute("click", {"element_id": save["id"]})[2])
            self.assertFalse(agent.state.editing)
            # Stessa pagina del profilo riaperta senza passare dal riepilogo.
            session.page.evaluate("profilePage()")
            agent.refresh()
            save = next(b for b in agent.snapshot["buttons"] if b["label"] == "Submit")
            text, _outcome, error = agent._execute("click", {"element_id": save["id"]})
            self.assertTrue(error)
            self.assertIn("INVIO", text)
            self.assertEqual(session.page.evaluate("window.__profileSaves || 0"), 1)

    def test_final_click_only_on_the_page_and_job_where_the_form_was_ready(self):
        # Caso reale (R15): per tornare alla candidatura l'agente era passato
        # dai risultati di una ricerca ("Apply now" numero 5). Se all'invio
        # la ricompilazione arriva a un'altra offerta, nessun clic.
        credentials.save(self.user, "127.0.0.1", EMAIL, PASSWORD)
        url = self.url.replace("sprint95_login.html", "sprint95_review_link.html")
        with FormSession(url + "?jobId=1") as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            self.assertFalse(self._sign_in(session, agent)[2])
            agent._execute("click", {"element_id": next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")["id"]})
            final = next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")
            _text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": final["id"]})
            self.assertFalse(error)
            self.assertIn("jobId=1", outcome.submit_button["url"])
            plan = list(agent.state.plan)
        with FormSession(url + "?jobId=2") as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button, user_id=self.user.pk)
            self.assertEqual(result, "mismatch")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)
        with FormSession(url + "?jobId=1&utm=x") as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button, user_id=self.user.pk)
            self.assertEqual(result, "submitted")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 1)

    def test_confirmed_click_that_opens_another_form_step_is_not_a_submission(self):
        # Caso reale (R16): dopo la conferma, "Apply" della pagina "Application
        # Review and Submit" apriva un altro passo del modulo (campi e "Next"):
        # esito next_step, non "invio non verificato". Il clic entra nel piano
        # come passo e la compilazione continua fino all'invio vero.
        credentials.save(self.user, "127.0.0.1", EMAIL, PASSWORD)
        url = self.url.replace("sprint95_login.html", "sprint95_review_link.html") + "?steps"
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            self.assertFalse(self._sign_in(session, agent)[2])
            agent._execute("click", {"element_id": next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")["id"]})
            final = next(b for b in agent.snapshot["buttons"] if b["label"] == "Apply")
            _text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": final["id"]})
            self.assertFalse(error)
            plan = list(agent.state.plan)
        with FormSession(url) as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button, user_id=self.user.pk)
            self.assertEqual(result, "next_step")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)
        plan = plan + [{"op": "click", "key": outcome.submit_button["key"], "label": "Apply", "page": 3, "continue": True}]
        with FormSession(url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            self.assertEqual(agent.replay(plan), len(plan))
            position = next(f for f in agent.snapshot["fields"] if f["label"].startswith("Current position"))
            self.assertFalse(agent._execute("fill_field", {"field_id": position["id"], "value": "Product Lead", "source": "profile"})[2])
            text, _outcome, error = agent._execute("click", {"element_id": next(b for b in agent.snapshot["buttons"] if b["label"] == "Next")["id"]})
            self.assertFalse(error, text)
            self.assertIn('"Submit" (INVIO)', text)
            last = next(b for b in agent.snapshot["buttons"] if b["label"] == "Submit")
            _text, outcome, error = agent._execute("ready_to_submit", {"submit_button_id": last["id"]})
            self.assertFalse(error, _text)
            plan = list(agent.state.plan)
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 0)
        with FormSession(url) as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, outcome.submit_button, user_id=self.user.pk)
            self.assertEqual(result, "submitted")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 1)
            self.assertEqual(session.page.evaluate("window.__position"), "Product Lead")

    def test_next_step_outcome_keeps_the_click_in_the_plan_and_allows_retry(self):
        from . import tasks

        application = _ready_application(self.user)
        application.status = JobApplication.Status.SUBMITTING
        application.fill_plan = [{"op": "sign_in", "key": "text:email", "page": 1}]
        application.submit_button = {"key": "button:Apply", "label": "Apply", "url": "https://portal.example/review?jobId=1"}
        application.progress_page = 3
        application.save()
        self.assertEqual(tasks._submit_outcome(application, "next_step", [], b"", "", None), "next_step")
        application.refresh_from_db()
        self.assertEqual(application.status, JobApplication.Status.FAILED)
        self.assertEqual(application.reason, JobApplication.Reason.NEXT_STEP)
        self.assertIsNone(application.submitted_at)
        self.assertEqual(application.submit_button, {})
        self.assertEqual(application.fill_plan[-1], {"op": "click", "key": "button:Apply", "label": "Apply", "page": 3, "continue": True})
        with patch.object(services, "dispatch") as dispatch:
            services.retry(application)
        application.refresh_from_db()
        self.assertEqual(application.status, JobApplication.Status.QUEUED)
        dispatch.assert_called_once_with(application.pk)

    def test_saved_sign_in_is_typed_by_the_system_and_never_reaches_the_model(self):
        credential = credentials.save(self.user, "127.0.0.1", EMAIL, PASSWORD)
        self.assertNotIn(PASSWORD, credential.password)
        self.assertNotIn(EMAIL, credential.username)
        with FormSession(self.url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            text, outcome, error = self._sign_in(session, agent)
            self.assertFalse(error, text)
            self.assertIsNone(outcome)
            self.assertEqual(session.page.evaluate("window.__logins"), 1)
            self.assertEqual(session.page.evaluate("window.__created || 0"), 0)
            # La pagina dopo l'accesso mostra l'email: al modello arriva mascherata.
            self.assertIn("Signed in as", session.page_text())
            self.assertNotIn(EMAIL, text)
            self.assertIn(credentials.MASK, text)
            name = next(f for f in agent.snapshot["fields"] if f["label"].startswith("Full name"))
            self.assertFalse(agent._execute("fill_field", {"field_id": name["id"], "value": "Maria Rossi", "source": "profile"})[2])
            plan = list(agent.state.plan)
            button = next(b for b in agent.refresh()["buttons"] if b["label"] == "Submit application")
            summary = agent.summary()
        dumped = json.dumps([plan, summary])
        self.assertNotIn(PASSWORD, dumped)
        self.assertNotIn(EMAIL, dumped)
        self.assertEqual(plan[0]["op"], "sign_in")
        self.assertEqual(summary[0]["value"], "127.0.0.1")
        credential.refresh_from_db()
        self.assertEqual(credential.last_result, PortalCredential.Result.OK)
        self.assertIsNotNone(credential.last_used_at)
        # Invio dopo la conferma: nuova sessione, nuovo accesso dal piano, un clic.
        with FormSession(self.url) as session:
            session.open()
            result, _errors, _shot = submit(session, _package(), plan, {"key": button["key"], "label": button["label"]},
                                            user_id=self.user.pk)
            self.assertEqual(result, "submitted")
            self.assertEqual(session.page.evaluate("window.__sent || 0"), 1)

    def test_rejected_sign_in_is_tried_once_and_then_never_again_until_updated(self):
        credentials.save(self.user, "127.0.0.1", EMAIL, "wrong password")
        with FormSession(self.url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            _text, outcome, error = self._sign_in(session, agent)
            self.assertFalse(error)
            self.assertEqual((outcome.kind, outcome.reason), ("handoff", "login_rejected"))
            self.assertEqual(session.page.evaluate("window.__logins"), 1)
            # Nella stessa compilazione non si riprova.
            text, _outcome, error = self._sign_in(session, agent)
            self.assertTrue(error)
            self.assertEqual(session.page.evaluate("window.__logins"), 1)
        self.assertEqual(PortalCredential.objects.get(user=self.user).last_result, PortalCredential.Result.REJECTED)
        # Compilazione nuova: accesso già rifiutato, nessun tentativo.
        with FormSession(self.url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            _text, outcome, _error = self._sign_in(session, agent)
            self.assertEqual(outcome.reason, "login_rejected")
            self.assertEqual(session.page.evaluate("window.__logins"), 0)
        # Aggiornato dall'utente: si può riprovare.
        credentials.save(self.user, "127.0.0.1", EMAIL, PASSWORD)
        self.assertEqual(PortalCredential.objects.get(user=self.user).last_result, "")

    def test_without_a_saved_sign_in_nothing_is_typed(self):
        with FormSession(self.url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            text, outcome, error = self._sign_in(session, agent)
            self.assertTrue(error)
            self.assertIn("login_required", text)
            self.assertIsNone(outcome)
            self.assertEqual(session.page.evaluate("window.__logins"), 0)
            self.assertEqual(session.page.evaluate("document.getElementById('email').value"), "")

    def test_sign_in_of_another_site_is_never_used(self):
        credentials.save(self.user, "portal.example.com", EMAIL, PASSWORD)
        self.assertIsNone(credentials.for_host(self.user, "https://other.example.com/login"))
        self.assertEqual(credentials.for_host(self.user, "https://jobs.portal.example.com/x").host, "portal.example.com")
        self.assertIsNone(credentials.for_host(self.user, "https://evilportal.example.com/"))
        with FormSession(self.url) as session:
            session.open()
            agent = Agent(session, _package(), user_id=self.user.pk)
            _text, _outcome, error = self._sign_in(session, agent)
            self.assertTrue(error)
            self.assertEqual(session.page.evaluate("window.__logins"), 0)


@override_settings(PORTAL_CREDENTIALS_KEY=KEY)
class PortalCredentialApiTests(APITestCase):
    def setUp(self):
        self.user = _user("api95@example.com")
        self.client.force_authenticate(self.user)

    def test_saved_password_is_encrypted_and_never_returned(self):
        response = self.client.post("/api/portal-credentials/", {"host": "https://www.Portal.example.com/login?x=1", "username": EMAIL, "password": PASSWORD}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["host"], "portal.example.com")
        self.assertEqual(response.data["username"], EMAIL)
        self.assertNotIn("password", response.data)
        stored = PortalCredential.objects.get(user=self.user)
        self.assertNotIn(PASSWORD, stored.password)
        self.assertEqual(credentials.decrypt(stored.password), PASSWORD)
        listing = self.client.get("/api/portal-credentials/")
        self.assertTrue(listing.data["available"])
        self.assertNotIn(PASSWORD, json.dumps(listing.data, default=str))
        # Stesso sito: si aggiorna, non se ne crea un altro.
        PortalCredential.objects.filter(pk=stored.pk).update(last_result="rejected")
        again = self.client.post("/api/portal-credentials/", {"host": "portal.example.com", "username": EMAIL, "password": "new pass"}, format="json")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(PortalCredential.objects.get(pk=stored.pk).last_result, "")
        self.assertEqual(self.client.delete(f"/api/portal-credentials/{stored.pk}/").status_code, 204)
        self.assertFalse(PortalCredential.objects.exists())

    def test_invalid_site_other_users_and_plans(self):
        self.assertEqual(self.client.post("/api/portal-credentials/", {"host": "not a site", "username": EMAIL, "password": PASSWORD}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/portal-credentials/", {"host": "portal.example.com", "username": EMAIL, "password": "  "}, format="json").status_code, 400)
        other = _user("other95@example.com")
        foreign = credentials.save(other, "portal.example.com", EMAIL, PASSWORD)
        self.assertEqual(self.client.delete(f"/api/portal-credentials/{foreign.pk}/").status_code, 404)
        self.assertEqual(self.client.get("/api/portal-credentials/").data["credentials"], [])
        self.client.force_authenticate(_user("pro95@example.com", "pro"))
        self.assertEqual(self.client.get("/api/portal-credentials/").status_code, 403)

    @override_settings(PORTAL_CREDENTIALS_KEY="")
    def test_without_the_key_the_feature_is_off(self):
        self.assertFalse(self.client.get("/api/portal-credentials/").data["available"])
        response = self.client.post("/api/portal-credentials/", {"host": "portal.example.com", "username": EMAIL, "password": PASSWORD}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(PortalCredential.objects.exists())

    def test_export_has_site_and_user_but_no_password_and_deletion_removes_them(self):
        from apps.accounts.account_data import build_export, delete_account

        credentials.save(self.user, "portal.example.com", EMAIL, PASSWORD)
        archive = zipfile.ZipFile(io.BytesIO(build_export(self.user).read()))
        raw = archive.read("dati.json").decode()
        data = json.loads(raw)
        self.assertEqual(data["portal_credentials"][0]["host"], "portal.example.com")
        self.assertEqual(data["portal_credentials"][0]["username"], EMAIL)
        self.assertNotIn(PASSWORD, raw)
        delete_account(self.user)
        self.assertFalse(PortalCredential.objects.exists())

    def test_login_required_can_be_retried_with_a_saved_sign_in(self):
        application = _ready_application(self.user)
        application.status, application.reason = Status.MANUAL_REQUIRED, Reason.LOGIN_REQUIRED
        application.form_url = "https://jobs.portal.example.com/apply/1"
        application.save()
        with self.assertRaises(ValueError):
            services.retry(application)
        credentials.save(self.user, "portal.example.com", EMAIL, PASSWORD)
        response = self.client.get(f"/api/jobs/{application.job_id}/application/")
        self.assertTrue(response.data["saved_login"])
        services.retry(application)
        self.assertEqual(JobApplication.objects.get(pk=application.pk).status, Status.QUEUED)

    def test_mask_hides_every_saved_value_whatever_the_case(self):
        self.assertEqual(credentials.mask("Signed in as Maria@Example.com", [EMAIL]), f"Signed in as {credentials.MASK}")
        credentials.save(self.user, "portal.example.com", EMAIL, PASSWORD)
        self.assertEqual(credentials.secrets(self.user.pk), sorted([EMAIL, PASSWORD], key=len, reverse=True))
