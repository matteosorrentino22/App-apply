import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { test, expect } from '@playwright/test'

// Sezione Candidature (Sprint 90–91, SPEC-DELTA A29–A34): solo Executive.
// Free e Pro: swipe a destra e "Candidati" aprono l'invito, la sezione è
// bloccata. Executive: swipe a destra con avviso e Annulla, azioni,
// risposte standard con consenso ai dati sensibili, invio a mano, esito.
// Sprint 91: i job di prova non hanno un modulo dell'azienda (apply_type
// vuoto), quindi sono "Da fare a mano"; le schermate dell'agente si provano
// con stati finti (`set_e2e_application`): nessun browser, nessuna AI,
// nessun invio reale.
// Sprint 92: le schermate della ricerca del link al modulo si provano allo
// stesso modo (stati finti, nessuna ricerca Google né sito reale).

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const BACKEND_DIR = path.resolve(__dirname, '../../backend')
const BACKEND_ENV = {
  ...process.env,
  DJANGO_SECRET_KEY: 'dev-insecure-secret-key',
  DJANGO_DEBUG: 'true',
  DJANGO_ALLOWED_HOSTS: 'localhost,127.0.0.1',
  POSTGRES_HOST: 'localhost',
}
const INVITE_CODE = process.env.E2E_INVITE_CODE || ''

function python(args) {
  return execFileSync('.venv/bin/python', ['manage.py', ...args], { cwd: BACKEND_DIR, env: BACKEND_ENV }).toString()
}

let suffix = 0
async function loginSeeded(page, request, baseURL, plan) {
  suffix += 1
  const email = `e2e-apply-${Date.now()}-${suffix}@example.com`
  const password = 'SuperSecret123!'
  await request.post(`${baseURL}/api/accounts/register/`, {
    data: { email, password, invite_code: INVITE_CODE, accept_privacy: true, accept_terms: true, confirm_age: true },
  })
  python(['seed_e2e_jobs', email])
  if (plan) python(['set_e2e_account', email, `--plan=${plan}`, '--credit=0'])
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Accedi', exact: true }).click()
  await page.waitForURL(/onboarding|list/)
  await page.goto('/list')
  return email
}

function cardFor(page, title) {
  return page.locator('[data-testid="swipe-row"]', { hasText: title })
}

async function swipeRight(page, title) {
  const card = cardFor(page, title)
  await card.scrollIntoViewIfNeeded()
  const box = await card.boundingBox()
  await page.mouse.move(box.x + 20, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x + 160, box.y + box.height / 2, { steps: 10 })
  await page.mouse.up()
}

test('Free: swipe a destra e "Candidati" aprono l’invito a Executive, sezione bloccata', async ({ page, request, baseURL }) => {
  await loginSeeded(page, request, baseURL)
  await swipeRight(page, 'Project Manager')
  const upsell = page.getByTestId('executive-upsell')
  await expect(upsell.getByText('Executive include tutto il piano Pro.')).toBeVisible()
  await upsell.getByRole('button', { name: 'Non ora' }).click()
  await expect(upsell).toHaveCount(0)
  // Il job resta in lista, non archiviato.
  await expect(cardFor(page, 'Project Manager')).toBeVisible()

  await page.getByRole('navigation', { name: 'Navigazione principale' }).first().getByRole('link', { name: 'Candidature' }).click()
  await expect(page).toHaveURL(/\/applications$/)
  await expect(page.getByTestId('applications-locked').getByText('Candidati con pochi tocchi')).toBeVisible()
  await expect(page.getByTestId('applications-locked').getByRole('button', { name: 'Scopri Executive' })).toBeVisible()

  await page.goto('/list')
  await cardFor(page, 'Project Manager').getByRole('link', { name: 'Project Manager' }).click()
  await page.getByTestId('job-apply').click()
  await expect(page.getByTestId('executive-upsell')).toBeVisible()
  await page.getByTestId('executive-upsell').getByRole('button', { name: 'Scopri Executive' }).click()
  await expect(page).toHaveURL(/\/settings$/)
})

test('Executive: swipe a destra con Annulla, azioni, risposte standard, invio a mano ed esito', async ({ page, request, baseURL }) => {
  test.setTimeout(120000)
  await loginSeeded(page, request, baseURL, 'executive')

  // Swipe a destra: avviso con le azioni da fare e Annulla; il job resta in lista.
  await swipeRight(page, 'Backend Developer')
  const toast = page.getByRole('status').filter({ hasText: 'Aggiunta alle candidature' })
  await expect(toast).toContainText('4 azioni da fare')
  await toast.getByRole('button', { name: 'Annulla' }).click()
  await expect(cardFor(page, 'Backend Developer')).toBeVisible()

  await swipeRight(page, 'Project Manager')
  await expect(page.getByRole('status').filter({ hasText: 'Aggiunta alle candidature' })).toContainText('4 azioni da fare')
  // Un secondo swipe non duplica e non offre Annulla.
  await swipeRight(page, 'Project Manager')
  await expect(page.getByRole('status').filter({ hasText: 'È già tra le candidature' })).toBeVisible()

  await page.goto('/applications')
  await expect(page.getByTestId('applications-answers-row')).toContainText('Da completare')
  const cards = page.getByTestId('application-card')
  await expect(cards).toHaveCount(1)
  await expect(cards.first()).toContainText('Project Manager')
  await expect(cards.first()).toContainText('4 azioni')
  await cards.first().getByRole('link', { name: 'Project Manager' }).click()
  await expect(page).toHaveURL(/\/applications\/\d+$/)
  await expect(page.getByTestId('application-status')).toHaveText('Da fare a mano')
  await expect(page.getByTestId('application-pending')).toHaveText('4 azioni da fare')

  // Cover letter non richiesta dal modulo: "Salta".
  await page.getByTestId('action-cover').getByRole('button', { name: 'Salta' }).click()
  await expect(page.getByTestId('application-pending')).toHaveText('3 azioni da fare')

  // Risposte standard: obbligatori e consenso ai dati sensibili.
  await page.getByTestId('action-answers').getByRole('button', { name: 'Compila le risposte' }).click()
  await expect(page).toHaveURL(/\/applications\/answers/)
  await page.getByLabel('Paese', { exact: true }).fill('Italia')
  await page.getByRole('radiogroup', { name: 'Serve una sponsorizzazione del visto?' }).getByText('No').click()
  await page.getByLabel('RAL attesa').fill('50.000 €')
  await page.getByLabel('Preavviso').fill('1 mese')
  await page.getByRole('radiogroup', { name: 'Disponibile a trasferirti?' }).getByText('Da valutare').click()
  await expect(page.getByTestId('answers-sensitive-fields')).toHaveCount(0)
  await page.getByRole('checkbox', { name: 'Acconsento a salvarli e usarli nelle candidature' }).click()
  await page.getByTestId('answers-sensitive-fields').getByLabel('Genere').fill('Donna')
  await page.getByTestId('action-bar').getByRole('button', { name: 'Salva' }).click()
  await expect(page).toHaveURL(/\/applications\/\d+$/)
  await expect(page.getByTestId('action-answers')).toHaveAttribute('data-done', 'true')
  await expect(page.getByTestId('application-pending')).toHaveText('2 azioni da fare')

  // Pacchetto per l'invio a mano: risposte da copiare, poi "Hai inviato?".
  await page.getByTestId('action-send').getByRole('button', { name: 'Prepara l’invio' }).click()
  const pack = page.getByTestId('application-package')
  await expect(pack.getByText('50.000 €')).toBeVisible()
  await expect(pack.getByText('Donna')).toBeVisible()
  await expect(pack.getByRole('button', { name: 'Apri il modulo su LinkedIn' })).toBeVisible()
  await pack.getByRole('button', { name: 'L’ho già inviata' }).click()
  const question = page.getByTestId('application-sent-question')
  await expect(question.getByText('Hai inviato la candidatura?')).toBeVisible()
  await question.getByRole('button', { name: 'Sì, inviata' }).click()
  await expect(page.getByTestId('application-status')).toHaveText('Inviata')

  // Esito dopo l'invio.
  await page.getByRole('radiogroup', { name: 'A che punto sei' }).getByText('Colloquio').click()
  await expect(page.getByTestId('application-status')).toHaveText('Colloquio')

  // Il job è "Candidatura fatta"; la candidatura sta tra i Colloqui.
  await page.getByRole('link', { name: 'vedi il job' }).click()
  await expect(page.getByText('Candidatura fatta').first()).toBeVisible()
  await page.goto('/applications')
  await page.getByRole('button', { name: /^Colloquio/ }).click()
  await expect(page.getByTestId('application-card')).toContainText('Project Manager')

  // Revoca del consenso: i dati sensibili si cancellano.
  await page.getByTestId('applications-answers-row').click()
  await page.getByRole('checkbox', { name: 'Acconsento a salvarli e usarli nelle candidature' }).click()
  await expect(page.getByText('Salvando senza consenso')).toBeVisible()
  await page.getByTestId('action-bar').getByRole('button', { name: 'Salva' }).click()
  await expect(page).toHaveURL(/\/applications$/)
  await page.getByTestId('applications-answers-row').click()
  await expect(page.getByRole('checkbox', { name: 'Acconsento a salvarli e usarli nelle candidature' })).not.toBeChecked()
})

test('Executive: "Candidati" dal dettaglio apre la candidatura; swipe a sinistra la rimuove', async ({ page, request, baseURL }) => {
  await loginSeeded(page, request, baseURL, 'executive')
  await cardFor(page, 'Backend Developer').getByRole('link', { name: 'Backend Developer' }).click()
  await page.getByTestId('job-apply').click()
  await expect(page).toHaveURL(/\/applications\/\d+$/)
  await expect(page.getByRole('heading', { name: 'Backend Developer', level: 1 })).toBeVisible()

  await page.goto('/applications')
  const row = page.locator('[data-testid="swipe-row"]', { hasText: 'Backend Developer' })
  const box = await row.boundingBox()
  await page.mouse.move(box.x + box.width - 20, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x - 120, box.y + box.height / 2, { steps: 10 })
  await page.mouse.up()
  await expect(page.getByRole('status').filter({ hasText: 'Candidatura rimossa' })).toBeVisible()
  await expect(page.getByTestId('application-card')).toHaveCount(0)
  // Il job resta tra i Jobs.
  await page.goto('/list')
  await expect(cardFor(page, 'Backend Developer')).toBeVisible()
})

test('Dettaglio con il CV: in fondo solo "Candidati", "Segna candidatura fatta" nel menu ⋯', async ({ page, request, baseURL }) => {
  await loginSeeded(page, request, baseURL, 'executive')
  // Il seed non crea il PDF: la risposta del dettaglio lo simula.
  await page.route(/\/api\/jobs\/\d+\/$/, async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    await route.fulfill({ response, json: { ...body, cv_pdf_url: '/files/cv/finto.pdf' } })
  })
  await cardFor(page, 'Backend Developer').getByRole('link', { name: 'Backend Developer' }).click()
  const bar = page.getByTestId('action-bar')
  await expect(bar.getByTestId('job-apply')).toBeVisible()
  await expect(bar.getByRole('button', { name: 'Genera CV' })).toHaveCount(0)
  await expect(bar.getByRole('button', { name: 'Segna candidatura fatta' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Altre azioni', exact: true }).click()
  await expect(page.getByRole('menuitem', { name: 'Segna candidatura fatta' })).toBeVisible()
})

test('Executive: schermate della compilazione automatica (stati finti)', async ({ page, request, baseURL }) => {
  test.setTimeout(120000)
  const email = await loginSeeded(page, request, baseURL, 'executive')
  python(['set_e2e_application', email, 'Backend Developer', '--status=queued_later'])
  python(['set_e2e_application', email, 'Project Manager', '--status=needs_input'])

  // Filtri: il numero è separato dall'etichetta.
  await page.goto('/applications')
  await expect(page.getByTestId('applications-count-in_progress')).toHaveText('1')
  await expect(page.getByRole('button', { name: /^In corso/ })).toBeVisible()

  // In coda per un giorno successivo (oltre le 10 del giorno).
  await page.getByRole('button', { name: /^In corso/ }).click()
  await page.getByTestId('application-card').getByRole('link', { name: 'Backend Developer' }).click()
  await expect(page.getByTestId('application-status')).toHaveText('In coda')
  await expect(page.getByTestId('application-agent-progress')).toContainText('In coda: parte il')

  // Servono risposte: domande del modulo, invio abilitato solo se complete.
  await page.goto('/applications')
  await page.getByTestId('application-card').filter({ hasText: 'Project Manager' }).getByRole('link', { name: 'Project Manager' }).click()
  await expect(page.getByTestId('application-status')).toHaveText('Servono risposte')
  await expect(page.getByTestId('application-question')).toHaveCount(2)
  const submit = page.getByTestId('application-questions-submit')
  await expect(submit).toBeDisabled()
  await page.getByTestId('application-question').first().getByRole('textbox').fill('3')
  await page.getByRole('radiogroup', { name: 'Sei disponibile a lavorare su turni?' }).getByText('Sì').click()
  await expect(submit).toBeEnabled()

  // Pronta da inviare: riepilogo con le fonti; Annulla la passa a mano
  // (non si preme mai "Invia candidatura" nei test).
  python(['set_e2e_application', email, 'Project Manager', '--status=ready_to_submit'])
  await page.reload()
  await expect(page.getByTestId('application-status')).toHaveText('Pronta da inviare')
  const summary = page.getByTestId('application-summary')
  await expect(summary.getByTestId('application-summary-row')).toHaveCount(5)
  await expect(summary).toContainText('[RAL ATTESA]')
  await summary.getByRole('button', { name: /Vedi tutti/ }).click()
  await expect(summary.getByTestId('application-summary-row')).toHaveCount(6)
  await expect(page.getByTestId('application-send')).toBeVisible()
  await page.getByTestId('action-bar').getByRole('button', { name: 'Annulla' }).click()
  await expect(page.getByTestId('application-status')).toHaveText('Da fare a mano')
})

test('Executive: link al modulo dell’azienda (stati finti)', async ({ page, request, baseURL }) => {
  test.setTimeout(120000)
  const email = await loginSeeded(page, request, baseURL, 'executive')
  python(['set_e2e_application', email, 'Backend Developer', '--status=link_searching'])
  python(['set_e2e_application', email, 'Project Manager', '--status=needs_link'])
  python(['set_e2e_application', email, 'Head of Operations', '--status=manual_account'])
  python(['set_e2e_application', email, 'Data Analyst', '--status=link_found'])

  // Lista: motivo sotto il titolo, bollino Automatica solo col modulo trovato.
  await page.goto('/applications')
  const card = (title) => page.getByTestId('application-card').filter({ hasText: title })
  await expect(card('Backend Developer')).toContainText('cerchiamo il modulo')
  await expect(card('Project Manager')).toContainText('Serve il link')
  await expect(card('Project Manager')).toContainText('annuncio non trovato sul sito')
  await expect(card('Head of Operations')).toContainText('il portale chiede un account')
  await expect(card('Data Analyst').getByTestId('automatic-badge')).toHaveText('Automatica')
  await expect(card('Head of Operations').getByTestId('automatic-badge')).toHaveCount(0)

  // In ricerca: primo passo "Modulo sul sito dell'azienda".
  await card('Backend Developer').getByRole('link', { name: 'Backend Developer' }).click()
  await expect(page.getByTestId('action-form-link')).toContainText('Modulo sul sito dell’azienda')
  await expect(page.getByTestId('form-link-searching')).toBeVisible()

  // Modulo trovato: sistema e sito, bollino nel titolo.
  await page.goto('/applications')
  await card('Data Analyst').getByRole('link', { name: 'Data Analyst' }).click()
  await expect(page.getByTestId('action-form-link')).toContainText('Modulo trovato')
  await expect(page.getByTestId('form-link-found')).toContainText('Recruitee')
  await expect(page.getByTestId('automatic-badge')).toBeVisible()

  // Da fare a mano con account: motivo e link diretto al modulo.
  await page.goto('/applications')
  await card('Head of Operations').getByRole('link', { name: 'Head of Operations' }).click()
  await expect(page.getByTestId('application-manual-reason')).toContainText('(Workday) chiede di creare un account')
  await expect(page.getByTestId('open-company-form')).toBeVisible()

  // Serve il link: errore per un link di LinkedIn, poi "La faccio a mano".
  await page.goto('/applications')
  await card('Project Manager').getByRole('link', { name: 'Project Manager' }).click()
  await expect(page.getByTestId('application-status')).toHaveText('Serve il link')
  await page.getByTestId('form-link-input').fill('https://www.linkedin.com/jobs/view/123')
  await page.getByRole('button', { name: 'Usa questo link' }).click()
  await expect(page.getByTestId('application-needs-link')).toContainText('È un link di LinkedIn')
  await page.getByRole('button', { name: 'La faccio a mano' }).click()
  await expect(page.getByTestId('application-status')).toHaveText('Da fare a mano')
  await expect(page.getByTestId('application-manual-reason')).toContainText('hai scelto di farla a mano')
})

test('Executive: Aggiorna, Serve il link con il sito e annuncio bloccato (stati finti, Sprint 93)', async ({ page, request, baseURL }) => {
  test.setTimeout(120000)
  const email = await loginSeeded(page, request, baseURL, 'executive')
  python(['set_e2e_application', email, 'Backend Developer', '--status=link_searching'])
  python(['set_e2e_application', email, 'Project Manager', '--status=needs_link_site'])
  python(['set_e2e_application', email, 'Head of Operations', '--status=manual_blocked_posting'])

  // Pulsante Aggiorna (44 px) e riga "Aggiornata alle HH:MM" con la nota
  // dell'aggiornamento automatico mentre una ricerca è in corso.
  await page.goto('/applications')
  const refresh = page.getByTestId('applications-refresh')
  await expect(refresh).toHaveAccessibleName('Aggiorna le candidature')
  expect(await refresh.evaluate((el) => parseFloat(getComputedStyle(el).height))).toBeGreaterThanOrEqual(43.5)
  const updated = page.getByTestId('applications-updated')
  await expect(updated).toHaveText(/^Aggiornata alle \d{2}:\d{2} · si aggiorna da sola mentre cerchiamo i moduli$/)
  const reload = page.waitForResponse((response) => response.url().includes('/api/applications/') && response.request().method() === 'GET')
  await refresh.click()
  await reload
  await expect(page.getByTestId('applications-list')).toBeVisible()
  const card = (title) => page.getByTestId('application-card').filter({ hasText: title })
  await expect(card('Head of Operations')).toContainText('il sito blocca l’assistente')
  await expect(card('Head of Operations').getByTestId('automatic-badge')).toHaveCount(0)

  // Senza nulla in corso la nota sparisce.
  python(['set_e2e_application', email, 'Backend Developer', '--status=needs_link'])
  await refresh.click()
  await expect(updated).toHaveText(/^Aggiornata alle \d{2}:\d{2}$/)

  // Serve il link con il sito dell'azienda (`candidatura-serve-link-sito`).
  await card('Project Manager').getByRole('link', { name: 'Project Manager' }).click()
  const needsLink = page.getByTestId('application-needs-link')
  await expect(needsLink).toContainText('Non abbiamo trovato l’annuncio sul sito dell’azienda.')
  await expect(page.getByTestId('careers-site')).toContainText('Offerte di lavoro')
  await expect(page.getByTestId('careers-site-host')).toHaveText('careers.example-company.example')
  await expect(page.getByTestId('open-careers-site')).toHaveAttribute('href', 'https://careers.example-company.example/jobs')
  await expect(page.getByTestId('careers-site')).toContainText('oppure apri l’annuncio su LinkedIn')
  await expect(needsLink).toContainText('Link dell’annuncio o del modulo')
  await expect(needsLink).toContainText('Va bene sia la pagina dell’annuncio sia quella del modulo')

  // Sito che blocca dopo aver trovato l'annuncio: link all'annuncio.
  await page.goto('/applications')
  await card('Head of Operations').getByRole('link', { name: 'Head of Operations' }).click()
  await expect(page.getByTestId('application-manual-reason')).toContainText('non permette l’accesso al nostro assistente')
  await expect(page.getByTestId('application-manual-reason')).toContainText('Abbiamo trovato l’annuncio')
  await expect(page.getByTestId('open-company-form')).toHaveText('Apri l’annuncio sul sito dell’azienda')
})

test('Executive: "È arrivata l’email di conferma?" dopo un invio non confermato (stati finti, Sprint 94)', async ({ page, request, baseURL }) => {
  test.setTimeout(120000)
  const email = await loginSeeded(page, request, baseURL, 'executive')
  python(['set_e2e_application', email, 'Project Manager', '--status=manual_unverified'])
  python(['set_e2e_application', email, 'Backend Developer', '--status=manual_unverified'])

  // Lista: il suggerimento e lo swipe "Rimuovi" che non toglie la card.
  await page.goto('/applications')
  const card = (title) => page.getByTestId('application-card').filter({ hasText: title })
  await expect(card('Backend Developer')).toContainText('è arrivata l’email di conferma?')
  const row = page.locator('[data-testid="swipe-row"]', { hasText: 'Backend Developer' })
  const box = await row.boundingBox()
  await page.mouse.move(box.x + box.width - 20, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x - 120, box.y + box.height / 2, { steps: 10 })
  await page.mouse.up()
  await expect(page.getByRole('status').filter({ hasText: 'Prima dicci se è arrivata l’email di conferma.' })).toBeVisible()
  await expect(card('Backend Developer')).toBeVisible()

  // Dettaglio: la domanda al posto dell'invio a mano, senza "Rimuovi".
  await card('Project Manager').getByRole('link', { name: 'Project Manager' }).click()
  const question = page.getByTestId('application-confirm-email')
  await expect(question).toContainText('È arrivata l’email di conferma?')
  await expect(question).toContainText('finché non rispondi, questa candidatura non viene compilata né inviata di nuovo')
  await expect(page.getByRole('button', { name: 'Rimuovi dalle candidature' })).toHaveCount(0)
  await expect(page.getByTestId('action-send')).toHaveCount(0)

  // No → Non riuscita con il suo testo e "Riprova".
  await page.getByTestId('confirm-email-no').click()
  await expect(page.getByTestId('application-status')).toHaveText('Non riuscita')
  await expect(page.getByTestId('application-failed')).toContainText('l’email di conferma non è arrivata')
  await expect(page.getByRole('button', { name: 'Riprova', exact: true })).toBeVisible()

  // Sì → Inviata.
  await page.goto('/applications')
  await card('Backend Developer').getByRole('link', { name: 'Backend Developer' }).click()
  await page.getByTestId('confirm-email-yes').click()
  await expect(page.getByTestId('application-status')).toHaveText('Inviata')
})
