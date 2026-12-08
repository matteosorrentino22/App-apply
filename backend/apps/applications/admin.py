from django.conf import settings
from django.contrib import admin, messages
from django.db.models import Avg, Count, Sum

from .models import ApplicationAnswers, CompanyCareerSite, FormLinkSearch, JobApplication


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    # Sprint 91: motivo, sito del modulo, passi e costo AI dell'agente.
    list_display = ("job", "user", "status", "reason", "link_state", "form_system", "form_host", "run_date", "steps", "ai_cost", "submitted_at", "updated_at")
    list_filter = ("status", "reason", "origin", "link_state")
    raw_id_fields = ("job", "user")
    readonly_fields = ("queued_at", "dispatched_at", "started_at", "finished_at", "runs", "steps", "ai_cost", "error", "link_requested_at")


@admin.register(ApplicationAnswers)
class ApplicationAnswersAdmin(admin.ModelAdmin):
    # Nessun dato sensibile nell'elenco.
    list_display = ("user", "updated_at", "has_sensitive_consent")
    raw_id_fields = ("user",)

    @admin.display(description="Consenso dati sensibili", boolean=True)
    def has_sensitive_consent(self, obj):
        return obj.sensitive_consent_at is not None


def _apify_message(request):
    """Credito Apify del mese (piano condiviso con le raccolte), con avviso
    oltre APIFY_WARN_PERCENT."""
    from .link_finder import apify_credit

    credit = apify_credit()
    if credit is None:
        messages.info(request, "Credito Apify: non disponibile (chiave mancante o API non raggiungibile).")
        return
    text = f"Credito Apify del mese: {credit['used']:.2f} $ su {credit['limit']:.2f} $ ({credit['percent']:.0f} %)."
    if credit["limit"] and credit["percent"] >= settings.APIFY_WARN_PERCENT:
        stop = settings.LINK_APIFY_STOP_PERCENT
        messages.warning(request, f"{text} Oltre l'{settings.APIFY_WARN_PERCENT} %: dal {stop} % la ricerca del link non usa più Google (le raccolte hanno la precedenza).")
    else:
        messages.info(request, text)


@admin.register(CompanyCareerSite)
class CompanyCareerSiteAdmin(admin.ModelAdmin):
    # Sprint 92 (A35): cache per azienda; le voci "fisse" sono la lista dei
    # grandi portali carriere, modificabile qui senza rilascio.
    list_display = ("company", "careers_url", "ats", "ats_url", "fixed", "source", "checked_at")
    list_filter = ("fixed", "source", "ats")
    search_fields = ("company", "company_key", "careers_url", "ats_url")
    readonly_fields = ("updated_at",)
    fields = ("company", "company_key", "careers_url", "ats", "ats_url", "fixed", "source", "checked_at", "updated_at")

    def get_changeform_initial_data(self, request):
        return {"fixed": True, "source": CompanyCareerSite.Source.FIXED}

    def changelist_view(self, request, extra_context=None):
        _apify_message(request)
        return super().changelist_view(request, extra_context)


@admin.register(FormLinkSearch)
class FormLinkSearchAdmin(admin.ModelAdmin):
    # Sprint 92: misura di ogni ricerca del link; in cima il riepilogo con le
    # percentuali e il credito Apify.
    list_display = ("created_at", "company", "outcome", "strategy", "careers_from", "confidence", "system", "steps", "seconds",
                    "google_queries", "apify_cost", "ai_cost", "certificate")
    list_filter = ("outcome", "strategy", "careers_from", "confidence", "system", "certificate")
    search_fields = ("company", "form_host", "note")
    raw_id_fields = ("application",)
    readonly_fields = [f.name for f in FormLinkSearch._meta.fields]

    def has_add_permission(self, request):
        return False

    def changelist_view(self, request, extra_context=None):
        _apify_message(request)
        rows = FormLinkSearch.objects.all()
        total = rows.count()
        if total:
            outcomes = dict(rows.values_list("outcome").annotate(n=Count("id")))
            found = sum(outcomes.get(k, 0) for k in ("form", "posting", "account", "captcha", "blocked", "unreadable"))
            pct = lambda n: f"{100 * n / total:.0f} %"  # noqa: E731
            labels = dict(FormLinkSearch.Outcome.choices)
            parts = [f"{labels[k]} {pct(outcomes.get(k, 0))}" for k in ("form", "posting", "account", "captcha", "blocked", "unreadable", "not_found", "error")]
            # Sprint 93: siti con la catena del certificato incompleta.
            certificates = dict(rows.exclude(certificate="").values_list("certificate").annotate(n=Count("id")))
            strategies = dict(rows.exclude(strategy="").values_list("strategy").annotate(n=Count("id")))
            averages = rows.aggregate(seconds=Avg("seconds"), steps=Avg("steps"), apify=Sum("apify_cost"), ai=Sum("ai_cost"))
            messages.info(
                request,
                f"Ricerche: {total} · link trovati {pct(found)} · automatiche {pct(outcomes.get('form', 0))} · "
                + " · ".join(parts)
                + f" · per strategia: {', '.join(f'{k} {v}' for k, v in strategies.items()) or '—'}"
                + f" · certificati: {', '.join(f'{k} {v}' for k, v in certificates.items()) or '—'}"
                + f" · media {averages['seconds'] or 0:.0f} s e {averages['steps'] or 0:.1f} passi"
                + f" · costo totale Apify {averages['apify'] or 0:.3f} $, Bedrock {averages['ai'] or 0:.3f} $",
            )
        return super().changelist_view(request, extra_context)
