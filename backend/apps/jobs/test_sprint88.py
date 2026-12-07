import datetime
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.searches.models import SavedSearch

from .models import DailyQuota, Job, RunLog

User = get_user_model()

# Sprint 88 (SPEC-DELTA A28): prima raccolta di chi completa l'onboarding nel
# weekend (annunci degli ultimi 7 giorni, una sola volta), stato "in corso"
# nei consumi, testo del weekend.

SATURDAY = datetime.datetime(2026, 12, 5, 12, 0, tzinfo=datetime.timezone.utc)
MONDAY = datetime.datetime(2026, 12, 7, 12, 0, tzinfo=datetime.timezone.utc)


def _offer(external_id):
    return {"external_id": external_id, "title": f"PM {external_id}", "company": "Acme", "location": "Milan",
            "description": "D", "apply_url": "https://x", "published_at": None}


@override_settings(COLLECTION_WEEKEND_PAUSE=True)
class FirstCollectionTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="first88@example.com", email="first88@example.com", password="pw-S88-12345!")
        self.search = SavedSearch.objects.create(user=self.user, items=["PM"], country="Italy", cities=["Milan"], is_active=True)
        self.client.force_authenticate(self.user)

    def _source(self):
        captured = {}

        def fetch_groups(searches, window_hours):
            captured["window"] = window_hours
            offers = [{**_offer(f"e{i}"), "saved_search_id": self.search.pk, "search_type": "job_role"} for i in range(3)]
            return [{"label": "x", "offers": offers, "error": None, "search": self.search}]

        return MagicMock(fetch_groups=fetch_groups), captured

    def test_weekend_onboarding_starts_a_seven_day_collection_once(self):
        source, captured = self._source()
        with patch("django.utils.timezone.now", return_value=SATURDAY), \
                patch("apps.jobs.collection.get_job_source", return_value=source), \
                patch("apps.jobs.scoring.score_job_with_claude", side_effect=RuntimeError("no ai")):
            first = self.client.post("/api/jobs/first-collection/")
            again = self.client.post("/api/jobs/first-collection/")
            usage = self.client.get("/api/accounts/usage/").data
        self.assertEqual(first.data, {"started": True, "reason": None})
        self.assertEqual(again.data["reason"], "already_done")
        self.assertEqual(captured["window"], 24 * 7)
        self.assertEqual(Job.objects.filter(user=self.user).count(), 3)
        log = RunLog.objects.filter(user=self.user, task_type=RunLog.TaskType.COLLECTION).latest("id")
        self.assertTrue(log.message.startswith("prima raccolta: "))
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.first_collection_at)
        self.assertFalse(self.user.collection_in_progress)
        self.assertFalse(usage["actions"]["collection"]["first_running"])

    def test_running_state_while_queued(self):
        with patch("django.utils.timezone.now", return_value=SATURDAY), \
                patch("apps.jobs.tasks.run_first_collection.delay") as delay:
            self.assertTrue(self.client.post("/api/jobs/first-collection/").data["started"])
            usage = self.client.get("/api/accounts/usage/").data
            # La raccolta manuale non parte mentre quella iniziale è in coda
            # (dentro il blocco: il risultato non deve dipendere dal giorno reale).
            self.assertEqual(self.client.post("/api/jobs/collect/").status_code, 409)
        delay.assert_called_once()
        self.assertTrue(usage["actions"]["collection"]["first_running"])

    def test_not_started_on_weekdays_without_searches_or_after_a_collection(self):
        with patch("django.utils.timezone.now", return_value=MONDAY), patch("apps.jobs.tasks.run_first_collection.delay") as delay:
            self.assertEqual(self.client.post("/api/jobs/first-collection/").data["reason"], "weekday")
        with patch("django.utils.timezone.now", return_value=SATURDAY), patch("apps.jobs.tasks.run_first_collection.delay") as delay2:
            DailyQuota.objects.create(user=self.user, date=datetime.date(2026, 12, 1), collection_count=1)
            self.assertEqual(self.client.post("/api/jobs/first-collection/").data["reason"], "already_collected")
            DailyQuota.objects.filter(user=self.user).delete()
            SavedSearch.objects.filter(user=self.user).update(is_active=False)
            self.assertEqual(self.client.post("/api/jobs/first-collection/").data["reason"], "no_searches")
        delay.assert_not_called()
        delay2.assert_not_called()
        self.user.refresh_from_db()
        self.assertIsNone(self.user.first_collection_at)

    def test_failure_refunds_the_quota_and_releases_the_lock(self):
        failing = MagicMock(fetch_groups=MagicMock(return_value=[{"label": "x", "offers": [], "error": RuntimeError("403"), "search": self.search}]))
        with patch("django.utils.timezone.now", return_value=SATURDAY), patch("apps.jobs.collection.get_job_source", return_value=failing):
            self.assertTrue(self.client.post("/api/jobs/first-collection/").data["started"])
        self.user.refresh_from_db()
        self.assertFalse(self.user.collection_in_progress)
        self.assertEqual(DailyQuota.objects.get(user=self.user).collection_count, 0)
        self.assertTrue(RunLog.objects.filter(user=self.user, status=RunLog.Status.FAILURE, message__startswith="prima raccolta:").exists())

    def test_seven_day_window_maps_to_the_source_value(self):
        from apps.jobs.sources.apify_linkedin import ApifyLinkedInSource

        self.assertEqual(ApifyLinkedInSource()._published_at_filter(24 * 7), "r604800")

    def test_weekend_message_of_the_server(self):
        with patch("django.utils.timezone.now", return_value=SATURDAY):
            response = self.client.post("/api/jobs/collect/")
        self.assertEqual(response.status_code, 409)
        self.assertIn("Nel weekend non vengono raccolti job", response.data["detail"])
