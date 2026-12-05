from django.conf import settings
from django.db import migrations


def _dedupe(values):
    seen, out = set(), []
    for value in values:
        key = (value or "").strip().casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(value.strip())
    return out


def merge_searches(apps, schema_editor):
    """Sprint 87 (SPEC-DELTA A27). Pro: ricerche con stesso tipo, paese e
    modalità unite in una (attive e spente separatamente, così nulla di spento
    si accende); elementi delle ricerche nell'ordine di creazione, oltre il
    massimale per tipo una ricerca in più; città oltre il massimale → tutto il
    paese. Restano attive al massimo `max_active` ricerche unite: prima quelle
    che contengono più ricerche attive, a parità la più vecchia. Il nome resta
    vuoto (si mostra il primo elemento). Free: tutte spente. Le ricerche
    nascoste del lavoro dei desideri diventano una sola per utente. Job e
    filtri salvati che puntavano a una ricerca unita passano a quella che
    resta."""
    SavedSearch = apps.get_model("searches", "SavedSearch")
    Job = apps.get_model("jobs", "Job")
    JobFilterPreset = apps.get_model("jobs", "JobFilterPreset")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    limits = settings.SEARCH_LIMITS

    for user in User.objects.all():
        searches = list(SavedSearch.objects.filter(user=user).order_by("created_at", "pk"))
        if not searches:
            continue
        mapping = {}

        wish_rows = [s for s in searches if s.is_wish]
        if len(wish_rows) > 1:
            keep = wish_rows[0]
            keep.items = _dedupe([item for s in wish_rows for item in s.items])
            keep.save(update_fields=["items"])
            for other in wish_rows[1:]:
                mapping[other.pk] = keep.pk

        normal = [s for s in searches if not s.is_wish]
        if user.plan != "pro":
            SavedSearch.objects.filter(pk__in=[s.pk for s in normal]).update(is_active=False)
        else:
            pro = limits["pro"]
            groups = {}
            for search in normal:
                key = (search.search_type, search.country.strip().casefold(), search.work_mode, search.is_active)
                groups.setdefault(key, []).append(search)
            merged = []  # (ricerca che resta, numero di ricerche attive unite)
            for (search_type, _country, _mode, was_active), members in groups.items():
                max_items = pro["max_company_items"] if search_type == "company" else pro["max_role_items"]
                # Elemento → ricerca di origine (la prima che lo contiene).
                owners = {}
                items = []
                for member in members:
                    for item in member.items:
                        key = item.strip().casefold()
                        if key and key not in owners:
                            owners[key] = member
                            items.append(item.strip())
                cities = _dedupe([city for member in members for city in member.cities])
                whole_country = any(m.whole_country for m in members) or len(cities) > pro["max_cities_per_search"]
                chunks = [items[i:i + max_items] for i in range(0, len(items), max_items)] or [[]]
                used = []
                survivor_of_item = {}
                for chunk in chunks:
                    # Resta la più vecchia ricerca che ha dato un elemento al blocco.
                    candidates = [owners[item.casefold()] for item in chunk] + list(members)
                    survivor = next(m for m in candidates if m.pk not in {u.pk for u in used})
                    used.append(survivor)
                    for item in chunk:
                        survivor_of_item[item.casefold()] = survivor
                    survivor.items = chunk
                    survivor.name = ""
                    survivor.cities = [] if whole_country else cities
                    survivor.whole_country = whole_country
                    survivor.save(update_fields=["items", "name", "cities", "whole_country"])
                    joined = sum(1 for m in members if m.items and survivor_of_item.get(m.items[0].strip().casefold()) is survivor)
                    merged.append((survivor, joined if was_active else 0))
                used_ids = {u.pk for u in used}
                for member in members:
                    if member.pk in used_ids:
                        continue
                    target = survivor_of_item.get(member.items[0].strip().casefold()) if member.items else None
                    mapping[member.pk] = (target or used[0]).pk
            ranked = sorted(merged, key=lambda pair: (-pair[1], pair[0].created_at, pair[0].pk))
            active_ids = {s.pk for s, active_count in ranked if active_count > 0}
            keep_active = [s.pk for s, active_count in ranked if active_count > 0][: pro["max_active"]]
            SavedSearch.objects.filter(pk__in=active_ids - set(keep_active)).update(is_active=False)

        if mapping:
            for old, new in mapping.items():
                Job.objects.filter(matched_saved_search_id=old).update(matched_saved_search_id=new)
            for preset in JobFilterPreset.objects.filter(user=user):
                ids = []
                for value in preset.search_ids or []:
                    mapped = str(mapping.get(int(value), value)) if str(value).isdigit() else value
                    if mapped not in ids:
                        ids.append(mapped)
                if ids != preset.search_ids:
                    preset.search_ids = ids
                    preset.save(update_fields=["search_ids"])
            SavedSearch.objects.filter(pk__in=list(mapping)).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("searches", "0005_compact_searches"),
        ("jobs", "0024_work_mode_and_wish_match"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(merge_searches, migrations.RunPython.noop),
    ]
