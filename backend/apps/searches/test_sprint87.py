import datetime
import importlib
from unittest.mock import MagicMock, patch

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.jobs import screening
from apps.jobs.collection import collect_jobs_for_user
from apps.jobs.models import DailyQuota, Job, JobFilterPreset, RunLog
from apps.jobs.scoring import score_job
from apps.jobs.sources import apify_linkedin
from apps.jobs.sources.apify_linkedin import ApifyLinkedInSource
from apps.jobs.tasks import (
    collection_window_hours,
    run_automatic_collection_for_user,
    run_manual_collection_for_user,
)
from apps.profiles.models import Experience, Profile

from .models import JobWish, SavedSearch

User = get_user_model()

# Sprint 87 (SPEC-DELTA A21–A27): ricerche compatte, una chiamata alla fonte
# per ricerca con tetto di job, screening senza AI con tetto giornaliero,
# scoring in due tempi, weekend, migrazione delle ricerche e novità.

merge_module = importlib.import_module("apps.searches.migrations.0006_merge_compact_searches")


def _user(email, plan="free"):
    return User.objects.create_user(username=email, email=email, password="pw-S87-12345!", plan=plan)


def _search(user, items, **fields):
    return SavedSearch.objects.create(
        user=user, items=items, country=fields.pop("country", "Italy"), cities=fields.pop("cities", ["Milan"]), **fields
    )


def _offer(external_id, **fields):
    offer = {
        "external_id": external_id, "title": f"Project Manager {external_id}", "company": "Acme",
        "location": "Milan", "description": "Descrizione", "apply_url": "https://x", "published_at": None,
    }
    offer.update(fields)
    return offer


def _source(groups):
    return MagicMock(fetch_groups=MagicMock(return_value=groups))


class CompactSearchApiTests(APITestCase):
    def test_pro_role_search_with_ordered_items_name_and_whole_country(self):
        self.client.force_authenticate(_user("pro87@example.com", "pro"))
        body = {"name": "Prodotto", "items": ["Product Manager", "Product Owner", " product manager "],
                "country": "Italy", "whole_country": True, "cities": ["Milan"]}
        response = self.client.post("/api/searches/", body, format="json")
        self.assertEqual(response.status_code, 201)
        data = response.data
        self.assertEqual((data["items"], data["label"], data["cities"], data["whole_country"]),
                         (["Product Manager", "Product Owner"], "Prodotto", [], True))
        self.assertEqual(data["max_results"], 100)
        six = self.client.post("/api/searches/", {"items": [f"R{i}" for i in range(6)], "country": "Italy", "cities": ["Milan"]}, format="json")
        self.assertEqual(six.status_code, 400)
        company = self.client.post(
            "/api/searches/",
            {"search_type": "company", "items": [f"C{i}" for i in range(20)], "country": "Italy", "cities": ["Milan"]},
            format="json",
        )
        self.assertEqual((company.status_code, company.data["max_results"], company.data["label"]), (201, 150, "C0"))

    def test_free_limits_no_whole_country_and_one_search(self):
        self.client.force_authenticate(_user("free87@example.com"))
        whole = self.client.post("/api/searches/", {"items": ["PM"], "country": "Italy", "whole_country": True}, format="json")
        self.assertEqual(whole.status_code, 400)
        two_roles = self.client.post("/api/searches/", {"items": ["PM", "PO"], "country": "Italy", "cities": ["Milan"]}, format="json")
        self.assertEqual(two_roles.status_code, 400)
        ok = self.client.post(
            "/api/searches/",
            {"search_type": "company", "items": ["A", "B", "C", "D", "E"], "country": "Italy", "cities": ["Milan"]},
            format="json",
        )
        self.assertEqual((ok.status_code, ok.data["max_results"]), (201, 50))
        limits = self.client.get("/api/search-limits/").data
        self.assertEqual((limits["saved"], limits["max_saved"], limits["max_active"], limits["whole_country"]), (1, 1, 1, False))
        self.assertEqual((limits["pro_max_active"], limits["pro_daily_scored"], limits["daily_scored"]), (5, 150, 30))


class SourcePayloadTests(TestCase):
    def setUp(self):
        self.pro = _user("payload87@example.com", "pro")
        self.source = ApifyLinkedInSource()

    def _payloads(self, search, hours=24):
        with patch.object(self.source, "_post_with_retry", return_value=MagicMock(json=lambda: [])) as post:
            self.source.fetch_groups([search], hours)
        return [call.args[0] for call in post.call_args_list]

    def test_one_call_with_all_items_and_locations(self):
        search = _search(self.pro, ["Product Manager", "Product Owner"], cities=["Milan", "Turin"], work_mode="remote")
        [payload] = self._payloads(search)
        self.assertEqual(payload["keyword"], ["Product Manager", "Product Owner"])
        self.assertEqual(payload["locations"], ["Milan, Italy", "Turin, Italy"])
        self.assertEqual((payload["distance"], payload["workType"], payload["maxItems"]), ("25", ["remote"], 100))

    def test_whole_country_company_and_wish_caps(self):
        whole = _search(self.pro, ["PM"], cities=[], whole_country=True)
        [payload] = self._payloads(whole)
        self.assertEqual(payload["locations"], ["Italy"])
        self.assertNotIn("distance", payload)
        company = _search(self.pro, ["Acme", "Beta"], search_type="company")
        [payload] = self._payloads(company)
        self.assertEqual((payload["keyword"], payload["companyInclude"], payload["maxItems"]), (["jobs", "hiring"], ["Acme", "Beta"], 150))
        wish = _search(self.pro, ["Hidden"], is_wish=True)
        [payload] = self._payloads(wish)
        self.assertEqual(payload["maxItems"], 30)

    def test_monday_window_and_fallback_strategies(self):
        search = _search(self.pro, ["A", "B", "C"], cities=["Milan", "Turin"])
        [payload] = self._payloads(search, hours=72)
        self.assertEqual(payload["publishedAt"], "r259200")
        # Se la fonte non rispetta l'ordine: una chiamata per elemento, tetto diviso (34/33/33).
        with patch.object(apify_linkedin, "ITEMS_STRATEGY", "per_item"):
            payloads = self._payloads(search)
        self.assertEqual([(p["keyword"], p["maxItems"]) for p in payloads], [(["A"], 34), (["B"], 33), (["C"], 33)])
        # Se la lista di località non funziona: una chiamata per località con `location`.
        with patch.object(apify_linkedin, "LOCATIONS_FIELD", "location"):
            payloads = self._payloads(search)
        self.assertEqual([p["location"] for p in payloads], ["Milan, Italy", "Turin, Italy"])

    def test_offers_carry_search_type_and_hide_wish_labels(self):
        wish = _search(self.pro, ["Hidden"], is_wish=True)
        item = {"id": "1", "title": "T", "companyName": "C", "jobUrl": "https://x", "searchString": "Hidden - Milan",
                "experienceLevel": "Internship", "yearsOfExperience": [{"years": "5+"}, {"years": "3+"}]}
        with patch.object(self.source, "_post_with_retry", return_value=MagicMock(json=lambda: [item])):
            [group] = self.source.fetch_groups([wish], 24)
        offer = group["offers"][0]
        self.assertEqual((offer["saved_search_id"], offer["matched_search"], offer["from_wish"]), (wish.pk, "", True))
        self.assertEqual((offer["experience_level"], offer["years_required"]), ("Internship", 5))


class ScreeningRulesTests(TestCase):
    def test_duplicate_key_ignores_gender_tags_case_and_accents(self):
        self.assertEqual(
            screening.duplicate_key("Projektleiter (m/w/d)", "Acme AG"),
            screening.duplicate_key("projektleiter", "ACME  ag"),
        )
        self.assertNotEqual(screening.duplicate_key("Data Analyst", "Acme"), screening.duplicate_key("Data Engineer", "Acme"))

    def test_seniority_thresholds(self):
        discard = screening.seniority_discard
        self.assertTrue(discard({"title": "Marketing Intern"}, 3))
        self.assertFalse(discard({"title": "Marketing Intern"}, 2.5))
        self.assertTrue(discard({"title": "Junior Analyst"}, 8))
        self.assertFalse(discard({"title": "Junior Analyst"}, 7.9))
        self.assertTrue(discard({"title": "Head of Sales"}, 3.9))
        self.assertFalse(discard({"title": "Head of Sales"}, 4))
        self.assertTrue(discard({"title": "Analyst", "experience_level": "Director"}, 2))
        self.assertTrue(discard({"title": "Analyst", "years_required": 10}, 3))
        self.assertFalse(discard({"title": "Analyst", "years_required": 9}, 3))
        self.assertFalse(discard({"title": "Marketing Intern"}, None))

    def test_profile_years_merge_overlaps(self):
        user = _user("years87@example.com")
        profile = Profile.objects.create(user=user)
        d = datetime.date
        Experience.objects.create(profile=profile, company="A", role="PM", start_date=d(2018, 1, 1), end_date=d(2021, 1, 1))
        Experience.objects.create(profile=profile, company="B", role="PM", start_date=d(2020, 1, 1), end_date=d(2022, 1, 1))
        self.assertAlmostEqual(screening.profile_years(profile, today=d(2026, 1, 1)), 4.0, places=1)
        self.assertIsNone(screening.profile_years(Profile.objects.create(user=_user("empty87@example.com"))))


class CollectionScreeningTests(TestCase):
    def setUp(self):
        self.user = _user("screen87@example.com", "pro")
        profile = Profile.objects.create(user=self.user)
        Experience.objects.create(profile=profile, company="A", role="Product Manager",
                                  start_date=datetime.date(2015, 1, 1), end_date=None, technologies=["Jira"])
        self.role = _search(self.user, ["Product Manager"], is_active=True)
        self.company = _search(self.user, ["Acme"], search_type="company", is_active=True)

    def _group(self, search, offers):
        for offer in offers:
            offer.setdefault("saved_search_id", search.pk)
            offer.setdefault("search_type", search.search_type)
        return {"label": "x", "offers": offers, "error": None, "search": search}

    def test_duplicates_seniority_order_and_cap(self):
        role_offers = [
            _offer("r1", title="Senior Product Manager", description="Jira roadmap"),
            _offer("r2", title="Product Manager Intern"),
            _offer("r3", title="Accountant"),
            _offer("r4", title="Senior Product Manager", location="Rome"),  # stesso titolo e azienda di r1
        ]
        company_offers = [_offer("c1", title="Accountant II", company="Acme")]
        groups = [self._group(self.role, role_offers), self._group(self.company, company_offers)]
        limits = {**settings.SEARCH_LIMITS, "pro": {**settings.SEARCH_LIMITS["pro"], "daily_scored": 2}}
        with patch("apps.jobs.collection.get_job_source", return_value=_source(groups)), override_settings(SEARCH_LIMITS=limits):
            result = collect_jobs_for_user(self.user)
        titles = [job.title for job in result.created]
        # Prima l'azienda, poi il pre-punteggio più alto; l'intern scartato, il doppione pure, l'ultimo oltre il tetto.
        self.assertEqual(titles, ["Accountant II", "Senior Product Manager"])
        self.assertEqual((result.discarded_same_title, result.discarded_seniority, result.discarded_over_cap, result.received), (1, 1, 1, 5))

    def test_wish_jobs_have_their_own_cap_and_counts_reach_the_run_log(self):
        wish = _search(self.user, ["Hidden"], is_wish=True, is_active=True)
        wish_offers = [_offer(f"w{i}", from_wish=True) for i in range(40)]
        groups = [self._group(wish, wish_offers)]
        with patch("apps.jobs.collection.get_job_source", return_value=_source(groups)), \
                patch("apps.jobs.scoring.score_job_with_claude", side_effect=RuntimeError("no ai")):
            run_automatic_collection_for_user(self.user)
        self.assertEqual(Job.objects.filter(user=self.user).count(), 30)
        log = RunLog.objects.filter(user=self.user, task_type=RunLog.TaskType.COLLECTION).latest("id")
        self.assertIn("oltre_tetto=10", log.message)
        self.assertIn("token_in=", log.message)


SCORE = {"score_match": [{"label": "a", "reason": "b"}], "score_gaps": [{"label": "c", "reason": "d"}],
         "score_reasoning": "Una riga.", "language_check": {"required": False, "language": "", "international_exception": False},
         "work_mode": "remote"}


class TwoPhaseScoringTests(APITestCase):
    def setUp(self):
        self.user = _user("score87@example.com")
        self.client.force_authenticate(self.user)
        self.job = Job.objects.create(user=self.user, source=Job.Source.LINKEDIN, external_id="j1", title="T", company="C",
                                      location="L", description="x" * 9000, apply_url="https://x")

    def test_low_score_leaves_details_for_the_detail_page(self):
        with patch("apps.jobs.scoring.score_job_with_claude", return_value={**SCORE, "score": 5}):
            score_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual((self.job.score_match, self.job.score_gaps, self.job.score_details_pending), ([], [], True))
        with patch("apps.jobs.score_details.score_details_with_claude", return_value=SCORE) as ai:
            first = self.client.post(f"/api/jobs/{self.job.pk}/score-details/")
            second = self.client.post(f"/api/jobs/{self.job.pk}/score-details/")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["score_match"], SCORE["score_match"])
        self.assertFalse(second.data["score_details_pending"])
        self.assertEqual(ai.call_count, 1)

    def test_high_score_keeps_details_and_prompt_is_trimmed_and_cached(self):
        from apps.jobs import ai_scoring

        captured = {}

        def fake(**kwargs):
            captured.update(kwargs)
            return {**SCORE, "score": 8}

        with patch("apps.jobs.ai_scoring.call_claude_structured", side_effect=fake):
            score_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual((self.job.score_details_pending, len(self.job.score_match)), (False, 1))
        self.assertLess(len(captured["user_content"]), ai_scoring.SCORING_DESCRIPTION_MAX_CHARS + 200)
        self.assertEqual(captured["system"][1]["cache_control"], {"type": "ephemeral"})

    def test_daily_limit_and_ai_failure(self):
        Job.objects.filter(pk=self.job.pk).update(score=4, score_details_pending=True)
        with patch("apps.jobs.score_details.score_details_with_claude", side_effect=RuntimeError("bedrock")):
            failed = self.client.post(f"/api/jobs/{self.job.pk}/score-details/")
        self.assertEqual(failed.status_code, 502)
        self.job.refresh_from_db()
        self.assertTrue(self.job.score_details_pending)
        DailyQuota.objects.filter(user=self.user).update(score_details_count=10)
        limited = self.client.post(f"/api/jobs/{self.job.pk}/score-details/")
        self.assertEqual((limited.status_code, limited.data["code"]), (429, "score_details_limit"))


@override_settings(COLLECTION_WEEKEND_PAUSE=True)
class WeekendTests(APITestCase):
    SATURDAY = datetime.datetime(2026, 12, 5, 12, 0, tzinfo=datetime.timezone.utc)
    MONDAY = datetime.datetime(2026, 12, 7, 9, 0, tzinfo=datetime.timezone.utc)

    def setUp(self):
        self.user = _user("weekend87@example.com", "pro")
        _search(self.user, ["PM"], is_active=True)
        self.client.force_authenticate(self.user)

    def test_no_collection_on_saturday(self):
        with patch("django.utils.timezone.now", return_value=self.SATURDAY), \
                patch("apps.jobs.collection.get_job_source") as source:
            manual = self.client.post("/api/jobs/collect/")
            automatic = run_automatic_collection_for_user(self.user)
            usage = self.client.get("/api/accounts/usage/").data
        self.assertEqual((manual.status_code, manual.data["code"]), (409, "weekend"))
        self.assertEqual(automatic, {"skipped": "weekend"})
        self.assertTrue(usage["actions"]["collection"]["weekend"])
        source.assert_not_called()
        self.assertFalse(DailyQuota.objects.filter(user=self.user, collection_count__gt=0).exists())

    def test_monday_takes_the_last_72_hours(self):
        self.assertEqual(collection_window_hours(self.user, now=self.MONDAY), 72)
        self.assertEqual(collection_window_hours(self.user, now=self.MONDAY + datetime.timedelta(days=1)), 24)


class MigrationMergeTests(TestCase):
    def test_pro_searches_are_merged_and_only_five_stay_active(self):
        pro = _user("merge87@example.com", "pro")
        base = timezone.now()
        made = []
        for i in range(7):
            # Sette paesi diversi: sette ricerche unite, solo cinque restano attive.
            made.append(_search(pro, [f"Role {i}"], country=f"Country {i}", is_active=True))
        roles = [_search(pro, [f"PM {i}"], country="Italy", cities=[f"City {i}"], is_active=True) for i in range(6)]
        companies = [_search(pro, [f"Co {i}"], search_type="company", country="Italy", cities=[f"Town {i}"], is_active=True) for i in range(11)]
        off = _search(pro, ["Spenta"], country="Italy", cities=["Rome"], is_active=False)
        job = Job.objects.create(user=pro, source=Job.Source.LINKEDIN, external_id="m1", title="T", company="C",
                                 location="L", description="", apply_url="https://x", matched_saved_search=roles[3])
        preset = JobFilterPreset.objects.create(user=pro, name="P", search_ids=[str(roles[2].pk), "none"])
        SavedSearch.objects.filter(pk__in=[s.pk for s in made]).update(created_at=base - datetime.timedelta(days=30))

        merge_module.merge_searches(django_apps, None)

        searches = list(SavedSearch.objects.filter(user=pro).order_by("pk"))
        italy_roles = [s for s in searches if s.country == "Italy" and s.search_type == "job_role" and s.items[0].startswith("PM")]
        self.assertEqual([s.items for s in italy_roles], [[f"PM {i}" for i in range(5)], ["PM 5"]])
        self.assertEqual(italy_roles[0].cities, [f"City {i}" for i in range(6)])
        company = next(s for s in searches if s.search_type == "company")
        self.assertEqual((len(company.items), company.whole_country, company.cities), (11, True, []))
        self.assertFalse(SavedSearch.objects.get(pk=off.pk).is_active)
        self.assertEqual(SavedSearch.objects.filter(user=pro, is_active=True).count(), 5)
        # La ricerca unita con 11 aziende e quella con 5 ruoli restano attive (ne contengono di più).
        active = SavedSearch.objects.filter(user=pro, is_active=True)
        self.assertIn(company.pk, active.values_list("pk", flat=True))
        self.assertIn(italy_roles[0].pk, active.values_list("pk", flat=True))
        job.refresh_from_db()
        self.assertEqual(job.matched_saved_search_id, italy_roles[0].pk)
        preset.refresh_from_db()
        self.assertEqual(preset.search_ids, [str(italy_roles[0].pk), "none"])

    def test_free_searches_are_switched_off_and_wish_rows_become_one(self):
        free = _user("mergefree87@example.com")
        a = _search(free, ["A"], is_active=True)
        pro = _user("mergewish87@example.com", "pro")
        _search(pro, ["K1"], is_wish=True, is_active=True)
        _search(pro, ["K2"], is_wish=True, is_active=True)
        merge_module.merge_searches(django_apps, None)
        a.refresh_from_db()
        self.assertFalse(a.is_active)
        self.assertEqual([s.items for s in SavedSearch.objects.filter(user=pro, is_wish=True)], [["K1", "K2"]])


class NewsPopupTests(APITestCase):
    def test_existing_users_see_the_news_until_dismissed_new_users_never(self):
        old = _user("news87@example.com")
        User.objects.filter(pk=old.pk).update(news_dismissed_version=0)
        old.refresh_from_db()
        self.client.force_authenticate(old)
        self.assertEqual(self.client.get("/api/accounts/me/").data["news_version"], 1)
        self.assertEqual(self.client.post("/api/accounts/news/dismiss/").status_code, 200)
        self.assertIsNone(self.client.get("/api/accounts/me/").data["news_version"])
        self.client.force_authenticate(_user("newuser87@example.com"))
        self.assertIsNone(self.client.get("/api/accounts/me/").data["news_version"])


class WishIsExtraTests(APITestCase):
    def test_wish_does_not_count_among_the_five_active(self):
        pro = _user("wishextra87@example.com", "pro")
        for i in range(5):
            _search(pro, [f"S{i}"], is_active=True)
        self.client.force_authenticate(pro)
        with patch("apps.searches.wish.call_claude_structured", return_value={"keywords": ["K"]}):
            response = self.client.put("/api/job-wish/", {"description": "D", "country": "Italy", "cities": ["Milan"], "is_active": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/search-limits/").data["active"], 5)
        self.assertTrue(JobWish.objects.get(user=pro).is_active)
