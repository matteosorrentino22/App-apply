import importlib
import json
import zipfile
from unittest.mock import patch

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.account_data import build_export
from apps.cv.models import CVDocument
from apps.jobs.models import DailyQuota, Job
from apps.profiles.models import Education, Profile

from .models import ApplicationAnswers, JobApplication

User = get_user_model()

# Sprint 90 (SPEC-DELTA A29–A33): piano Executive, candidature, azioni,
# risposte standard con dati sensibili solo su consenso, CV in background,
# invio manuale, migrazione delle "Candidatura fatta".


def _user(email, plan="executive"):
    return User.objects.create_user(username=email, email=email, password="pw-S90-12345!", plan=plan)


def _job(user, external_id="j1", **fields):
    return Job.objects.create(user=user, source=Job.Source.LINKEDIN, external_id=external_id, title="PM", company="Acme",
                              location="Milan", description="D", apply_url="https://linkedin.com/jobs/view/1", **fields)


ANSWERS = {"work_authorizations": [{"country": "Italy", "status": "yes"}], "visa_sponsorship": "no",
           "expected_salary": "[RAL]", "notice_period": "[PREAVVISO]", "relocation": "maybe"}


class ExecutivePlanTests(APITestCase):
    def test_executive_has_pro_features_and_applications(self):
        executive, pro, free = _user("e90@example.com"), _user("p90@example.com", "pro"), _user("f90@example.com", "free")
        self.assertTrue(executive.has_pro_features and executive.has_applications)
        self.assertTrue(pro.has_pro_features)
        self.assertFalse(pro.has_applications or free.has_pro_features)
        self.client.force_authenticate(executive)
        self.assertEqual(self.client.get("/api/search-limits/").data["max_active"], 5)
        self.assertEqual(self.client.get("/api/accounts/usage/").data["actions"]["cv"]["limit"], 10)

    def test_free_and_pro_are_locked(self):
        for plan in ("free", "pro"):
            user = _user(f"locked-{plan}@example.com", plan)
            self.client.force_authenticate(user)
            job = _job(user)
            for response in (self.client.get("/api/applications/"), self.client.post(f"/api/jobs/{job.pk}/application/"),
                             self.client.get("/api/application-answers/")):
                self.assertEqual((response.status_code, response.data["code"]), (403, "executive_required"))

    def test_downgrade_from_executive_switches_searches_off(self):
        from apps.searches.models import SavedSearch

        user = _user("down90@example.com")
        search = SavedSearch.objects.create(user=user, items=["PM"], country="Italy", cities=["Milan"], is_active=True)
        user.plan = User.Plan.FREE
        user.save()
        search.refresh_from_db()
        self.assertFalse(search.is_active)


class ApplicationFlowTests(APITestCase):
    def setUp(self):
        # Mai la rete nei test: la lettura del link al modulo (Sprint 91) è simulata.
        patcher = patch("apps.applications.services._read_form_link", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = _user("flow90@example.com")
        self.client.force_authenticate(self.user)
        self.job = _job(self.user, apply_type="external")

    def test_create_actions_and_idempotent_swipe(self):
        # Sprint 91: senza link al modulo (lettura dalla pagina LinkedIn
        # fallita) la candidatura è da fare a mano, con le azioni dello
        # Sprint 90 (cover letter facoltativa e invio a mano).
        with patch("apps.applications.services._read_form_link", return_value=None):
            first = self.client.post(f"/api/jobs/{self.job.pk}/application/")
            again = self.client.post(f"/api/jobs/{self.job.pk}/application/")
        self.assertEqual((first.status_code, again.status_code), (201, 200))
        # "Annulla" solo per la candidatura appena creata.
        self.assertEqual((first.data["created"], again.data["created"]), (True, False))
        self.assertEqual((first.data["status"], first.data["manual_reason"]), ("manual_required", "no_form_link"))
        self.assertEqual([a["key"] for a in first.data["actions"]], ["answers", "cv", "cover_letter", "send"])
        self.assertEqual(first.data["pending_actions"], 4)
        self.client.put("/api/application-answers/", ANSWERS, format="json")
        self.client.post(f"/api/jobs/{self.job.pk}/application/cover-letter/skip/")
        data = self.client.get(f"/api/jobs/{self.job.pk}/application/").data
        self.assertEqual(data["pending_actions"], 2)  # CV e invio
        self.assertEqual(JobApplication.objects.count(), 1)

    def test_easy_apply_is_manual_and_remove_keeps_the_job(self):
        easy = _job(self.user, "j2", apply_type="easy_apply")
        data = self.client.post(f"/api/jobs/{easy.pk}/application/").data
        self.assertEqual((data["status"], data["manual_reason"]), ("manual_required", "easy_apply"))
        self.assertEqual(self.client.delete(f"/api/jobs/{easy.pk}/application/").status_code, 204)
        self.assertTrue(Job.objects.filter(pk=easy.pk).exists())
        self.assertFalse(JobApplication.objects.filter(job=easy).exists())

    def test_submitted_marks_the_job_and_outcomes(self):
        self.client.post(f"/api/jobs/{self.job.pk}/application/")
        self.assertEqual(self.client.patch(f"/api/jobs/{self.job.pk}/application/", {"status": "interview"}, format="json").status_code, 409)
        data = self.client.post(f"/api/jobs/{self.job.pk}/application/submitted/").data
        self.assertEqual(data["status"], "submitted")
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, Job.Status.APPLICATION_DONE)
        self.assertEqual(self.client.patch(f"/api/jobs/{self.job.pk}/application/", {"status": "interview"}, format="json").data["status"], "interview")

    def test_manual_mark_and_undo_from_the_detail(self):
        self.client.post(f"/api/jobs/{self.job.pk}/mark-application-done/")
        application = JobApplication.objects.get(job=self.job)
        self.assertEqual((application.status, application.origin), ("submitted", "manual_mark"))
        self.client.post(f"/api/jobs/{self.job.pk}/undo-application-done/")
        self.assertFalse(JobApplication.objects.filter(job=self.job).exists())


class AnswersTests(APITestCase):
    def setUp(self):
        self.user = _user("answers90@example.com")
        self.client.force_authenticate(self.user)

    def test_sensitive_data_only_with_consent_and_deleted_on_revoke(self):
        without = self.client.put("/api/application-answers/", {**ANSWERS, "protected_category": "yes", "eeo_gender": "X"}, format="json")
        self.assertEqual((without.data["protected_category"], without.data["eeo_gender"], without.data["has_sensitive_consent"]), ("", "", False))
        self.assertTrue(without.data["is_complete"])
        withc = self.client.put("/api/application-answers/", {"sensitive_consent": True, "protected_category": "yes"}, format="json")
        self.assertEqual((withc.data["protected_category"], withc.data["has_sensitive_consent"]), ("yes", True))
        revoked = self.client.put("/api/application-answers/", {"sensitive_consent": False}, format="json")
        self.assertEqual((revoked.data["protected_category"], revoked.data["has_sensitive_consent"]), ("", False))

    def test_limits_and_export(self):
        too_many = [{"question": f"Q{i}", "answer": "A"} for i in range(51)]
        self.assertEqual(self.client.put("/api/application-answers/", {"custom_answers": too_many}, format="json").status_code, 400)
        long = self.client.put("/api/application-answers/", {"expected_salary": "x" * 81}, format="json")
        self.assertEqual(long.status_code, 400)
        self.client.put("/api/application-answers/", ANSWERS, format="json")
        job = _job(self.user)
        self.client.post(f"/api/jobs/{job.pk}/application/")
        with zipfile.ZipFile(build_export(self.user)) as archive:
            data = json.loads(archive.read("dati.json"))
        self.assertEqual(data["application_answers"][0]["expected_salary"], "[RAL]")
        self.assertEqual(len(data["job_applications"]), 1)
        self.user.delete()
        self.assertFalse(ApplicationAnswers.objects.exists() or JobApplication.objects.exists())


class BackgroundCvTests(APITestCase):
    def setUp(self):
        self.user = _user("cv90@example.com")
        profile = Profile.objects.create(user=self.user)
        Education.objects.create(profile=profile, institution="Uni", title="Laurea")
        self.client.force_authenticate(self.user)
        self.job = _job(self.user)
        self.client.post(f"/api/jobs/{self.job.pk}/application/")

    def test_quota_reserved_once_and_state_while_queued(self):
        with patch("apps.cv.tasks.generate_cv_in_background.delay") as delay:
            first = self.client.post(f"/api/jobs/{self.job.pk}/application/cv/")
            second = self.client.post(f"/api/jobs/{self.job.pk}/application/cv/")
        self.assertEqual((first.status_code, second.status_code), (202, 409))
        delay.assert_called_once()
        cv_action = next(a for a in first.data["actions"] if a["key"] == "cv")
        self.assertTrue(cv_action["generating"])
        self.assertEqual(DailyQuota.objects.get(user=self.user).manual_cv_count, 1)

    def test_queue_unreachable_refunds_and_clears_the_guard(self):
        with patch("apps.cv.tasks.generate_cv_in_background.delay", side_effect=ConnectionError("redis")):
            response = self.client.post(f"/api/jobs/{self.job.pk}/application/cv/")
        self.assertEqual(response.status_code, 409)
        self.job.refresh_from_db()
        self.assertFalse(self.job.cv_generation_in_progress)
        self.assertEqual(DailyQuota.objects.get(user=self.user).manual_cv_count, 0)

    def test_task_generates_and_failure_refunds(self):
        def fake_generate(job, generation_type, extra_instructions=""):
            return CVDocument.objects.create(job=job, user=job.user, html_source="", generation_type="manual", content_json={}, page_count=1)

        with patch("apps.cv.manual_generation.generate_cv", side_effect=fake_generate):
            self.client.post(f"/api/jobs/{self.job.pk}/application/cv/")
        self.job.refresh_from_db()
        self.assertFalse(self.job.cv_generation_in_progress)
        self.assertEqual(self.job.status, Job.Status.CV_GENERATED)
        other = _job(self.user, "j9")
        self.client.post(f"/api/jobs/{other.pk}/application/")
        with patch("apps.cv.manual_generation.generate_cv", side_effect=RuntimeError("bedrock")):
            self.client.post(f"/api/jobs/{other.pk}/application/cv/")
        other.refresh_from_db()
        self.assertFalse(other.cv_generation_in_progress)
        self.assertEqual(DailyQuota.objects.get(user=self.user).manual_cv_count, 1)  # la seconda è stata restituita


class MigrationTests(APITestCase):
    def test_application_done_jobs_become_submitted(self):
        module = importlib.import_module("apps.applications.migrations.0002_submitted_from_application_done")
        user = _user("mig90@example.com", "pro")
        done_at = timezone.now()
        done = _job(user, "d1", status=Job.Status.APPLICATION_DONE, date_application_done=done_at)
        _job(user, "n1")
        module.create_submitted(django_apps, None)
        module.create_submitted(django_apps, None)  # idempotente
        application = JobApplication.objects.get()
        self.assertEqual((application.job_id, application.status, application.origin, application.submitted_at), (done.pk, "submitted", "manual_mark", done_at))
