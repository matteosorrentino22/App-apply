import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from config.settings import _search_limit

from . import services
from .models import SavedSearch

User = get_user_model()

# Sprint 86: massimali delle ricerche configurabili dal `.env`
# (`settings.SEARCH_LIMITS`). Dallo Sprint 87 le chiavi sono quelle delle
# ricerche compatte (A22–A24); i test sui valori dello Sprint 87 sono in
# test_sprint87.py, qui restano lettura delle variabili e override.

BASE = {
    "max_saved": 3, "max_active": 2, "max_role_items": 2, "max_company_items": 3,
    "max_cities_per_search": 2, "whole_country": False, "role_max_results": 10,
    "company_max_results": 20, "daily_scored": 5, "daily_details": 1,
}
CUSTOM = {"free": BASE, "pro": {**BASE, "whole_country": True}}


def _user(email, plan="free"):
    return User.objects.create_user(username=email, email=email, password="pw-S86-12345!", plan=plan)


def _search(user, cities, **fields):
    return SavedSearch.objects.create(user=user, keywords=fields.pop("keywords", "PM"), country="Italy", cities=cities, **fields)


@override_settings(SEARCH_LIMITS=CUSTOM)
class CustomLimitsTests(APITestCase):
    def test_saved_active_and_cities_follow_the_settings(self):
        user = _user("free86@example.com")
        self.client.force_authenticate(user)
        ok = self.client.post("/api/searches/", {"keywords": "A", "country": "Italy", "cities": ["Milan", "Turin"]}, format="json")
        self.assertEqual(ok.status_code, 201)
        three = self.client.post("/api/searches/", {"keywords": "B", "country": "Italy", "cities": ["Milan", "Turin", "Rome"]}, format="json")
        self.assertEqual(three.status_code, 400)
        b, c = _search(user, ["Rome"], keywords="B"), _search(user, ["Rome"], keywords="C")
        self.assertEqual(self.client.post("/api/searches/", {"keywords": "D", "country": "Italy", "cities": ["Rome"]}, format="json").status_code, 400)
        for search in (SavedSearch.objects.get(pk=ok.data["id"]), b):
            self.assertEqual(self.client.post(f"/api/searches/{search.pk}/activate/").status_code, 200)
        self.assertEqual(self.client.post(f"/api/searches/{c.pk}/activate/").status_code, 400)
        limits = self.client.get("/api/search-limits/").data
        self.assertEqual((limits["max_active"], limits["max_cities_per_search"], limits["active"]), (2, 2, 2))

    def test_search_over_the_city_limit_cannot_be_activated(self):
        search = _search(_user("down86@example.com"), ["Milan", "Turin", "Rome"])
        with self.assertRaises(services.PlanLimitExceeded):
            services.activate_search(search)


class SettingParsingTests(TestCase):
    def test_empty_uses_default_and_invalid_values_stop_the_start(self):
        with patch.dict(os.environ, {"SEARCH_X": ""}):
            self.assertEqual(_search_limit("SEARCH_X", 7), 7)
        with patch.dict(os.environ, {"SEARCH_X": " 12 "}):
            self.assertEqual(_search_limit("SEARCH_X", 7), 12)
        for bad in ("0", "-3", "dieci", "2.5"):
            with patch.dict(os.environ, {"SEARCH_X": bad}), self.assertRaises(ImproperlyConfigured):
                _search_limit("SEARCH_X", 7)
