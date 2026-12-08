import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { test, expect } from '@playwright/test'
import { findLayoutIssues, openAllSections } from './helpers/layout'

// Regressione dell'impaginazione (Sprint 81). Percorre le pagine principali
// con dati lunghi (azienda e ruolo lunghi, molti punti elenco, date
// compilate) e segnala: pagina più larga dello schermo, elementi che escono
// dalla loro card, controlli sovrapposti, contenuto coperto dalle barre in
// basso. Gira in Chromium a 360/390/1280 px (progetto `chromium`) e in
// WebKit con l'emulazione di iPhone 13 e iPhone SE (progetti `iphone-*`,
// playwright.config.js). Con LAYOUT_SHOTS=<cartella> salva anche gli
// screenshot a pagina intera.

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const BACKEND_DIR = path.resolve(__dirname, '../../backend')
const INVITE_CODE = process.env.E2E_INVITE_CODE || ''
const SHOTS = process.env.LAYOUT_SHOTS
const ENV = {
  ...process.env,
  DJANGO_SECRET_KEY: 'dev-insecure-secret-key',
  DJANGO_DEBUG: 'true',
  DJANGO_ALLOWED_HOSTS: 'localhost,127.0.0.1',
  POSTGRES_HOST: 'localhost',
}
const python = (args, input) => execFileSync('.venv/bin/python', ['manage.py', ...args], { cwd: BACKEND_DIR, env: ENV, input }).toString()

const LONG_DATA = `
import datetime
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from apps.jobs.models import Job
from apps.cv.models import CVDocument, CoverLetterDocument
from apps.profiles.models import Profile, Experience, Education, Skill, Certification, Language
from apps.searches.models import JobWish, SavedSearch
u = get_user_model().objects.get(email="__EMAIL__")
u.first_name = "Maria Alessandra"; u.last_name = "Bianchi-Fontanarossa"; u.plan = "pro"; u.extra_credit = Decimal("7.50")
u.save()
p, _ = Profile.objects.get_or_create(user=u)
p.summary = "Responsabile commerciale con quindici anni di esperienza nello sviluppo di mercati esteri. " * 3
p.city = "Reggio nell'Emilia"; p.country_code = "IT"; p.phone = "+39 333 123 4567"; p.email = "maria.bianchi@example.com"
p.linkedin_url = "https://www.linkedin.com/in/maria-alessandra-bianchi-fontanarossa-1234567890"; p.save()
bullets = [f"Coordinamento di un gruppo internazionale di dodici persone su progetti di trasformazione digitale, punto {i}." for i in range(1, 11)]
for company, roles in [
    ("Società Internazionale di Consulenza Strategica e Trasformazione Digitale S.p.A.", ["Responsabile Senior dello Sviluppo Commerciale Internazionale B2B", "Key Account Manager per i mercati dell'Europa centro-orientale"]),
    ("Esempio Energia", ["Analista"]),
]:
    for i, role in enumerate(roles):
        Experience.objects.create(profile=p, company=company, role=role, location="Castelnuovo di Garfagnana", location_country_code="IT",
            start_date=datetime.date(2015 + i, 3, 1), end_date=None if i == 0 else datetime.date(2020, 12, 31), bullets=bullets, technologies=["Salesforce", "SAP S/4HANA", "Microsoft Power BI"])
Education.objects.create(profile=p, institution="Università degli Studi di Milano-Bicocca, Dipartimento di Economia", title="Laurea magistrale in Economia e Gestione delle Imprese Internazionali", location="Milano", start_date=datetime.date(2008, 9, 1), end_date=datetime.date(2011, 7, 15), notes="Tesi sui mercati emergenti, 110 e lode")
Education.objects.create(profile=p, institution="Liceo", title="Diploma", location="Milano", start_date=datetime.date(2003, 9, 1), end_date=None)
for name in ["Negoziazione", "Gestione di team internazionali e distribuiti", "Analisi dei dati di vendita", "Pianificazione strategica"]:
    Skill.objects.create(profile=p, name=name)
Certification.objects.create(profile=p, name="Project Management Professional (PMP) — Project Management Institute")
Language.objects.create(profile=p, language="en", level="fluent")
Language.objects.create(profile=p, language="de", level="intermediate")
SavedSearch.objects.create(user=u, search_type="job_role", items=["Responsabile sviluppo commerciale internazionale", "Direttore commerciale per l'Europa meridionale", "Business Development Manager", "Key Account Manager Senior", "Responsabile vendite estero"], cities=["Castelnuovo di Garfagnana", "Reggio nell'Emilia", "Montecatini Terme"], country="Italy", work_mode="hybrid", is_active=True)
JobWish.objects.create(user=u, description="Responsabile commerciale internazionale " * 20, country="Italy", cities=["Castelnuovo di Garfagnana", "Reggio nell'Emilia"], is_active=True, keywords=["Keyword"])
Job.objects.filter(user=u, external_id="e2e-1").update(work_mode="hybrid", is_wish_match=True)
job = Job.objects.create(user=u, external_id="layout-long", title="Responsabile Senior dello Sviluppo Commerciale Internazionale per l'Europa", company="Società Internazionale di Consulenza Strategica S.p.A.", location="Castelnuovo di Garfagnana, Toscana", description="Descrizione " * 200, score=7, score_match=[{"label": "Esperienza pluriennale nella gestione di clienti internazionali", "reason": "Quindici anni"}], score_gaps=[{"label": "Conoscenza approfondita del mercato asiatico e della lingua cinese", "reason": "Non presente"}], score_reasoning="Buona corrispondenza complessiva. " * 10, status="cv_generated", origin="collected", work_mode="on_site", is_wish_match=True)
cv = {"summary": p.summary, "qualification": "Responsabile Senior dello Sviluppo Commerciale", "translated_city": "Milano", "content_language": "it", "areas_of_expertise": ["Sviluppo commerciale internazionale", "Negoziazione"],
  "experiences": [{"profile_experience_id": 9001, "company": "Società Internazionale di Consulenza Strategica e Trasformazione Digitale S.p.A.", "role": "Responsabile Senior dello Sviluppo Commerciale Internazionale B2B", "location": "Castelnuovo di Garfagnana", "dates": "2015 - Presente", "technologies": [], "shown": True, "bullets": [{"id": f"b{i}", "text": b, "shown": True} for i, b in enumerate(bullets)]}],
  "educations": [{"institution": "Università degli Studi di Milano-Bicocca", "title": "Laurea magistrale", "location": "Milano", "dates": "2008 - 2011", "notes": ""}], "skills": ["Negoziazione"], "certifications": [], "languages": [{"language": "en", "level": "fluent"}]}
CVDocument.objects.create(job=job, user=u, html_source="", pdf_file=ContentFile(b"%PDF-1.4 test", name="cv.pdf"), generation_type="manual", content_json=cv, page_count=1)
CoverLetterDocument.objects.create(job=job, user=u, html_source="", pdf_file=ContentFile(b"%PDF-1.4 test", name="cl.pdf"), content_json={"content_language": "it", "translated_city": "Milano", "paragraphs": [{"id": f"p{i}", "text": "Gentile responsabile, " * 30} for i in range(1, 4)]}, page_count=1)
print("JOB", job.id)
`

const APPLICATION_DATA = `
from apps.jobs.models import Job
from apps.applications.models import ApplicationAnswers, JobApplication
job = Job.objects.get(pk=__JOB__)
u = job.user
u.plan = "executive"; u.save()
JobApplication.objects.create(user=u, job=job, status="to_complete")
other = Job.objects.filter(user=u, external_id="e2e-2").first()
JobApplication.objects.create(user=u, job=other, status="manual_required")
ApplicationAnswers.objects.create(user=u, work_authorizations=[{"country": "Repubblica Federale di Germania", "status": "needs_permit"}, {"country": "Italia", "status": "yes"}],
  visa_sponsorship="no", expected_salary="Tra 55.000 e 65.000 euro lordi annui più variabile", notice_period="Tre mesi di preavviso contrattuale", relocation="maybe",
  links=["https://www.linkedin.com/in/maria-alessandra-bianchi-fontanarossa-1234567890"], address="Via della Repubblica Federale 123, Castelnuovo di Garfagnana",
  custom_answers=[{"question": "Perché vuoi lavorare con noi? Raccontaci la tua motivazione in breve", "answer": "Motivazione " * 40}])
`

// Sprint 91: stati dell'agente con testi lunghi (nessun browser né AI).
const AGENT_DATA = `
from apps.applications.models import JobApplication
from apps.jobs.models import Job
from django.utils import timezone
job = Job.objects.get(pk=__JOB__)
long = "Valore molto lungo da controllare nell'impaginazione " * 6
summary = [{"key": f"text:f{i}", "label": "Domanda del modulo con un'etichetta lunghissima numero %d" % i, "value": long, "source": src, "kind": "fill"}
           for i, src in enumerate(["answers", "profile", "cv", "cover_letter", "user", "chosen", "skipped"])]
JobApplication.objects.filter(job=job).update(status="ready_to_submit", form_url="https://boards.greenhouse.io/example/jobs/1",
  form_host="boards.greenhouse.io", summary=summary, progress_page=3, run_date=timezone.localdate())
other = Job.objects.filter(user=job.user, external_id="e2e-2").first()
JobApplication.objects.filter(job=other).update(status="needs_input", form_url="https://jobs.lever.co/example/1", form_host="jobs.lever.co",
  pending_questions=[{"id": "q1", "label": "Descrivi un progetto internazionale complesso che hai gestito, con budget e risultati " * 2, "kind": "text", "options": [], "field_label": "Progetto"},
                     {"id": "q2", "label": "Disponibilità a trasferte frequenti in tutta Europa?", "kind": "choice", "options": ["Sempre disponibile", "Solo occasionalmente", "Mai", "Da valutare insieme"], "field_label": "Trasferte"}])
print("OTHER", other.id)
`

let suffix = 0
async function longDataUser(page, request) {
  suffix += 1
  const email = `e2e-layout-${Date.now()}-${suffix}@example.com`
  const password = 'SuperSecret123!'
  await request.post('/api/accounts/register/', {
    data: { email, password, invite_code: INVITE_CODE, accept_privacy: true, accept_terms: true, confirm_age: true },
  })
  python(['seed_e2e_jobs', email])
  const jobId = python(['shell'], LONG_DATA.replace('__EMAIL__', email)).match(/JOB (\d+)/)[1]
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Accedi', exact: true }).click()
  await page.waitForURL(/onboarding|list/)
  return jobId
}

// Chromium: tre larghezze; WebKit: il viewport del dispositivo emulato.
function widthsFor(testInfo) {
  return testInfo.project.name === 'chromium' ? [360, 390, 1280] : [null]
}

async function check(page, testInfo, name, all) {
  await page.waitForTimeout(400)
  const width = page.viewportSize().width
  for (const issue of await findLayoutIssues(page)) all.push(`${name} @${width}: ${issue}`)
  if (SHOTS) {
    const dir = path.resolve(SHOTS)
    mkdirSync(dir, { recursive: true })
    await page.screenshot({ path: `${dir}/${testInfo.project.name}-${name}-${width}.png`, fullPage: true })
  }
}

async function eachWidth(page, testInfo, visit) {
  const all = []
  for (const width of widthsFor(testInfo)) {
    if (width) await page.setViewportSize({ width, height: width < 800 ? 800 : 900 })
    await visit(all)
  }
  expect(all, all.join('\n')).toEqual([])
}

// Lingua dell'account: dopo l'accesso la PWA usa `interface_language` del
// server, non solo quella salvata nel browser (Sprint 92: senza questo il
// giro "in inglese" restava in italiano).
function setAccountLanguage(jobId, lang) {
  python(['shell'], `from apps.jobs.models import Job\nu = Job.objects.get(pk=${jobId}).user\nu.interface_language = "${lang}"\nu.save(update_fields=["interface_language"])\n`)
}

test.describe.configure({ timeout: 240000 })

test('impaginazione: pagine di accesso', async ({ page }, testInfo) => {
  await page.route('**/api/legal/', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), email_enabled: true } })
  })
  await eachWidth(page, testInfo, async (all) => {
    for (const [name, url] of [
      ['login', '/login'],
      ['register', '/register'],
      ['forgot', '/forgot-password'],
      ['reset', '/reset-password?uid=x&token=y'],
      ['privacy', '/privacy'],
    ]) {
      await page.goto(url)
      await page.waitForLoadState('networkidle')
      await check(page, testInfo, name, all)
    }
  })
})

test('impaginazione: Jobs, filtri, raccolta, dettaglio, job manuale', async ({ page, request }, testInfo) => {
  const jobId = await longDataUser(page, request)
  await eachWidth(page, testInfo, async (all) => {
    await page.goto('/list')
    await expect(page.locator('[data-testid="swipe-row"]').first()).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'list', all)
    await page.getByRole('button', { name: /^Filtri/ }).click()
    await expect(page.getByRole('dialog', { name: 'Filtri' })).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'filters', all)
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: 'Raccogli nuovi job' }).first().click()
    await expect(page.getByRole('dialog')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'collect', all)
    await page.keyboard.press('Escape')
    await page.goto('/list?section=imported')
    await page.getByRole('button', { name: 'Aggiungi manualmente' }).first().click()
    await expect(page.getByRole('dialog')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'manual-job', all)
    await page.keyboard.press('Escape')
    await page.goto(`/jobs/${jobId}`)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20000 })
    await openAllSections(page)
    await check(page, testInfo, 'detail', all)
  })
})

test('impaginazione: editor di CV e cover letter', async ({ page, request }, testInfo) => {
  const jobId = await longDataUser(page, request)
  await eachWidth(page, testInfo, async (all) => {
    await page.goto(`/jobs/${jobId}/cv-editor`)
    await expect(page.getByRole('heading', { name: 'Modifica CV', level: 1 })).toBeVisible({ timeout: 20000 })
    await openAllSections(page)
    await check(page, testInfo, 'cv-editor', all)
    await page.goto(`/jobs/${jobId}/cover-letter-editor`)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'cover-editor', all)
  })
})

test('impaginazione: Profilo con tutte le sezioni aperte', async ({ page, request }, testInfo) => {
  await longDataUser(page, request)
  await eachWidth(page, testInfo, async (all) => {
    await page.goto('/profile')
    await expect(page.getByRole('heading', { name: 'Profilo', level: 1 })).toBeVisible({ timeout: 20000 })
    await openAllSections(page)
    await check(page, testInfo, 'profile', all)
    // Con una modifica compare la barra "Salva modifiche" sopra la barra di tab.
    await page.getByLabel('Sommario professionale').first().fill('Modificato')
    await check(page, testInfo, 'profile-dirty', all)
  })
})

test('impaginazione: Impostazioni e sottopagine', async ({ page, request }, testInfo) => {
  await longDataUser(page, request)
  await eachWidth(page, testInfo, async (all) => {
    for (const [name, url] of [
      ['settings', '/settings'],
      ['searches', '/searches'],
      ['limits', '/settings/limits'],
      ['privacy-settings', '/settings/privacy'],
      ['wish', '/searches/wish'],
      ['text-size', '/settings/text-size'],
    ]) {
      await page.goto(url)
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20000 })
      await page.waitForTimeout(500)
      await check(page, testInfo, name, all)
    }
    await page.goto('/searches')
    await page.getByTestId('new-search').click()
    await expect(page.getByRole('dialog')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'new-search', all)
    await page.keyboard.press('Escape')
  })
})

test('impaginazione: onboarding con esperienza e date', async ({ page, request }, testInfo) => {
  await longDataUser(page, request)
  await eachWidth(page, testInfo, async (all) => {
    await page.goto('/onboarding')
    await expect(page.getByLabel('Nome', { exact: true })).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'onboarding1', all)
    await page.getByRole('button', { name: 'Avanti' }).click()
    await expect(page.getByRole('heading', { name: 'Il tuo profilo' })).toBeVisible({ timeout: 20000 })
    await page.getByRole('button', { name: 'Aggiungi azienda' }).click()
    await page.getByLabel('Azienda').last().fill('Società Internazionale di Consulenza Strategica S.p.A.')
    await page.getByLabel('Ruolo', { exact: true }).last().fill('Responsabile Senior dello Sviluppo Commerciale')
    await page.getByLabel('Data inizio').last().fill('2020-03-01')
    await page.getByLabel('Data fine').last().fill('2024-06-30')
    await check(page, testInfo, 'onboarding2', all)
  })
})

// Sprint 90: sezione Candidature (Executive) con dati lunghi: lista,
// candidatura con le azioni, pacchetto per l'invio, risposte standard, anche
// con il testo Grande; barra a 5 voci senza voci che escono.
test('impaginazione: Candidature', async ({ page, request }, testInfo) => {
  const jobId = await longDataUser(page, request)
  python(['shell'], APPLICATION_DATA.replace('__JOB__', jobId))
  const visit = async (all, prefix) => {
    await page.goto('/applications')
    await expect(page.getByTestId('application-card').first()).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}applications`, all)
    await page.goto(`/applications/${jobId}`)
    await expect(page.getByTestId('action-send')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}application`, all)
    await page.getByRole('button', { name: 'Prepara l’invio' }).click()
    await expect(page.getByTestId('application-package').getByText('RAL attesa')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}application-package`, all)
    await page.keyboard.press('Escape')
    await page.goto('/applications/answers')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}answers`, all)
  }
  await eachWidth(page, testInfo, (all) => visit(all, ''))
  await page.evaluate(() => window.localStorage.setItem('appapply.textSize', 'large'))
  const all = []
  for (const width of testInfo.project.name === 'chromium' ? [360] : [null]) {
    if (width) await page.setViewportSize({ width, height: 800 })
    await visit(all, 'large-')
  }
  expect(all, all.join('\n')).toEqual([])
})

// Sprint 84 (A20): testo "Grande" (zoom 1,2 su tutta l'app) a 360/390 px e
// sugli iPhone emulati: nessuna pagina più larga dello schermo, niente fuori
// dalle card.
test('impaginazione: dimensione del testo Grande', async ({ page, request }, testInfo) => {
  await page.addInitScript(() => window.localStorage.setItem('appapply.textSize', 'large'))
  const jobId = await longDataUser(page, request)
  const all = []
  const widths = testInfo.project.name === 'chromium' ? [360, 390] : [null]
  for (const width of widths) {
    if (width) await page.setViewportSize({ width, height: 800 })
    await page.goto('/list')
    await expect(page.locator('[data-testid="swipe-row"]').first()).toBeVisible({ timeout: 20000 })
    // 1,2; sui telefoni più stretti di 360 px ridotto (larghezza utile ≥ 300 px).
    const zoom = Number(await page.evaluate(() => document.documentElement.style.zoom))
    expect(zoom).toBeGreaterThan(1)
    expect(zoom).toBeLessThanOrEqual(1.2)
    await check(page, testInfo, 'large-list', all)
    await page.getByRole('button', { name: /^Filtri/ }).click()
    await expect(page.getByRole('dialog', { name: 'Filtri' })).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'large-filters', all)
    await page.keyboard.press('Escape')
    await page.goto(`/jobs/${jobId}`)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20000 })
    await openAllSections(page)
    await check(page, testInfo, 'large-detail', all)
    for (const [name, url] of [
      ['large-settings', '/settings'],
      ['large-searches', '/searches'],
      ['large-wish', '/searches/wish'],
      ['large-text-size', '/settings/text-size'],
      ['large-profile', '/profile'],
    ]) {
      await page.goto(url)
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 20000 })
      await page.waitForTimeout(500)
      await check(page, testInfo, name, all)
    }
    await page.goto('/searches')
    await page.getByTestId('new-search').click()
    await expect(page.getByRole('dialog')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, 'large-new-search', all)
    await page.keyboard.press('Escape')
  }
  expect(all, all.join('\n')).toEqual([])
})

// Sprint 91: pronta da inviare, servono risposte e filtri della lista con il
// numero staccato, in italiano e in inglese, anche con il testo Grande.
test('impaginazione: compilazione automatica delle candidature', async ({ page, request }, testInfo) => {
  const jobId = await longDataUser(page, request)
  python(['shell'], APPLICATION_DATA.replace('__JOB__', jobId))
  const otherId = python(['shell'], AGENT_DATA.replace('__JOB__', jobId)).match(/OTHER (\d+)/)[1]
  const visit = async (all, prefix) => {
    await page.goto('/applications')
    await expect(page.getByTestId('application-card').first()).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}agent-list`, all)
    await page.goto(`/applications/${jobId}`)
    await expect(page.getByTestId('application-summary')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}agent-ready`, all)
    await page.goto(`/applications/${otherId}`)
    await expect(page.getByTestId('application-question').first()).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}agent-questions`, all)
  }
  await eachWidth(page, testInfo, (all) => visit(all, ''))
  setAccountLanguage(jobId, 'en')
  await page.evaluate(() => {
    window.localStorage.setItem('appapply.textSize', 'large')
    window.localStorage.setItem('app_apply_lang', 'en')
  })
  const all = []
  for (const width of testInfo.project.name === 'chromium' ? [360] : [null]) {
    if (width) await page.setViewportSize({ width, height: 800 })
    await visit(all, 'large-en-')
  }
  expect(await page.evaluate(() => document.documentElement.lang)).toBe('en')
  expect(all, all.join('\n')).toEqual([])
})

// Sprint 92: link al modulo dell'azienda con testi lunghi (stati finti,
// nessuna ricerca reale): lista con Automatica / Serve il link / Easy Apply,
// Serve il link anche con l'errore del link di LinkedIn, controllo del link,
// modulo trovato con il bollino, Da fare a mano con link diretto e motivo;
// in italiano e in inglese, anche con il testo Grande.
const LINK_DATA = `
from apps.applications.models import ApplicationAnswers, JobApplication
from apps.jobs.models import Job
job = Job.objects.get(pk=__JOB__)
u = job.user
u.plan = "executive"; u.save()
ApplicationAnswers.objects.get_or_create(user=u, defaults=dict(work_authorizations=[{"country": "Italia", "status": "yes"}], visa_sponsorship="no",
  expected_salary="Tra 55.000 e 65.000 euro lordi annui", notice_period="Tre mesi", relocation="maybe"))
company = "Società Internazionale di Consulenza Strategica e Trasformazione Digitale S.p.A."
host = "carriere-e-opportunita-di-lavoro.societa-internazionale-consulenza.example"
url = "https://" + host + "/offerte/responsabile-senior-sviluppo-commerciale/candidatura?lingua=it&fonte=linkedin"
JobApplication.objects.create(user=u, job=job, status="needs_link", link_state="done")
jobs = {j.external_id: j for j in Job.objects.filter(user=u, external_id__in=["e2e-1", "e2e-2", "e2e-3", "e2e-4"])}
Job.objects.filter(pk__in=[j.pk for j in jobs.values()]).update(company=company, apply_type="external")
Job.objects.filter(pk=jobs["e2e-4"].pk).update(apply_type="easy_apply")
found = JobApplication.objects.create(user=u, job=jobs["e2e-1"], status="to_complete", link_state="done", form_url=url, form_host=host, form_system="SAP SuccessFactors Recruiting")
checking = JobApplication.objects.create(user=u, job=jobs["e2e-2"], status="to_complete", link_state="checking", form_url=url, form_host=host)
manual = JobApplication.objects.create(user=u, job=jobs["e2e-3"], status="manual_required", reason="login_required", link_state="done", form_url=url, form_host=host, form_system="Workday")
JobApplication.objects.create(user=u, job=jobs["e2e-4"], status="manual_required", reason="easy_apply")
print("IDS", found.job_id, checking.job_id, manual.job_id)
`

test('impaginazione: link al modulo dell’azienda', async ({ page, request }, testInfo) => {
  const jobId = await longDataUser(page, request)
  const [foundId, checkingId, manualId] = python(['shell'], LINK_DATA.replace('__JOB__', jobId)).match(/IDS (\d+) (\d+) (\d+)/).slice(1)
  const visit = async (all, prefix) => {
    await page.goto('/applications')
    await expect(page.getByTestId('automatic-badge').first()).toBeVisible({ timeout: 20000 })
    // Il motivo resta leggibile anche con il nome dell'azienda lunghissimo.
    for (const hint of [/Easy Apply/, /annuncio non trovato|job not found/, /chiede un account|asks for an account|account/]) {
      const text = page.getByTestId('application-card-hint').filter({ hasText: hint }).first().locator(':scope > span').last()
      expect(await text.evaluate((el) => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1)).toBe(true)
    }
    await check(page, testInfo, `${prefix}link-list`, all)
    await page.goto(`/applications/${jobId}`)
    await expect(page.getByTestId('application-needs-link')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}needs-link`, all)
    await page.getByTestId('form-link-input').fill('https://www.linkedin.com/jobs/view/1234567890/?refId=abcdefghijklmnopqrstuvwxyz')
    await page.getByTestId('application-needs-link').locator('button[type="submit"]').click()
    await expect(page.getByTestId('application-needs-link').getByText(/LinkedIn link|link di LinkedIn/)).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}needs-link-error`, all)
    await page.goto(`/applications/${checkingId}`)
    await expect(page.getByTestId('form-link-checking')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}link-checking`, all)
    await page.goto(`/applications/${foundId}`)
    await expect(page.getByTestId('form-link-found')).toBeVisible({ timeout: 20000 })
    await expect(page.getByTestId('automatic-badge')).toBeVisible()
    await check(page, testInfo, `${prefix}link-found`, all)
    await page.goto(`/applications/${manualId}`)
    await expect(page.getByTestId('open-company-form')).toBeVisible({ timeout: 20000 })
    await expect(page.getByTestId('application-manual-reason')).toBeVisible()
    await check(page, testInfo, `${prefix}manual-direct-link`, all)
  }
  await eachWidth(page, testInfo, (all) => visit(all, ''))
  setAccountLanguage(jobId, 'en')
  await page.evaluate(() => {
    window.localStorage.setItem('appapply.textSize', 'large')
    window.localStorage.setItem('app_apply_lang', 'en')
  })
  const all = []
  for (const width of testInfo.project.name === 'chromium' ? [360] : [null]) {
    if (width) await page.setViewportSize({ width, height: 800 })
    await visit(all, 'large-en-')
  }
  expect(await page.evaluate(() => document.documentElement.lang)).toBe('en')
  expect(all, all.join('\n')).toEqual([])
})

// Sprint 93: pulsante Aggiorna con la riga "Aggiornata alle … · si aggiorna
// da sola", "Serve il link" con il sito dell'azienda (host lunghissimo) e
// "Da fare a mano" con il link all'annuncio di un sito che blocca; in
// italiano e in inglese, anche con il testo Grande.
const FIXES_DATA = `
from apps.applications.models import ApplicationAnswers, JobApplication
from apps.jobs.models import Job
job = Job.objects.get(pk=__JOB__)
u = job.user
u.plan = "executive"; u.save()
ApplicationAnswers.objects.get_or_create(user=u, defaults=dict(work_authorizations=[{"country": "Italia", "status": "yes"}], visa_sponsorship="no",
  expected_salary="Tra 55.000 e 65.000 euro lordi annui", notice_period="Tre mesi", relocation="maybe"))
company = "Società Internazionale di Consulenza Strategica e Trasformazione Digitale S.p.A."
host = "carriere-e-opportunita-di-lavoro.societa-internazionale-consulenza.example"
jobs = {j.external_id: j for j in Job.objects.filter(user=u, external_id__in=["e2e-1", "e2e-2"])}
Job.objects.filter(pk__in=[job.pk] + [j.pk for j in jobs.values()]).update(company=company, apply_type="external")
JobApplication.objects.create(user=u, job=job, status="needs_link", link_state="done", careers_url="https://" + host + "/offerte-di-lavoro/tutte-le-posizioni-aperte")
blocked = JobApplication.objects.create(user=u, job=jobs["e2e-1"], status="manual_required", reason="site_blocked", link_state="done", link_kind="posting",
  form_url="https://" + host + "/offerte/responsabile-senior-sviluppo-commerciale", form_host=host)
JobApplication.objects.create(user=u, job=jobs["e2e-2"], status="to_complete", link_state="searching")
print("IDS", blocked.job_id)
`

test('impaginazione: correzioni delle candidature (Aggiorna, sito dell’azienda)', async ({ page, request }, testInfo) => {
  const jobId = await longDataUser(page, request)
  const [blockedId] = python(['shell'], FIXES_DATA.replace('__JOB__', jobId)).match(/IDS (\d+)/).slice(1)
  const visit = async (all, prefix) => {
    await page.goto('/applications')
    await expect(page.getByTestId('applications-updated')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}list-refresh`, all)
    const refresh = page.getByTestId('applications-refresh')
    // Altezza CSS (44 px): su iPhone la dimensione "Come il telefono" applica
    // uno zoom al documento (nel WebKit emulato 16/17), che riduce il riquadro.
    const height = await refresh.evaluate((el) => parseFloat(getComputedStyle(el).height))
    expect(height).toBeGreaterThanOrEqual(43.5)
    await page.goto(`/applications/${jobId}`)
    await expect(page.getByTestId('careers-site')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}needs-link-site`, all)
    await page.goto(`/applications/${blockedId}`)
    await expect(page.getByTestId('open-company-form')).toBeVisible({ timeout: 20000 })
    await check(page, testInfo, `${prefix}manual-blocked-posting`, all)
  }
  await eachWidth(page, testInfo, (all) => visit(all, ''))
  setAccountLanguage(jobId, 'en')
  await page.evaluate(() => {
    window.localStorage.setItem('appapply.textSize', 'large')
    window.localStorage.setItem('app_apply_lang', 'en')
  })
  const all = []
  for (const width of testInfo.project.name === 'chromium' ? [360] : [null]) {
    if (width) await page.setViewportSize({ width, height: 800 })
    await visit(all, 'large-en-')
  }
  expect(await page.evaluate(() => document.documentElement.lang)).toBe('en')
  expect(all, all.join('\n')).toEqual([])
})
