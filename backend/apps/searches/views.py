import requests
from django.utils.translation import gettext as _
from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import services, wish as wish_service
from .geo import search_cities
from .models import JobWish, SavedSearch
from .serializers import JobWishSerializer, SavedSearchSerializer


class SavedSearchViewSet(viewsets.ModelViewSet):
    serializer_class = SavedSearchSerializer

    def get_queryset(self):
        # Le ricerche nascoste del lavoro dei desideri non si vedono e non si
        # modificano da qui (Sprint 84).
        return SavedSearch.objects.filter(user=self.request.user, is_wish=False)

    def perform_create(self, serializer):
        try:
            services.check_can_create(self.request.user)
        except services.PlanLimitExceeded as exc:
            raise ValidationError({"detail": str(exc)})
        serializer.save(user=self.request.user)

    def update(self, request, *args, **kwargs):
        self._deactivated_previous = None
        try:
            with transaction.atomic():
                response = super().update(request, *args, **kwargs)
        except services.PlanLimitExceeded as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if self._deactivated_previous is not None:
            response.data["deactivated_previous"] = self.get_serializer(self._deactivated_previous).data
        return response

    def perform_update(self, serializer):
        # Una ricerca in uso resta entro i limiti del piano anche dopo una
        # modifica (tipo, elementi, città): stesso controllo dell'attivazione.
        search = serializer.save()
        if search.is_active:
            services.check_search_fits_plan(search)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        search = self.get_object()
        try:
            deactivated = services.activate_search(search)
        except services.PlanLimitExceeded as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        data = self.get_serializer(search).data
        if deactivated is not None:
            data["deactivated_previous"] = self.get_serializer(deactivated).data
        return Response(data)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        search = self.get_object()
        services.deactivate_search(search)
        return Response(self.get_serializer(search).data)


@api_view(["GET"])
def search_limits(request):
    """Ricerche attive e massimali (Sprint 87): "n di 5 attive", limiti di
    elementi e città, tetti di job. Tutti i valori vengono dal `.env`."""
    return Response(services.limits_payload(request.user))


def _wish_payload(wish):
    if wish is None:
        return {"exists": False, "description": "", "country": "", "cities": [], "is_active": False,
                "changes_left_today": wish_service.MAX_WISH_CHANGES_PER_DAY}
    return {
        "exists": True,
        "description": wish.description,
        "country": wish.country,
        "cities": wish.cities,
        "is_active": wish.is_active,
        "changes_left_today": wish_service.changes_left_today(wish),
    }


@api_view(["GET", "PUT"])
def job_wish(request):
    """Lavoro dei desideri (Sprint 84, A19), solo Pro in scrittura. La
    risposta non contiene mai le keyword ricavate dall'AI."""
    if request.method == "GET":
        return Response(_wish_payload(JobWish.objects.filter(user=request.user).first()))
    serializer = JobWishSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    try:
        cities = [c.strip() for c in data["cities"] if c.strip()]
        wish = wish_service.save_wish(request.user, data["description"], data["country"], cities, data["is_active"])
    except (wish_service.WishError, services.PlanLimitExceeded) as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        return Response(
            {"detail": _("Non siamo riusciti a ricavare la ricerca dalla descrizione: riprova più tardi.")},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response(_wish_payload(wish))


@api_view(["GET"])
def city_autocomplete(request):
    """Proxy verso Nominatim (OpenStreetMap) per l'autocomplete città/paese
    delle ricerche salvate: il frontend non chiama mai Nominatim
    direttamente, per rispettare lo User-Agent richiesto dai suoi ToS senza
    esporlo lato client."""
    query = request.query_params.get("q", "")
    # Sprint 84: città solo del paese scelto (codice ISO, facoltativo).
    country_code = request.query_params.get("country_code", "")
    try:
        results = search_cities(query, country_code=country_code)
    except requests.RequestException:
        return Response([], status=status.HTTP_200_OK)
    return Response(results)
