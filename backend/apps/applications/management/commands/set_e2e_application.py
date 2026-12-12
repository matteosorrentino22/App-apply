from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.applications.models import JobApplication
from apps.jobs.models import Job

# Sprint 91: porta una candidatura in uno stato dell'agente con dati finti,
# per gli e2e delle schermate (nessun browser, nessuna AI, nessun modulo
# reale). Solo con DEBUG=True. Sprint 92: anche gli stati della ricerca del
# link al modulo (in ricerca, in controllo, trovato, serve il link, a mano
# con account). Sprint 94: invio non confermato.

SUMMARY = [
    {"key": "text:salary", "label": "RAL attesa", "value": "[RAL ATTESA]", "source": "answers", "kind": "fill"},
    {"key": "text:years", "label": "Anni come Product Manager", "value": "6", "source": "profile", "kind": "fill"},
    {"key": "textarea:why", "label": "Perché vuoi lavorare con noi?", "value": "Testo dalla cover letter", "source": "cover_letter", "kind": "fill"},
    {"key": "select:heard", "label": "Come ci hai conosciuto?", "value": "LinkedIn", "source": "chosen", "kind": "select"},
    {"key": "text:address", "label": "Indirizzo (facoltativo)", "value": "", "source": "skipped", "kind": "skip"},
    {"key": "file:resume", "label": "CV", "value": "CV.pdf", "source": "cv", "kind": "upload"},
]
QUESTIONS = [
    {"id": "q1", "label": "Quanti anni di esperienza hai con SAP S/4HANA?", "kind": "number", "options": [], "field_label": "SAP"},
    {"id": "q2", "label": "Sei disponibile a lavorare su turni?", "kind": "yes_no", "options": [], "field_label": "Turni"},
]


FORM_URL = "https://careers.example-ats.example/jobs/1/apply"
POSTING_URL = "https://careers.example-company.example/jobs/1"
LINK_STATES = {
    "link_searching": {"status": "to_complete", "link_state": "searching", "form_url": "", "form_host": "", "form_system": "", "reason": ""},
    "link_checking": {"status": "to_complete", "link_state": "checking", "form_url": FORM_URL, "form_host": "careers.example-ats.example",
                      "form_system": "", "reason": ""},
    "link_found": {"status": "to_complete", "link_state": "done", "form_url": FORM_URL, "form_host": "careers.example-ats.example",
                   "form_system": "Recruitee", "reason": ""},
    "needs_link": {"status": "needs_link", "link_state": "done", "form_url": "", "form_host": "", "form_system": "", "reason": "", "link_kind": "", "careers_url": ""},
    "manual_account": {"status": "manual_required", "link_state": "done", "form_url": FORM_URL, "form_host": "careers.example-ats.example",
                       "form_system": "Workday", "reason": "login_required"},
    # Sprint 93: "Serve il link" con il sito carriere noto e "Da fare a mano"
    # con il link all'annuncio (sito che blocca dopo averlo trovato).
    "needs_link_site": {"status": "needs_link", "link_state": "done", "form_url": "", "form_host": "", "form_system": "", "reason": "",
                        "link_kind": "", "careers_url": "https://careers.example-company.example/jobs"},
    "manual_blocked_posting": {"status": "manual_required", "link_state": "done", "form_url": POSTING_URL,
                               "form_host": "careers.example-company.example", "form_system": "", "reason": "site_blocked",
                               "link_kind": "posting", "careers_url": ""},
    # Sprint 94: invio partito ma non confermato dal sito ("È arrivata l'email
    # di conferma?").
    "manual_unverified": {"status": "manual_required", "link_state": "done", "form_url": FORM_URL,
                          "form_host": "careers.example-ats.example", "form_system": "", "reason": "submit_unverified",
                          "link_kind": "form", "careers_url": ""},
}


class Command(BaseCommand):
    help = "Imposta lo stato dell'agente di una candidatura di test e2e (solo con DEBUG=True)."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("title")
        parser.add_argument("--status", required=True, choices=[
            "queued", "queued_later", "running", "needs_input", "ready_to_submit", "failed",
            "link_searching", "link_checking", "link_found", "needs_link", "manual_account",
            "needs_link_site", "manual_blocked_posting", "manual_unverified",
        ])

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("set_e2e_application è disponibile solo con DEBUG=True.")
        user = User.objects.get(email=options["email"])
        job = Job.objects.get(user=user, title=options["title"])
        job.apply_type = Job.ApplyType.EXTERNAL
        job.save(update_fields=["apply_type"])
        status = options["status"]
        if status in LINK_STATES:
            JobApplication.objects.update_or_create(user=user, job=job, defaults=LINK_STATES[status])
            self.stdout.write(self.style.SUCCESS(f"{options['title']}: {status}"))
            return
        fields = {
            "status": "queued" if status == "queued_later" else status,
            "form_url": "https://boards.greenhouse.io/example/jobs/1",
            "form_host": "boards.greenhouse.io",
            "reason": "error" if status == "failed" else "",
            "run_date": timezone.localdate() + timedelta(days=1 if status == "queued_later" else 0),
            "queued_at": timezone.now(),
            "progress_page": 2 if status in ("running", "ready_to_submit") else 0,
            "summary": SUMMARY if status == "ready_to_submit" else [],
            "pending_questions": QUESTIONS if status == "needs_input" else [],
            "submit_button": {"key": "button:Submit", "label": "Submit"} if status == "ready_to_submit" else {},
        }
        JobApplication.objects.update_or_create(user=user, job=job, defaults=fields)
        self.stdout.write(self.style.SUCCESS(f"{options['title']}: {status}"))
