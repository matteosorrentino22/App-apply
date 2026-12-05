from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from . import services
from .models import SavedSearch

User = get_user_model()


class SavedSearchPlanLimitsApiTests(APITestCase):
    def setUp(self):
        self.free_user = User.objects.create_user(
            username="free@example.com", email="free@example.com", password="pw-Free-12345!"
        )
        self.pro_user = User.objects.create_user(
            username="pro@example.com",
            email="pro@example.com",
            password="pw-Pro-12345!",
            plan=User.Plan.PRO,
        )

    def _create(self, index=0):
        return self.client.post(
            "/api/searches/",
            {"keywords": "Project Manager", "city": "Roma", "country": "Italia"},
            format="json",
        )

    # Sprint 87 (SPEC-DELTA A22): Free una sola ricerca in tutto; Pro al
    # massimo 5 attive, conteggio per ricerca e non più per tipo (prima Free 10
    # salvate e 1 attiva per tipo con spegnimento automatico, Pro 50 attive).
    def test_free_user_has_a_single_saved_search(self):
        self.client.force_authenticate(self.free_user)
        self.assertEqual(self._create().status_code, status.HTTP_201_CREATED)
        response = self._create(1)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(SavedSearch.objects.filter(user=self.free_user).count(), 1)

    def test_free_second_active_search_is_refused_not_switched(self):
        first = SavedSearch.objects.create(user=self.free_user, keywords="PM", city="Roma", country="Italia", is_active=True)
        second = SavedSearch.objects.create(
            user=self.free_user, keywords="Acme", search_type=SavedSearch.SearchType.COMPANY, city="Roma", country="Italia"
        )
        self.client.force_authenticate(self.free_user)
        response = self.client.post(f"/api/searches/{second.pk}/activate/")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        first.refresh_from_db()
        self.assertTrue(first.is_active)

    def test_pro_user_can_activate_up_to_five_searches_of_any_type(self):
        self.client.force_authenticate(self.pro_user)
        searches = [
            SavedSearch.objects.create(
                user=self.pro_user, keywords=f"S{i}", city="Roma", country="Italia",
                search_type=SavedSearch.SearchType.COMPANY if i % 2 else SavedSearch.SearchType.JOB_ROLE,
            )
            for i in range(6)
        ]
        for search in searches[:5]:
            self.assertEqual(self.client.post(f"/api/searches/{search.pk}/activate/").status_code, 200)
        response = self.client.post(f"/api/searches/{searches[5].pk}/activate/")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("5", response.data["detail"])
        self.assertEqual(SavedSearch.objects.filter(user=self.pro_user, is_active=True).count(), 5)

    def test_downgrade_from_pro_to_free_deactivates_all_searches(self):
        for i in range(15):
            SavedSearch.objects.create(
                user=self.pro_user,
                keywords="PM",
                city="Roma",
                country="Italia",
                is_active=(i < 5),
            )
        self.assertEqual(
            SavedSearch.objects.filter(user=self.pro_user, is_active=True).count(), 5
        )

        self.pro_user.plan = User.Plan.FREE
        self.pro_user.save()

        self.assertEqual(
            SavedSearch.objects.filter(user=self.pro_user, is_active=True).count(), 0
        )

        self.client.force_authenticate(self.pro_user)
        # Con 15 ricerche salvate (oltre la sola ricerca del Free) non se ne creano altre.
        response = self._create(99)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(SavedSearch.objects.filter(user=self.pro_user).count(), 15)

    def test_get_active_searches_returns_only_active_ones(self):
        active = SavedSearch.objects.create(
            user=self.free_user, keywords="PM", city="Roma", country="Italia", is_active=True
        )
        SavedSearch.objects.create(
            user=self.free_user, keywords="PM", city="Roma", country="Italia", is_active=False
        )

        active_searches = services.get_active_searches(self.free_user)
        self.assertEqual(list(active_searches), [active])

    def test_user_can_update_keywords_and_city_country_of_a_saved_search(self):
        self.client.force_authenticate(self.free_user)
        search = SavedSearch.objects.create(
            user=self.free_user, keywords="PM", city="Roma", country="Italia"
        )

        response = self.client.patch(
            f"/api/searches/{search.pk}/",
            {"keywords": "Business Analyst", "city": "Milano", "country": "Italia"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        search.refresh_from_db()
        self.assertEqual(search.keywords, "Business Analyst")
        self.assertEqual(search.city, "Milano")

    def test_user_cannot_update_another_users_saved_search(self):
        self.client.force_authenticate(self.pro_user)
        other_search = SavedSearch.objects.create(
            user=self.free_user, keywords="PM", city="Roma", country="Italia"
        )

        response = self.client.patch(
            f"/api/searches/{other_search.pk}/", {"keywords": "Hacked"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
