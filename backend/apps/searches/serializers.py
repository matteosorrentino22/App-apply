from django.utils.translation import gettext as _
from rest_framework import serializers

from apps.accounts.models import User

from .models import SavedSearch, max_cities_per_search, max_items_per_search, max_results_per_search


def _clean_list(values):
    out = []
    for value in values or []:
        value = (value or "").strip()
        if value and value.casefold() not in {v.casefold() for v in out}:
            out.append(value)
    return out


class SavedSearchSerializer(serializers.ModelSerializer):
    """Sprint 87 (A22): ricerca compatta con nome facoltativo, lista
    di ruoli o aziende (`items`), paese, città oppure tutto il paese (solo
    Pro) e modalità di lavoro (solo Pro). Compatibilità: `keywords` in
    scrittura = una ricerca con un solo elemento, in lettura il primo; `city`
    come nello Sprint 84. `label` è il nome mostrato, `max_results` il tetto
    di job per raccolta."""

    items = serializers.ListField(child=serializers.CharField(max_length=255, allow_blank=True), required=False)
    keywords = serializers.CharField(max_length=255, required=False, write_only=True)
    cities = serializers.ListField(child=serializers.CharField(max_length=255, allow_blank=True), required=False)
    city = serializers.CharField(max_length=255, required=False, write_only=True)

    class Meta:
        model = SavedSearch
        fields = [
            "id", "search_type", "name", "items", "keywords", "country", "cities", "city",
            "whole_country", "work_mode", "is_active", "created_at",
        ]
        read_only_fields = ["id", "is_active", "created_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["city"] = instance.city
        data["keywords"] = instance.keywords
        data["label"] = instance.label
        data["max_results"] = max_results_per_search(instance)
        return data

    def _user(self):
        request = self.context.get("request")
        return getattr(request, "user", None)

    def validate(self, attrs):
        legacy_city = attrs.pop("city", None)
        if "cities" not in attrs and legacy_city is not None:
            attrs["cities"] = [legacy_city]
        legacy_keywords = attrs.pop("keywords", None)
        if "items" not in attrs and legacy_keywords is not None:
            attrs["items"] = [legacy_keywords]
        user = self._user()
        plan = getattr(user, "plan", User.Plan.FREE)
        instance = self.instance
        search_type = attrs.get("search_type", getattr(instance, "search_type", SavedSearch.SearchType.JOB_ROLE))
        whole_country = attrs.get("whole_country", getattr(instance, "whole_country", False))
        if whole_country and plan not in User.PRO_TIER_PLANS:
            raise serializers.ValidationError({"whole_country": [_("Cercare in tutto il paese è incluso nel piano Pro.")]})

        if instance is None and "items" not in attrs:
            raise serializers.ValidationError({"items": [_("Aggiungi almeno un elemento.")]})
        if "items" in attrs or "search_type" in attrs:
            items = _clean_list(attrs["items"] if "items" in attrs else instance.items)
            limit = max_items_per_search(plan, search_type)
            if not items:
                raise serializers.ValidationError({"items": [_("Aggiungi almeno un elemento.")]})
            if len(items) > limit:
                raise serializers.ValidationError(
                    {"items": [_("Con il tuo piano una ricerca può avere al massimo %(max)s elementi.") % {"max": limit}]}
                )
            attrs["items"] = items

        if whole_country:
            attrs["cities"] = []
        else:
            if instance is None and "cities" not in attrs:
                raise serializers.ValidationError({"cities": [_("Scegli almeno una città.")]})
            if "cities" in attrs or "whole_country" in attrs:
                cities = _clean_list(attrs["cities"] if "cities" in attrs else instance.cities)
                limit = max_cities_per_search(plan)
                if not cities:
                    raise serializers.ValidationError({"cities": [_("Scegli almeno una città.")]})
                if len(cities) > limit:
                    raise serializers.ValidationError(
                        {"cities": [_("Con il tuo piano una ricerca può avere al massimo %(max)s città.") % {"max": limit}]}
                    )
                attrs["cities"] = cities
        if "name" in attrs:
            attrs["name"] = attrs["name"].strip()
        if attrs.get("work_mode") and plan not in User.PRO_TIER_PLANS:
            raise serializers.ValidationError({"work_mode": [_("Scegliere remoto, ibrido o in sede è incluso nel piano Pro.")]})
        return attrs


class JobWishSerializer(serializers.Serializer):
    """Lavoro dei desideri (Sprint 84, A19): le keyword ricavate dall'AI non
    escono mai."""

    description = serializers.CharField(max_length=1000, allow_blank=True)
    country = serializers.CharField(max_length=255, allow_blank=True)
    # Numero di città controllato in wish.save_wish (massimale Pro per ricerca).
    cities = serializers.ListField(child=serializers.CharField(max_length=255, allow_blank=True), max_length=50)
    is_active = serializers.BooleanField()
