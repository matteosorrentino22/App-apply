import json
import re
import threading
from datetime import timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.cv.models import CVDocument
from apps.jobs.models import Job
from apps.profiles.models import Education, Experience, Profile

from . import services
from .form_link import extract_form_url
from .models import ApplicationAnswers, JobApplication
from .netguard import is_public_url
from .package import years_of_experience
from .tests import ANSWERS, _job, _user

# Sprint 91 (SPEC-DELTA A32, A34b): agente delle candidature. I test usano
# solo moduli finti serviti in locale (cartella test_forms/) e un'AI
# simulata: **mai** candidature reali.

Status = JobApplication.Status
FORM_URL = "https://boards.example-ats.com/acme/jobs/1"


def _ready_application(user, job=None, form_url=FORM_URL):
    """Candidatura esterna con link al modulo, risposte standard e CV."""
    job = job or _job(user, apply_type="external")
    ApplicationAnswers.objects.update_or_create(user=user, defaults=ANSWERS)
    CVDocument.objects.create(job=job, user=user, html_source="", generation_type="manual", content_json={"summary": "PM"},
                              page_count=1, pdf_file=ContentFile(b"%PDF-1.4 test", name="cv.pdf"))
    return JobApplication.objects.create(user=user, job=job, status=Status.TO_COMPLETE, form_url=form_url, form_host="boards.example-ats.com")


class NetGuardTests(TestCase):
    def test_only_public_http_hosts(self):
        for url in ("http://10.0.0.1/", "http://127.0.0.1/", "http://169.254.169.254/latest/", "http://[::1]/",
                    "http://db:5432/", "http://redis/", "http://localhost/", "ftp://93.184.216.34/",
                    "http://93.184.216.34:6379/", "http://user:pw@93.184.216.34/", "http://192.168.1.10/"):
            self.assertFalse(is_public_url(url), url)
        self.assertTrue(is_public_url("https://93.184.216.34/apply"))


class FormLinkTests(TestCase):
    def test_reads_the_external_apply_link(self):
        page = ('<code id="applyUrl" style="display: none"><!--"https://www.linkedin.com/jobs/view/externalApply/1?url='
                'https%3A%2F%2F93.184.216.34%2Facme%2Fjobs%2F1%3Fsource%3Dlinkedin&amp;urlHash=x"--></code>')
        self.assertEqual(extract_form_url(page), "https://93.184.216.34/acme/jobs/1?source=linkedin")

    def test_rejects_linkedin_private_or_missing_links(self):
        for target in ("https%3A%2F%2Fwww.linkedin.com%2Fjobs%2Fview%2F1", "http%3A%2F%2F10.0.0.1%2Fapply"):
            page = f'<code id="applyUrl"><!--"https://www.linkedin.com/jobs/view/externalApply/1?url={target}"--></code>'
            self.assertIsNone(extract_form_url(page))
        self.assertIsNone(extract_form_url("<html>Easy Apply</html>"))

    def test_creation_reads_the_link_only_for_external_jobs(self):
        user = _user("link91@example.com")
        self.client.force_login(user)
        external, unknown = _job(user, "x1", apply_type="external"), _job(user, "x2")
        with patch("apps.applications.services._read_form_link", return_value=FORM_URL) as read:
            created, _ = services.create_application(user, external)
            other, _ = services.create_application(user, unknown)
        read.assert_called_once()
        self.assertEqual((created.status, created.form_url, created.form_host), (Status.TO_COMPLETE, FORM_URL, "boards.example-ats.com"))
        self.assertEqual((other.status, other.reason), (Status.MANUAL_REQUIRED, "not_external"))

    def test_failed_reading_is_manual_and_retry_reads_again(self):
        user = _user("link91b@example.com")
        job = _job(user, apply_type="external")
        with patch("apps.applications.services._read_form_link", return_value=None):
            application, _ = services.create_application(user, job)
        self.assertEqual((application.status, application.reason), (Status.MANUAL_REQUIRED, "no_form_link"))
        with patch("apps.applications.services._read_form_link", return_value=FORM_URL):
            services.retry(application)
        application.refresh_from_db()
        self.assertEqual((application.status, application.form_url), (Status.TO_COMPLETE, FORM_URL))


class QueueTests(APITestCase):
    def setUp(self):
        self.user = _user("queue91@example.com")
        self.client.force_authenticate(self.user)

    def test_starts_when_answers_and_cv_are_ready(self):
        job = _job(self.user, apply_type="external")
        application = JobApplication.objects.create(user=self.user, job=job, form_url=FORM_URL)
        self.assertFalse(services.maybe_start(application))
        with patch("apps.applications.tasks.run_application.delay") as delay, self.captureOnCommitCallbacks(execute=True):
            self.client.put("/api/application-answers/", ANSWERS, format="json")
            CVDocument.objects.create(job=job, user=self.user, html_source="", generation_type="manual", content_json={}, page_count=1)
        application.refresh_from_db()
        self.assertEqual((application.status, application.run_date), (Status.QUEUED, timezone.localdate()))
        delay.assert_called_once_with(application.pk)
        data = self.client.get(f"/api/jobs/{job.pk}/application/").data
        self.assertEqual(([a["key"] for a in data["actions"]], data["pending_actions"], data["uses_agent"]), (["answers", "cv", "agent"], 0, True))

    @override_settings(APPLY_DAILY_LIMIT=2)
    def test_over_the_daily_limit_waits_for_the_next_days(self):
        today = timezone.localdate()
        with patch("apps.applications.tasks.run_application.delay") as delay, self.captureOnCommitCallbacks(execute=True):
            applications = [services.enqueue(_ready_application(self.user, _job(self.user, f"q{i}", apply_type="external")), first=True) for i in range(5)]
        self.assertEqual([a.run_date for a in applications], [today, today, today + timedelta(days=1), today + timedelta(days=1), today + timedelta(days=2)])
        self.assertEqual(delay.call_count, 2)
        data = self.client.get(f"/api/jobs/{applications[2].job_id}/application/").data
        self.assertEqual((data["status"], data["starts_later"]), ("queued", True))
        # Una ripresa non conta di nuovo nel massimale.
        services.enqueue(applications[0])
        applications[0].refresh_from_db()
        self.assertEqual(applications[0].run_date, today)

    def test_periodic_dispatch_sends_due_and_lost_tasks(self):
        from .tasks import dispatch_queued_applications

        application = _ready_application(self.user)
        JobApplication.objects.filter(pk=application.pk).update(status=Status.QUEUED, run_date=timezone.localdate(),
                                                                 dispatched_at=timezone.now() - timedelta(hours=3))
        later = _ready_application(self.user, _job(self.user, "later", apply_type="external"))
        JobApplication.objects.filter(pk=later.pk).update(status=Status.QUEUED, run_date=timezone.localdate() + timedelta(days=1))
        with patch("apps.applications.tasks.run_application.delay") as delay:
            self.assertEqual(dispatch_queued_applications(), 1)
        delay.assert_called_once_with(application.pk)

    def test_waits_for_free_memory_up_to_24_hours(self):
        from . import tasks

        application = _ready_application(self.user)
        JobApplication.objects.filter(pk=application.pk).update(status=Status.QUEUED, run_date=timezone.localdate(), queued_at=timezone.now())
        with patch.object(tasks, "free_memory_mb", return_value=300), patch.object(tasks.run_application, "apply_async") as again:
            self.assertEqual(tasks.run_application.run(application.pk), "waiting_memory")
            again.assert_called_once()
            application.refresh_from_db()
            self.assertEqual(application.status, Status.QUEUED)
            JobApplication.objects.filter(pk=application.pk).update(queued_at=timezone.now() - timedelta(hours=25))
            self.assertEqual(tasks.run_application.run(application.pk), "server_busy")
        application.refresh_from_db()
        self.assertEqual((application.status, application.reason), (Status.FAILED, "server_busy"))

    def test_interrupted_submit_is_never_clicked_twice(self):
        from . import tasks

        application = _ready_application(self.user)
        confirmed = timezone.now() - timedelta(hours=2)
        JobApplication.objects.filter(pk=application.pk).update(status=Status.SUBMITTING, queued_at=confirmed,
                                                                 started_at=confirmed + timedelta(seconds=30))
        with patch.object(tasks, "free_memory_mb", return_value=4000), \
                patch("apps.applications.browser.FormSession", side_effect=AssertionError("nessuna nuova sessione")):
            self.assertEqual(tasks.run_application.run(application.pk), "unverified")
        application.refresh_from_db()
        self.assertEqual((application.status, application.reason), (Status.MANUAL_REQUIRED, "submit_unverified"))

    def test_questions_send_cancel_retry_endpoints(self):
        application = _ready_application(self.user)
        JobApplication.objects.filter(pk=application.pk).update(
            status=Status.NEEDS_INPUT,
            pending_questions=[{"id": "q1", "label": "Anni con SAP?", "kind": "number", "options": [], "field_label": "SAP"}],
        )
        url = f"/api/jobs/{application.job_id}/application/"
        self.assertEqual(self.client.get(url).data["pending_actions"], 1)
        self.assertEqual(self.client.post(url + "questions/", {"answers": [{"id": "q1", "answer": ""}]}, format="json").status_code, 409)
        with patch("apps.applications.tasks.run_application.delay"):
            data = self.client.post(url + "questions/", {"answers": [{"id": "q1", "answer": "3"}], "save": ["q1"]}, format="json").data
        self.assertEqual(data["status"], "queued")
        application.refresh_from_db()
        self.assertEqual(application.user_answers, [{"question": "Anni con SAP?", "answer": "3"}])
        self.assertIn({"question": "Anni con SAP?", "answer": "3"}, ApplicationAnswers.objects.get(user=self.user).custom_answers)
        # Invio solo da "Pronta da inviare".
        self.assertEqual(self.client.post(url + "send/").status_code, 409)
        JobApplication.objects.filter(pk=application.pk).update(status=Status.READY)
        with patch("apps.applications.tasks.run_application.delay"):
            self.assertEqual(self.client.post(url + "send/").data["status"], "submitting")
        self.assertEqual(self.client.delete(url).status_code, 409)
        JobApplication.objects.filter(pk=application.pk).update(status=Status.READY)
        data = self.client.post(url + "cancel/").data
        self.assertEqual((data["status"], data["manual_reason"]), ("manual_required", "cancelled"))
        JobApplication.objects.filter(pk=application.pk).update(status=Status.FAILED)
        with patch("apps.applications.tasks.run_application.delay"):
            self.assertEqual(self.client.post(url + "retry/").data["status"], "queued")

    def test_years_of_experience_counts_overlaps_once(self):
        from datetime import date

        rows = [SimpleNamespace(start_date=date(2015, 1, 1), end_date=date(2020, 1, 1)),
                SimpleNamespace(start_date=date(2019, 1, 1), end_date=date(2021, 1, 1)),
                SimpleNamespace(start_date=None, end_date=None)]
        self.assertEqual(years_of_experience(rows), 6.0)


# --- Agente con moduli finti in locale ---------------------------------------

FIELD_RE = re.compile(r'^\[(\S+)\] (\w+)(\*?) "([^"]*)"(?: opzioni: (.*?))?(?: \(max \d+ caratteri\))? = "(.*)"$', re.M)
BUTTON_RE = re.compile(r'^\[(\S+)\] (button|link) "([^"]*)"( \(INVIO\))?$', re.M)


class _Block(SimpleNamespace):
    def model_dump(self, exclude_none=False):
        return {k: v for k, v in vars(self).items() if not (exclude_none and v is None)}


class FakeClaude:
    """AI simulata: legge l'ultima pagina ricevuta e decide con regole fisse
    (dati del test, mai dati reali)."""

    VALUES = {"first name": "Maria", "last name": "Rossi", "email": "maria@example.com", "expected salary": "[RAL]",
              "preferred city": "Milano"}

    def __init__(self):
        self.filled = set()
        self.calls = 0
        self.messages = SimpleNamespace(create=self.create)

    @staticmethod
    def _page(messages):
        for message in reversed(messages):
            for block in reversed(message["content"]):
                text = block.get("text") or (block.get("content") if isinstance(block.get("content"), str) else "")
                if text and "<page_content>" in text:
                    return text
        return ""

    def _decide(self, messages):
        page = self._page(messages)
        package = messages[0]["content"][0]["text"]
        if "campo password" in page:
            return [("handoff", {"reason": "login_required"})]
        calls, questions = [], []
        for field_id, kind, star, label, options, value in FIELD_RE.findall(page):
            if label in self.filled or value:
                continue
            lower = label.lower()
            self.filled.add(label)
            if kind == "file":
                calls.append(("upload_file", {"field_id": field_id, "document": "cv"}))
            elif "how did you hear" in lower:
                calls.append(("select_option", {"field_id": field_id, "option": "LinkedIn", "source": "chosen"}))
            elif "relocate" in lower:
                calls.append(("select_option", {"field_id": field_id, "option": "Yes", "source": "answers"}))
            elif "authorized" in lower:
                calls.append(("select_option", {"field_id": field_id, "option": "Yes", "source": "answers"}))
            elif "sap" in lower:
                answer = re.search(r"SAP S/4HANA\?.*?→ Risposta: (\d+)", package)
                if answer:
                    calls.append(("fill_field", {"field_id": field_id, "value": answer.group(1), "source": "user"}))
                else:
                    self.filled.discard(label)
                    questions.append({"field_id": field_id, "question": "Quanti anni con SAP S/4HANA?", "kind": "number"})
            elif star:
                key = next((k for k in self.VALUES if k in lower), None)
                calls.append(("fill_field", {"field_id": field_id, "value": self.VALUES.get(key, "x"), "source": "profile"}))
        if calls:
            return calls
        if questions:
            return [("ask_user", {"questions": questions})]
        buttons = BUTTON_RE.findall(page)
        for button_id, kind, label, submit in buttons:
            if submit:
                return [("ready_to_submit", {"submit_button_id": button_id})]
        for button_id, kind, label, submit in buttons:
            if label.lower() in ("next", "apply for this job"):
                return [("click", {"element_id": button_id})]
        return [("handoff", {"reason": "unsupported"})]

    def create(self, **kwargs):
        self.calls += 1
        if self.calls > 40:
            last = kwargs["messages"][-1]["content"]
            raise AssertionError(f"l'agente gira a vuoto: {str(last)[:1500]}")
        blocks = [_Block(type="tool_use", id=f"t{self.calls}-{i}", name=name, input=args)
                  for i, (name, args) in enumerate(self._decide(kwargs["messages"]))]
        usage = SimpleNamespace(input_tokens=2000, output_tokens=200, cache_read_input_tokens=1000, cache_creation_input_tokens=500)
        return SimpleNamespace(content=blocks, stop_reason="tool_use", usage=usage)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"})
class AgentWithFakeFormsTests(TestCase):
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

    def setUp(self):
        self.user = _user("agent91@example.com")
        self.user.first_name, self.user.last_name = "Maria", "Rossi"
        self.user.save()
        profile = Profile.objects.create(user=self.user, email="maria@example.com")
        Education.objects.create(profile=profile, institution="Uni", title="Laurea")
        Experience.objects.create(profile=profile, company="Uno", role="PM", start_date=timezone.localdate() - timedelta(days=800))

    def _run(self, application, client):
        from . import tasks

        JobApplication.objects.filter(pk=application.pk).update(status=Status.QUEUED, run_date=timezone.localdate(), queued_at=timezone.now())
        with patch("apps.common.ai.bedrock_client", return_value=client), patch.object(tasks, "free_memory_mb", return_value=4000):
            result = tasks.run_application.run(application.pk)
        application.refresh_from_db()
        return result

    def test_fills_two_pages_stops_before_sending_and_sends_after_confirmation(self):
        application = _ready_application(self.user, form_url=f"{self.base}/job.html")
        client = FakeClaude()
        self.assertEqual(self._run(application, client), "ready")
        self.assertEqual(application.status, Status.READY)
        self.assertEqual(application.progress_page, 3)  # annuncio → passo 1 → passo 2
        summary = {row["label"]: row for row in application.summary}
        self.assertEqual(summary["Expected salary *"]["value"], "[RAL]")
        self.assertEqual(summary["Preferred city *"]["value"], "Milano")  # domanda condizionale
        self.assertEqual(summary["How did you hear about us?"]["source"], "chosen")
        self.assertEqual(summary["Address (optional)"]["source"], "skipped")
        self.assertTrue(application.form_screenshot)
        self.assertEqual(application.submit_button["label"], "Submit application")
        self.assertGreater(application.ai_cost, 0)
        self.assertFalse(Job.objects.get(pk=application.job_id).status == Job.Status.APPLICATION_DONE)

        # Conferma dell'utente → il backend ricompila dal piano e preme Invio (senza AI).
        with patch("apps.applications.tasks.run_application.delay"):
            services.confirm_send(application)
        from . import tasks

        with patch("apps.common.ai.bedrock_client", side_effect=AssertionError("niente AI nell'invio")), \
                patch.object(tasks, "free_memory_mb", return_value=4000):
            self.assertEqual(tasks.run_application.run(application.pk), "submitted")
        application.refresh_from_db()
        self.assertEqual(application.status, Status.SUBMITTED)
        self.assertTrue(application.confirmation_screenshot)
        self.assertEqual(Job.objects.get(pk=application.job_id).status, Job.Status.APPLICATION_DONE)

    def test_missing_answer_asks_the_user_and_resumes_from_the_plan(self):
        application = _ready_application(self.user, form_url=f"{self.base}/question.html")
        self.assertEqual(self._run(application, FakeClaude()), "needs_input")
        self.assertEqual(application.status, Status.NEEDS_INPUT)
        self.assertEqual(application.pending_questions[0]["label"], "Quanti anni con SAP S/4HANA?")
        self.assertEqual(len(application.fill_plan), 2)  # nome e CV già compilati
        with patch("apps.applications.tasks.run_application.delay"):
            services.answer_questions(application, [{"id": "q1", "answer": "4"}])
        resumed = FakeClaude()
        self.assertEqual(self._run(application, resumed), "ready")
        self.assertEqual({row["label"]: row["value"] for row in application.summary}["How many years of experience do you have with SAP S/4HANA? *"], "4")

    def test_login_is_handed_off(self):
        application = _ready_application(self.user, form_url=f"{self.base}/login.html")
        self.assertEqual(self._run(application, FakeClaude()), "handoff")
        self.assertEqual((application.status, application.reason), (Status.MANUAL_REQUIRED, "login_required"))

    def test_browser_blocks_private_hosts_and_the_submit_button(self):
        from .agent import Agent
        from .browser import FormSession
        from .package import Package

        with FormSession(f"{self.base}/form.html") as session:
            session.open()
            agent = Agent(session, Package(text=""))
            session.page.evaluate("document.getElementById('step2').classList.remove('hidden')")
            snapshot = agent.refresh()
            submit = next(b for b in snapshot["buttons"] if b["label"] == "Submit application")
            text, outcome, is_error = agent._execute("click", {"element_id": submit["id"]})
            blocked = list(session.blocked)
            submitted = session.page.evaluate("window.__submitted || 0")
        self.assertTrue(is_error and "INVIO" in text and outcome is None)
        self.assertEqual(submitted, 0)
        self.assertIn("10.0.0.1", blocked)
        self.assertIn("redis", blocked)
        self.assertNotIn("Password", json.dumps(snapshot))
