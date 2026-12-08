import re
import threading
import time
from datetime import timedelta
from decimal import Decimal
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.jobs.models import Job

from . import link_finder, services
from .form_link import is_linkedin_url, valid_form_url
from .link_finder import CareerSite, JobInfo, LinkFinder, LinkResult, force_lang, title_similarity
from .models import CompanyCareerSite, FormLinkSearch, JobApplication, company_key
from .tests import _job, _user

# Sprint 92 (SPEC-DELTA A35): link al modulo dell'azienda. I test usano solo
# un sito carriere finto servito in locale (cartella test_sites/), un Google
# finto e un modello finto: **mai** Google, Apify, LinkedIn o siti reali.

Status = JobApplication.Status
LinkState = JobApplication.LinkState


class LinkHelpersTests(TestCase):
    def test_user_link_must_be_public_and_not_linkedin(self):
        for url in ("https://www.linkedin.com/jobs/view/123", "https://lnkd.in/abc", "linkedin.com/jobs/view/1"):
            self.assertTrue(is_linkedin_url(url), url)
        self.assertFalse(valid_form_url("http://10.0.0.1/apply"))
        self.assertFalse(valid_form_url("https://www.linkedin.com/jobs/view/1"))
        self.assertTrue(valid_form_url("https://93.184.216.34/jobs/1"))

    def test_force_lang_and_title_similarity(self):
        # Sprint 93: un segmento /es/ da solo non si cambia (spesso è un
        # percorso che non esiste nelle altre lingue): valgono gli hreflang.
        self.assertEqual(force_lang("https://x.example/es/jobs/1", "de"), "https://x.example/es/jobs/1")
        self.assertEqual(force_lang("https://x.example/ja_JP/job/1?lang=ja", "en"), "https://x.example/en_US/job/1?lang=en")
        self.assertEqual(force_lang("https://x.example/fr-ch/job", "de"), "https://x.example/de-ch/job")
        self.assertEqual(force_lang("https://x.example/jobs/1", "de"), "https://x.example/jobs/1")
        self.assertGreater(title_similarity("Senior Product Manager (m/w/d) 80-100%", "Senior Product Manager"), 0.95)
        self.assertLess(title_similarity("Senior Product Manager", "Buchhalter/in (m/w/d)"), 0.5)

    def test_company_key_ignores_legal_form(self):
        self.assertEqual(company_key("Beispiel AG"), company_key("beispiel  ag ®"))
        self.assertEqual(company_key("Beispiel Schweiz AG"), "beispiel")

    @override_settings(APIFY_API_TOKEN="token-finto", LINK_APIFY_STOP_PERCENT=90)
    def test_google_is_skipped_when_the_apify_credit_is_almost_used(self):
        with patch.object(link_finder, "apify_credit", return_value={"used": 4.6, "limit": 5.0, "percent": 92.0}):
            self.assertFalse(link_finder.google_allowed())
        with patch.object(link_finder, "apify_credit", return_value={"used": 1.0, "limit": 5.0, "percent": 20.0}):
            self.assertTrue(link_finder.google_allowed())
        with override_settings(APIFY_API_TOKEN=""):
            self.assertFalse(link_finder.google_allowed())


class LinkFlowTests(APITestCase):
    def setUp(self):
        self.user = _user("link92@example.com")
        self.client.force_authenticate(self.user)
        self.job = _job(self.user, apply_type="external")
        self.url = f"/api/jobs/{self.job.pk}/application/"

    def test_external_application_starts_the_search_in_background(self):
        with patch("apps.applications.tasks.find_form_link.delay") as delay, self.captureOnCommitCallbacks(execute=True):
            data = self.client.post(self.url).data
        application = JobApplication.objects.get(job=self.job)
        delay.assert_called_once_with(application.pk)
        self.assertEqual((data["status"], data["link_state"], data["automatic"]), ("to_complete", "searching", False))
        self.assertEqual([a["key"] for a in data["actions"]], ["form_link", "answers", "cv", "agent"])
        # La ricerca non è un'azione dell'utente.
        self.assertEqual(data["pending_actions"], 2)

    def test_easy_apply_does_not_search(self):
        easy = _job(self.user, "e1", apply_type="easy_apply")
        with patch("apps.applications.tasks.find_form_link.delay") as delay, self.captureOnCommitCallbacks(execute=True):
            data = self.client.post(f"/api/jobs/{easy.pk}/application/").data
        delay.assert_not_called()
        self.assertEqual((data["status"], data["manual_reason"]), ("manual_required", "easy_apply"))

    @override_settings(LINK_SEARCH_ENABLED=False)
    def test_without_the_search_the_link_is_needed(self):
        data = self.client.post(self.url).data
        self.assertEqual((data["status"], data["pending_actions"]), ("needs_link", 1))

    def _needs_link(self):
        application = JobApplication.objects.create(user=self.user, job=self.job, status=Status.NEEDS_LINK, link_state=LinkState.DONE)
        return application

    def test_pasted_link_is_checked_and_linkedin_is_refused(self):
        application = self._needs_link()
        response = self.client.post(self.url + "form-link/", {"url": "https://www.linkedin.com/jobs/view/1"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("LinkedIn", response.data["url"][0])
        self.assertEqual(self.client.post(self.url + "form-link/", {"url": "http://10.0.0.1/x"}, format="json").status_code, 400)
        with patch("apps.applications.tasks.find_form_link.delay") as delay, self.captureOnCommitCallbacks(execute=True):
            data = self.client.post(self.url + "form-link/", {"url": "https://93.184.216.34/jobs/1"}, format="json").data
        delay.assert_called_once_with(application.pk)
        self.assertEqual((data["status"], data["link_state"], data["form_url"]), ("to_complete", "checking", "https://93.184.216.34/jobs/1"))
        # Mentre si controlla il link l'agente non parte.
        self.assertFalse(services.agent_prerequisites_met(JobApplication.objects.get(pk=application.pk)))
        # Un secondo link durante il controllo: 409.
        self.assertEqual(self.client.post(self.url + "form-link/", {"url": "https://93.184.216.34/jobs/2"}, format="json").status_code, 409)

    def test_do_it_by_hand(self):
        self._needs_link()
        data = self.client.post(self.url + "by-hand/").data
        self.assertEqual((data["status"], data["manual_reason"]), ("manual_required", "user_choice"))
        self.assertEqual(self.client.post(self.url + "by-hand/").status_code, 409)

    def test_lost_searches_are_dispatched_again(self):
        from .tasks import dispatch_queued_applications

        application = JobApplication.objects.create(user=self.user, job=self.job, link_state=LinkState.SEARCHING,
                                                     dispatched_at=timezone.now() - timedelta(hours=3))
        with patch("apps.applications.tasks.find_form_link.delay") as delay:
            dispatch_queued_applications()
        delay.assert_called_once_with(application.pk)


class LinkTaskTests(TestCase):
    """Esiti del task con il risultato della ricerca simulato."""

    def setUp(self):
        self.user = _user("task92@example.com")
        self.job = _job(self.user, apply_type="external")
        Job.objects.filter(pk=self.job.pk).update(company="Beispiel AG")
        self.job.refresh_from_db()
        self.application = JobApplication.objects.create(user=self.user, job=self.job, link_state=LinkState.SEARCHING,
                                                          link_requested_at=timezone.now())

    def _run(self, result, site_changes=None):
        from . import tasks

        def fake_find(finder, user_url=""):
            if site_changes:
                for key, value in site_changes.items():
                    setattr(finder.result.site, key, value)
                finder.result.site.changed = True
            result.site = finder.result.site
            return result

        with patch.object(tasks, "free_memory_mb", return_value=4000), patch.object(LinkFinder, "find", fake_find), \
                patch("apps.applications.link_finder.google_allowed", return_value=True), \
                patch.object(tasks, "notify") as notify, patch("apps.applications.tasks.run_application.delay"):
            outcome = tasks.find_form_link.run(self.application.pk)
        self.application.refresh_from_db()
        return outcome, notify

    def test_form_found_without_account_is_automatic_and_cached(self):
        result = LinkResult(outcome="form", url="https://jobs.example-ats.example/beispiel/1/apply", system="Recruitee",
                            strategy="navigation", confidence="alta", steps=6, apify_cost=Decimal("0.009"), ai_cost=Decimal("0.002"))
        outcome, notify = self._run(result, {"careers_url": "https://www.beispiel.example/karriere", "origin": "google"})
        self.assertEqual(outcome, "form")
        notify.assert_not_called()
        self.assertEqual((self.application.status, self.application.link_state, self.application.form_system),
                         (Status.TO_COMPLETE, LinkState.DONE, "Recruitee"))
        self.assertTrue(services.uses_agent(self.application))
        search = FormLinkSearch.objects.get()
        self.assertEqual((search.outcome, search.strategy, search.careers_from, search.steps), ("form", "navigation", "google", 6))
        cached = CompanyCareerSite.objects.get(company_key=company_key("Beispiel AG"))
        self.assertEqual(cached.careers_url, "https://www.beispiel.example/karriere")

    def test_account_is_manual_with_the_direct_link(self):
        outcome, notify = self._run(LinkResult(outcome="account", url="https://x.example/login", system="Workday"))
        self.assertEqual((self.application.status, self.application.reason, self.application.form_url),
                         (Status.MANUAL_REQUIRED, "login_required", "https://x.example/login"))
        notify.assert_called_once_with(self.application, "manual")
        self.assertFalse(services.uses_agent(self.application))

    def test_blocked_site_is_manual(self):
        self._run(LinkResult(outcome="blocked", url="https://careers.example/"))
        self.assertEqual((self.application.status, self.application.reason), (Status.MANUAL_REQUIRED, "site_blocked"))

    def test_not_found_needs_the_link(self):
        outcome, notify = self._run(LinkResult(outcome="not_found"))
        self.assertEqual((self.application.status, self.application.link_state), (Status.NEEDS_LINK, LinkState.DONE))
        notify.assert_called_once_with(self.application, "needs_link")

    def test_user_link_updates_the_cache(self):
        self.application.link_state = LinkState.CHECKING
        self.application.form_url = "https://jobs.smartrecruiters.com/Beispiel/123"
        self.application.save()
        self._run(LinkResult(outcome="form", url="https://jobs.smartrecruiters.com/Beispiel/123/apply", strategy="user"))
        cached = CompanyCareerSite.objects.get(company_key=company_key("Beispiel AG"))
        self.assertEqual((cached.ats, cached.source), ("SmartRecruiters", "user_link"))

    def test_fixed_entries_are_used_and_never_overwritten(self):
        from .tasks import _site_for

        CompanyCareerSite.objects.create(company="Beispiel AG", careers_url="https://fixed.example/jobs", fixed=True,
                                         source=CompanyCareerSite.Source.FIXED, checked_at=timezone.now() - timedelta(days=400))
        entry, site = _site_for(self.job)
        self.assertEqual((site.careers_url, site.origin), ("https://fixed.example/jobs", "fixed"))
        self._run(LinkResult(outcome="not_found"), {"careers_url": "https://other.example/"})
        self.assertEqual(CompanyCareerSite.objects.get().careers_url, "https://fixed.example/jobs")

    @override_settings(LINK_CACHE_DAYS=30)
    def test_cache_expires(self):
        from .tasks import _site_for

        CompanyCareerSite.objects.create(company="Beispiel AG", careers_url="https://old.example/", checked_at=timezone.now() - timedelta(days=31))
        self.assertEqual(_site_for(self.job)[1].careers_url, "")

    def test_waits_for_free_memory(self):
        from . import tasks

        with patch.object(tasks, "free_memory_mb", return_value=300), patch.object(tasks.find_form_link, "apply_async") as again:
            self.assertEqual(tasks.find_form_link.run(self.application.pk), "waiting_memory")
        again.assert_called_once()

    def test_notifications_say_what_to_do(self):
        from apps.notifications import tasks as push

        from . import tasks

        self.user.notifications_enabled = True
        self.user.save()
        self.application.reason = "login_required"
        with patch.object(push, "_send_to_all_subscriptions") as send:
            tasks.notify(self.application, "needs_link")
            tasks.notify(self.application, "manual")
        bodies = [call.args[1]["body"] for call in send.call_args_list]
        self.assertEqual(bodies, ["Serve il link al modulo per la candidatura a Beispiel AG · PM.",
                                  "Candidatura a Beispiel AG da fare a mano: il portale chiede un account."])


# --- Ricerca con il sito carriere finto in locale ------------------------------

class _SiteHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/blocked"):
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"<html><body>Access denied</body></html>")
            return
        if self.path.startswith("/slow"):
            time.sleep(4)
            self.path = self.path[len("/slow"):]
        return super().do_GET()


class FakeModel:
    """Modello simulato: regole fisse sullo schema richiesto."""

    def __init__(self):
        self.calls = []

    def __call__(self, prompt, schema, max_tokens, user_id=None):
        self.calls.append(schema)
        if schema is link_finder.VERIFY_SCHEMA:
            page = prompt.split("PAGINA", 1)[1]
            same = "Senior Product Manager" in page and "Offene Stellen" not in page
            return {"same": "si" if same else "no", "confidence": "alta", "is_posting": same}, Decimal("0.0001")
        if schema is link_finder.PICK_SCHEMA:
            return {"index": 0, "confidence": "alta"}, Decimal("0.0001")
        if schema is link_finder.STEP_SCHEMA:
            match = re.search(r'\[(\w+)\] a "Offene Stellen"', prompt)
            return ({"action": "click", "id": match.group(1)} if match else {"action": "give_up"}), Decimal("0.0001")
        return {"id": None}, Decimal("0.0001")


@override_settings(APPLY_ALLOW_PRIVATE_HOSTS={"127.0.0.1"}, LINK_PAGE_PAUSE_SECONDS=0, LINK_MAX_GOOGLE_QUERIES=3)
class LinkFinderWithFakeSiteTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        handler = partial(_SiteHandler, directory=str(Path(__file__).with_name("test_sites")))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        super().tearDownClass()

    def _find(self, title="Senior Product Manager (m/w/d)", site=None, google=None, user_url=""):
        model = FakeModel()
        searches = []

        def fake_google(queries, country=""):
            searches.extend(queries)
            return (google or (lambda q: []))(queries), Decimal("0.005")

        job = JobInfo(company="Beispiel AG", title=title, location="Zürich, Switzerland", description="Wir suchen und die der das")
        with patch.object(link_finder, "ask_model", model), patch.object(link_finder, "google_search", fake_google):
            result = LinkFinder(job, site=site, google=google is not None).find(user_url=user_url)
        return result, model, searches

    def test_google_careers_site_navigation_and_form(self):
        careers = f"{self.base}/careers.html"

        def google(queries):
            return {q: [{"title": "Karriere", "url": "https://www.linkedin.com/company/x/jobs", "description": ""},
                        {"title": "Karriere Beispiel AG", "url": careers, "description": ""}] for q in queries}

        result, model, searches = self._find(google=google)
        self.assertEqual(result.outcome, "form", result.note)
        self.assertTrue(result.url.endswith("/apply.html"))
        # Sito carriere da Google (l'aggregatore è scartato), nessun ATS,
        # site: senza risultati, poi la navigazione: clic su "Offene Stellen"
        # deciso dal modello e voce col titolo più simile aperta subito.
        self.assertEqual((result.site.careers_url, result.site.origin, result.strategy), (careers, "google", "navigation"))
        self.assertTrue(searches[0].startswith("Beispiel Karriere Jobs"))
        self.assertTrue(any(q.startswith("site:127.0.0.1") for q in searches))
        self.assertLessEqual(len(searches), 3)
        self.assertIn(link_finder.STEP_SCHEMA, model.calls)
        self.assertGreater(result.apify_cost, 0)

    def test_cached_list_page_opens_the_most_similar_title(self):
        site = CareerSite(careers_url=f"{self.base}/careers.html", ats_url=f"{self.base}/jobs.html", origin="cache")
        result, model, searches = self._find(site=site)
        self.assertEqual((result.outcome, result.strategy), ("form", "ats"))
        self.assertNotIn(link_finder.STEP_SCHEMA, model.calls)
        self.assertEqual(searches, [])

    def _from_list(self, title):
        site = CareerSite(careers_url=f"{self.base}/careers.html", ats_url=f"{self.base}/jobs.html", origin="cache")
        same = lambda prompt, schema, max_tokens, user_id=None: (  # noqa: E731
            {"same": "si", "confidence": "alta", "is_posting": True} if schema is link_finder.VERIFY_SCHEMA else {"id": None}, Decimal("0"))
        job = JobInfo(company="Beispiel AG", title=title, location="Zürich", description="und der die")
        with patch.object(link_finder, "ask_model", same):
            return LinkFinder(job, site=site, google=False).find()

    def test_account_visible_captcha_and_invisible_badge(self):
        self.assertEqual(self._from_list("Projektleiter Bau (m/w/d)").outcome, "account")
        self.assertEqual(self._from_list("Data Engineer (m/w/d)").outcome, "captcha")
        # Il badge del reCAPTCHA invisibile non è un captcha: modulo diretto.
        self.assertEqual(self._from_list("Lagerist (m/w/d)").outcome, "form")

    def test_low_confidence_is_not_found(self):
        site = CareerSite(careers_url=f"{self.base}/careers.html", ats_url=f"{self.base}/jobs.html", origin="cache")
        job = JobInfo(company="Beispiel AG", title="Senior Product Manager", location="Zürich", description="und der")
        low = lambda prompt, schema, max_tokens, user_id=None: (  # noqa: E731
            {"same": "si", "confidence": "bassa", "is_posting": True} if schema is link_finder.VERIFY_SCHEMA else {"action": "give_up"}, Decimal("0"))
        with patch.object(link_finder, "ask_model", low):
            self.assertEqual(LinkFinder(job, site=site, google=False).find().outcome, "not_found")

    def test_blocked_site_stops_and_is_reported(self):
        # Sprint 93: un blocco prima dell'annuncio non è "Bloccato" ma
        # "Serve il link"; il motivo tecnico resta nella nota.
        result, model, _ = self._find(site=CareerSite(careers_url=f"{self.base}/blocked/careers", origin="cache"))
        self.assertEqual((result.outcome, result.url), ("not_found", ""))
        self.assertIn("HTTP 403", result.note)

    def test_user_link_goes_from_the_posting_to_the_form(self):
        result, model, searches = self._find(user_url=f"{self.base}/posting.html")
        self.assertEqual((result.outcome, result.strategy), ("form", "user"))
        self.assertTrue(result.url.endswith("/apply.html"))
        self.assertEqual(searches, [])

    @override_settings(LINK_SEARCH_MAX_SECONDS=3)
    def test_time_limit_holds_during_page_loads(self):
        started = time.monotonic()
        result, _, _ = self._find(site=CareerSite(careers_url=f"{self.base}/slow/careers.html", origin="cache"))
        self.assertLess(time.monotonic() - started, 10)
        self.assertIn(result.outcome, ("not_found", "blocked"))

    def test_nothing_is_ever_filled(self):
        site = CareerSite(careers_url=f"{self.base}/careers.html", ats_url=f"{self.base}/jobs.html", origin="cache")
        job = JobInfo(company="Beispiel AG", title="Senior Product Manager", location="Zürich", description="und der")
        with patch.object(link_finder, "ask_model", FakeModel()), \
                patch("apps.applications.browser.FormSession.fill", side_effect=AssertionError("nessun campo compilato")), \
                patch("apps.applications.browser.FormSession.upload", side_effect=AssertionError("nessun file")):
            self.assertEqual(LinkFinder(job, site=site, google=False).find().outcome, "form")


class AtsApiTests(TestCase):
    def test_smartrecruiters_and_workday_postings(self):
        finder = LinkFinder(JobInfo(company="Beispiel", title="Data Engineer", location="Basel", description="and the"))

        class Response:
            def __init__(self, data):
                self.data = data

            def json(self):
                return self.data

        sr = {"content": [{"name": "Data Engineer", "id": "7", "location": {"city": "Basel"}}]}
        with patch.object(link_finder, "http_json", return_value=Response(sr)) as call:
            postings = finder._ats_api("SmartRecruiters", "https://jobs.smartrecruiters.com/Beispiel1/")
        self.assertIn("q=Data%20Engineer", call.call_args.args[0])
        self.assertEqual(postings[0]["url"], "https://jobs.smartrecruiters.com/Beispiel1/7")
        wd = {"jobPostings": [{"title": "Data Engineer", "locationsText": "Basel", "externalPath": "/job/Basel/Data-Engineer_R1"}]}
        with patch.object(link_finder, "http_json", return_value=Response(wd)) as call:
            postings = finder._ats_api("Workday", "https://beispiel.wd3.myworkdayjobs.com/en-US/External")
        self.assertEqual(call.call_args.args[0], "https://beispiel.wd3.myworkdayjobs.com/wday/cxs/beispiel/External/jobs")
        self.assertEqual(postings[0]["url"], "https://beispiel.wd3.myworkdayjobs.com/External/job/Basel/Data-Engineer_R1")
        self.assertIsNone(finder._ats_api("Umantis", "https://recruitingapp-1.umantis.com/Jobs/All"))
