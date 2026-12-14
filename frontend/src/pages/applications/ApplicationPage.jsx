import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Check, ChevronLeft, Copy, Download, ExternalLink, FileText, Loader2 } from 'lucide-react'
import { useLanguage } from '../../i18n/LanguageContext'
import { useAuth } from '../../auth/AuthContext'
import {
  answerApplicationQuestions,
  cancelApplicationAgent,
  confirmApplicationNotReceived,
  confirmApplicationSubmitted,
  deleteApplication,
  doApplicationByHand,
  setApplicationFormLink,
  retryApplication,
  sendApplication,
  fetchApplication,
  fetchApplicationAnswers,
  setApplicationOutcome,
  skipApplicationCoverLetter,
  startApplicationCv,
} from '../../api/applications'
import { fetchProfile } from '../../api/profile'
import { ApiError } from '../../api/client'
import { formatShortDate } from '../../utils/date'
import { hasApplications } from '../../utils/plan'
import { useToast } from '@/components/ToastProvider'
import { useCostConfirm } from '@/components/CostConfirmDialog'
import { useUsage } from '@/lib/usage'
import { Badge } from '@/components/ui/badge'
import { Banner } from '@/components/ui/banner'
import { Button } from '@/components/ui/button'
import { DocumentRow } from '@/components/ui/document-row'
import { Modal, ModalActions, ModalContent, ModalDescription, ModalTitle } from '@/components/ui/modal'
import { SegmentedControl } from '@/components/ui/segmented'
import { Sheet, SheetBody, SheetContent, SheetFooter, SheetHeader } from '@/components/ui/sheet'
import { Spinner } from '@/components/ui/spinner'
import { STATUS_BADGE, agentWorking, awaitingConfirmation, isSent, linkSearching } from './applicationStatus'
import { AutomaticBadge, FormLinkStepText, NeedsLinkView } from './LinkViews'
import { AgentProgress, QuestionsView, ReadyView } from './AgentViews'
import { answerRows } from './answerRows'

// Una candidatura (Sprint 90–91, SPEC-DELTA A31–A33; mockup
// `candidatura-azioni`, `candidatura-cv-in-generazione`,
// `candidatura-a-mano-pacchetto`, `candidatura-a-mano-conferma`,
// `candidatura-inviata`). Azioni numerate da un tocco. Dallo Sprint 91 i
// moduli esterni li compila l'agente (schermate in AgentViews.jsx); a mano
// restano Easy Apply, login, captcha e moduli non compilabili: pacchetto
// pronto, "Apri il modulo" e al ritorno nell'app "Hai inviato la candidatura?".
// Sprint 92 (A35): primo passo "Modulo sul sito dell'azienda" (cercato in
// background), "Serve il link" se non si trova, bollino Automatica e, a
// mano, il link diretto al modulo dell'azienda.
const POLL_MS = 10000
const OPENED_KEY = 'appapply.applicationFormOpened'

function readOpened() {
  try {
    return window.sessionStorage.getItem(OPENED_KEY)
  } catch {
    return null
  }
}

function writeOpened(value) {
  try {
    if (value) window.sessionStorage.setItem(OPENED_KEY, value)
    else window.sessionStorage.removeItem(OPENED_KEY)
  } catch {
    // archivio non disponibile: la domanda compare solo finché la pagina resta aperta
  }
}

function ActionStep({ number, done, busy, title, children, testId }) {
  return (
    <li className="flex gap-3 border-b border-border py-4 last:border-b-0" data-testid={testId} data-done={done ? 'true' : 'false'}>
      <span
        className={
          done
            ? 'flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-success text-primary-foreground'
            : 'flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-primary-soft text-sm font-bold text-primary'
        }
        aria-hidden="true"
      >
        {done ? <Check className="h-4 w-4" strokeWidth={3} /> : busy ? <Loader2 className="h-4 w-4 animate-spin" /> : number}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <h3 className="text-base font-bold leading-tight text-foreground">{title}</h3>
        {children}
      </div>
    </li>
  )
}

function CopyRow({ label, value }) {
  const { t } = useLanguage()
  const { showToast } = useToast()
  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      showToast(t('applications.copied'))
    } catch {
      showToast(t('common.genericError'))
    }
  }
  return (
    <div className="flex items-center gap-3 border-b border-border py-2.5 last:border-b-0">
      <div className="min-w-0 flex-1">
        <p className="text-[13px] text-muted-foreground">{label}</p>
        <p className="text-[15px] text-foreground [overflow-wrap:anywhere]">{value}</p>
      </div>
      <Button variant="secondary" size="sm" onClick={copy} aria-label={`${t('applications.copy')} ${label}`}>
        <Copy className="h-4 w-4" aria-hidden="true" />
        {t('applications.copy')}
      </Button>
    </div>
  )
}

function PackageSheet({ open, onOpenChange, application, onOpenForm, onAlreadySent }) {
  const { t } = useLanguage()
  const { user } = useAuth()
  const [rows, setRows] = useState(null)
  const { job } = application

  useEffect(() => {
    if (!open) return
    let cancelled = false
    Promise.all([fetchProfile().catch(() => null), fetchApplicationAnswers().catch(() => null)]).then(([profile, answers]) => {
      if (!cancelled) setRows(answerRows({ user, profile, answers, t }))
    })
    return () => {
      cancelled = true
    }
  }, [open, user, t])

  const formUrl = application.form_url || job.apply_url
  const linkedin = !application.form_url && /linkedin\./i.test(job.apply_url || '')
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent data-testid="application-package">
        <SheetHeader title={t('applications.packageTitle')} />
        <SheetBody>
          <Banner variant="note">
            <strong>{t('applications.manualLead')}</strong> {manualText(application, t)}
          </Banner>
          {job.cv_pdf_url || job.cover_letter_pdf_url ? (
            <div className="flex flex-col">
              {job.cv_pdf_url ? (
                <DocumentRow
                  icon={FileText}
                  title={job.cv_download_filename || 'CV.pdf'}
                  status={t('applications.cvForJob')}
                  ready
                  actions={
                    <Button asChild variant="ghost" size="icon" aria-label={t('jobs.downloadCv')}>
                      <a href={job.cv_pdf_url} download={job.cv_download_filename || true}>
                        <Download className="h-5 w-5" aria-hidden="true" />
                      </a>
                    </Button>
                  }
                />
              ) : null}
              {job.cover_letter_pdf_url ? (
                <DocumentRow
                  icon={FileText}
                  title={job.cover_letter_download_filename || 'Cover letter.pdf'}
                  status={t('applications.coverForJob')}
                  ready
                  actions={
                    <Button asChild variant="ghost" size="icon" aria-label={t('jobs.downloadCoverLetter')}>
                      <a href={job.cover_letter_pdf_url} download={job.cover_letter_download_filename || true}>
                        <Download className="h-5 w-5" aria-hidden="true" />
                      </a>
                    </Button>
                  }
                />
              ) : null}
            </div>
          ) : null}
          <div>
            <h3 className="text-xs font-bold uppercase tracking-[0.06em] text-muted-foreground">{t('applications.readyAnswers')}</h3>
            {rows === null ? (
              <div className="flex justify-center py-4">
                <Spinner />
              </div>
            ) : rows.length ? (
              rows.map((row) => <CopyRow key={row.key} label={row.label} value={row.value} />)
            ) : (
              <p className="py-2 text-sm text-muted-foreground">{t('applications.noAnswers')}</p>
            )}
          </div>
        </SheetBody>
        <SheetFooter>
          {formUrl ? (
            <Button size="lg" onClick={onOpenForm}>
              <ExternalLink className="h-5 w-5" aria-hidden="true" />
              {linkedin
                ? t('applications.openFormLinkedin')
                : application.form_url && application.link_kind === 'posting'
                  ? t('applications.openPostingCompany')
                  : application.form_url
                    ? t('applications.openFormCompany')
                    : t('applications.openForm')}
            </Button>
          ) : null}
          <Button variant={formUrl ? 'text' : 'primary'} size={formUrl ? 'default' : 'lg'} onClick={onAlreadySent}>
            {t('applications.alreadySent')}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}

// Motivo del "Da fare a mano" (`candidatura-a-mano-motivi`): per i motivi
// dello Sprint 92 c'è il testo con il sistema del modulo.
function manualText(application, t) {
  const reason = application.manual_reason
  const name = application.ats
  if (['login_required', 'captcha', 'site_blocked', 'unreadable', 'certificate', 'user_choice', 'unreachable'].includes(reason) && application.form_url) {
    // Sprint 93: con il link all'annuncio (sito che blocca dopo averlo
    // trovato) il testo parla dell'annuncio, mai di un modulo.
    const key =
      reason === 'login_required' && application.link_kind === 'posting'
        ? 'manualBanner_login_required_posting'
        : reason === 'login_required' && name
          ? 'manualBanner_login_required_named'
          : reason === 'site_blocked' && application.link_kind === 'posting'
            ? 'manualBanner_site_blocked_posting'
            : `manualBanner_${reason}`
    return t(`applications.${key}`).replace('{name}', name)
  }
  return t(`applications.manualReason_${reason}`)
}

// Sprint 94: invio non confermato dal sito. Finché l'utente non risponde
// l'app non compila né invia di nuovo questa candidatura.
function ConfirmEmailView({ application, busy, onYes, onNo }) {
  const { t } = useLanguage()
  return (
    <Banner variant="note" data-testid="application-confirm-email">
      <div className="flex flex-col gap-3">
        <p className="text-base font-bold text-foreground">{t('applications.confirmEmailQuestion')}</p>
        <p>{t('applications.confirmEmailText')}</p>
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy} onClick={onYes} data-testid="confirm-email-yes">
            {t('applications.confirmEmailYes')}
          </Button>
          <Button variant="secondary" disabled={busy} onClick={onNo} data-testid="confirm-email-no">
            {t('applications.confirmEmailNo')}
          </Button>
        </div>
        {application.confirmation_screenshot_url ? (
          <a
            href={application.confirmation_screenshot_url}
            target="_blank"
            rel="noopener noreferrer"
            className="self-start text-[15px] font-semibold text-primary hover:underline"
          >
            {t('applications.confirmEmailScreenshot')}
          </a>
        ) : null}
      </div>
    </Banner>
  )
}

function OutcomeView({ application, onOutcome, busy }) {
  const { t, lang } = useLanguage()
  const { job } = application
  return (
    <>
      <section className="flex flex-col gap-3 rounded-card border border-border bg-card p-4 shadow-card">
        <h2 className="text-xs font-bold uppercase tracking-[0.06em] text-muted-foreground">{t('applications.whereAreYou')}</h2>
        <SegmentedControl
          name="application-outcome"
          label={t('applications.whereAreYou')}
          value={application.status}
          disabled={busy}
          onChange={onOutcome}
          options={['submitted', 'interview', 'offer', 'rejected'].map((value) => ({ value, label: t(`applications.status_${value}`) }))}
        />
        <p className="text-sm text-muted-foreground">
          {application.submitted_at
            ? t('applications.sentOnHint').replace('{date}', formatShortDate(application.submitted_at, lang))
            : t('applications.sentHint')}
        </p>
      </section>
      {job.cv_pdf_url ? (
        <section className="flex flex-col gap-3 rounded-card border border-border bg-card p-4 shadow-card">
          <h2 className="text-xs font-bold uppercase tracking-[0.06em] text-muted-foreground">{t('applications.sentSection')}</h2>
          <DocumentRow
            icon={FileText}
            title={job.cv_download_filename || 'CV.pdf'}
            status={t('applications.cvUsed')}
            actions={
              <Button asChild variant="ghost" size="icon" aria-label={t('jobs.downloadCv')}>
                <a href={job.cv_pdf_url} download={job.cv_download_filename || true}>
                  <Download className="h-5 w-5" aria-hidden="true" />
                </a>
              </Button>
            }
          />
        </section>
      ) : null}
      {application.confirmation_screenshot_url ? (
        <a
          href={application.confirmation_screenshot_url}
          target="_blank"
          rel="noopener noreferrer"
          className="self-start text-[15px] font-semibold text-primary hover:underline"
        >
          {t('applications.confirmationScreenshot')}
        </a>
      ) : null}
      <Link to="/applications/answers" className="self-start text-[15px] font-semibold text-primary hover:underline">
        {t('applications.answersUsed')}
      </Link>
    </>
  )
}

export default function ApplicationPage() {
  const { jobId } = useParams()
  const { t } = useLanguage()
  const { user } = useAuth()
  const navigate = useNavigate()
  const { showToast } = useToast()
  const { usage, refresh: refreshUsage } = useUsage()
  const { confirmCost, costDialog } = useCostConfirm()
  const [application, setApplication] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [packageOpen, setPackageOpen] = useState(false)
  const [askSent, setAskSent] = useState(false)

  const load = useCallback(
    () =>
      fetchApplication(jobId)
        .then((data) => {
          setApplication(data)
          setError('')
        })
        .catch((err) => setError(err instanceof ApiError && err.status === 404 ? t('applications.notFound') : t('common.genericError'))),
    [jobId, t],
  )

  useEffect(() => {
    if (hasApplications(user)) load()
  }, [load, user])

  const generating = Boolean(application?.actions.find((action) => action.key === 'cv')?.generating)
  // Sprint 91: anche mentre l'agente lavora (in coda, in compilazione, invio).
  // Sprint 92: anche mentre si cerca (o si controlla) il link al modulo.
  // Sprint 95: anche mentre il server tiene aperta la pagina del modulo
  // (codice di verifica, conferma entro 10 minuti).
  const polling =
    generating ||
    Boolean(application && ((agentWorking(application) && !application.starts_later) || linkSearching(application) || application.live_until))
  useEffect(() => {
    if (!polling) return undefined
    const timer = setInterval(load, POLL_MS)
    return () => clearInterval(timer)
  }, [polling, load])

  // Al ritorno nell'app dopo "Apri il modulo" (A33).
  useEffect(() => {
    const check = () => {
      if (document.visibilityState === 'visible' && readOpened() === String(jobId)) setAskSent(true)
    }
    check()
    document.addEventListener('visibilitychange', check)
    window.addEventListener('focus', check)
    return () => {
      document.removeEventListener('visibilitychange', check)
      window.removeEventListener('focus', check)
    }
  }, [jobId])

  if (!hasApplications(user)) return <Navigate404 />

  if (error) {
    return (
      <div className="mx-auto flex max-w-[640px] flex-col items-start gap-4 px-4 py-8">
        <Banner variant="error" className="w-full">
          {error}
        </Banner>
        <Button variant="secondary" onClick={() => navigate('/applications')}>
          {t('applications.backToList')}
        </Button>
      </div>
    )
  }
  if (!application) {
    return (
      <div className="flex justify-center pt-16">
        <Spinner size={28} />
      </div>
    )
  }

  const { job, actions } = application
  const byKey = Object.fromEntries(actions.map((action) => [action.key, action]))
  const doneCount = actions.filter((action) => action.done).length
  const pending = application.pending_actions
  const sent = isSent(application)
  const offset = byKey.form_link ? 1 : 0

  async function run(promise) {
    setBusy(true)
    try {
      setApplication(await promise)
      return true
    } catch (err) {
      showToast(err instanceof ApiError && err.data?.detail ? err.data.detail : t('common.genericError'))
      return false
    } finally {
      setBusy(false)
    }
  }

  async function handleGenerateCv() {
    if (!(await confirmCost(usage, 'cv'))) return
    await run(startApplicationCv(jobId))
    refreshUsage()
  }

  function openForm() {
    writeOpened(String(jobId))
    setPackageOpen(false)
    window.open(application.form_url || job.apply_url, '_blank', 'noopener')
  }

  async function handleUseLink(url) {
    setBusy(true)
    try {
      setApplication(await setApplicationFormLink(jobId, url))
      return ''
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) return err.data?.url?.[0] || t('applications.linkInvalid')
      showToast(err instanceof ApiError && err.data?.detail ? err.data.detail : t('common.genericError'))
      return ''
    } finally {
      setBusy(false)
    }
  }

  async function answerSent(yes) {
    writeOpened(null)
    setAskSent(false)
    if (yes) {
      if (await run(confirmApplicationSubmitted(jobId))) showToast(t('applications.sentToast'))
    }
  }

  async function handleRemove() {
    setBusy(true)
    try {
      await deleteApplication(jobId)
      showToast(t('applications.removedToast'))
      navigate('/applications')
    } catch {
      showToast(t('common.genericError'))
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto flex max-w-[640px] flex-col gap-4 px-4 pt-3 pb-8 lg:pt-6">
      <Link
        to="/applications"
        className="-ml-2 flex min-h-11 w-fit items-center gap-1 rounded-field px-2 text-base font-semibold text-primary outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/30"
      >
        <ChevronLeft className="h-5 w-5" aria-hidden="true" />
        {t('applications.navLink')}
      </Link>
      <header className="flex flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={STATUS_BADGE[application.status]} className="font-bold" data-testid="application-status">
            {t(`applications.status_${application.status}`)}
          </Badge>
          {application.automatic && !sent ? <AutomaticBadge /> : null}
        </div>
        <h1 className="text-2xl font-bold leading-tight tracking-[-0.01em] text-foreground">{job.title}</h1>
        <p className="text-sm text-muted-foreground">
          {job.company}
          {job.location ? <> · {job.location}</> : null} ·{' '}
          <Link to={`/jobs/${job.id}`} className="font-semibold text-primary hover:underline">
            {t('applications.seeJob')}
          </Link>
        </p>
      </header>

      {sent ? (
        <OutcomeView application={application} busy={busy} onOutcome={(status) => run(setApplicationOutcome(jobId, status))} />
      ) : agentWorking(application) ? (
        <AgentProgress application={application} />
      ) : application.status === 'needs_input' ? (
        <QuestionsView
          application={application}
          busy={busy}
          onSubmit={async (payload) => {
            if (await run(answerApplicationQuestions(jobId, payload))) showToast(t('applications.questionsSentToast'))
          }}
        />
      ) : application.status === 'needs_link' ? (
        <NeedsLinkView
          application={application}
          busy={busy}
          onUseLink={handleUseLink}
          onByHand={() => run(doApplicationByHand(jobId))}
        />
      ) : awaitingConfirmation(application) ? (
        <ConfirmEmailView
          application={application}
          busy={busy}
          onYes={async () => {
            if (await run(confirmApplicationSubmitted(jobId))) showToast(t('applications.sentToast'))
          }}
          onNo={async () => {
            if (await run(confirmApplicationNotReceived(jobId))) showToast(t('applications.notReceivedToast'))
          }}
        />
      ) : application.status === 'ready_to_submit' ? (
        <ReadyView
          application={application}
          busy={busy}
          onSend={async () => {
            if (await run(sendApplication(jobId))) showToast(t('applications.sendingToast'))
          }}
          onCancel={() => run(cancelApplicationAgent(jobId))}
        />
      ) : (
        <>
          {application.status === 'failed' ? (
            <Banner variant="error" data-testid="application-failed">
              <div className="flex flex-col gap-3">
                <p>
                  <strong>{t('applications.failedLead')}</strong>{' '}
                  {t(`applications.failedReason_${['server_busy', 'not_received', 'session_expired', 'next_step'].includes(application.manual_reason) ? application.manual_reason : 'error'}`)}
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button disabled={busy} onClick={() => run(retryApplication(jobId))}>
                    {t('applications.retry')}
                  </Button>
                  <Button variant="secondary" disabled={busy} onClick={() => run(cancelApplicationAgent(jobId))}>
                    {t('applications.doItByHand')}
                  </Button>
                </div>
              </div>
            </Banner>
          ) : null}
          {application.status === 'manual_required' ? (
            <Banner variant="note" data-testid="application-manual-reason">
              <strong>{t('applications.manualLead')}</strong> {manualText(application, t)}
            </Banner>
          ) : null}
          <section className="flex flex-col gap-2 rounded-card border border-border bg-card p-4 shadow-card">
            <p className="text-base font-bold text-foreground" data-testid="application-pending">
              {pending === 0
                ? t('applications.noActions')
                : pending === 1
                  ? t('applications.actionsTodoOne')
                  : t('applications.actionsTodoMany').replace('{count}', pending)}
            </p>
            <div
              className="h-2 overflow-hidden rounded-full bg-secondary"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={actions.length}
              aria-valuenow={doneCount}
              aria-label={t('applications.progress').replace('{done}', doneCount).replace('{total}', actions.length)}
            >
              <div className="h-full rounded-full bg-success transition-all" style={{ width: `${(doneCount / actions.length) * 100}%` }} />
            </div>
            <p className="text-[13px] text-muted-foreground">
              {t('applications.progress').replace('{done}', doneCount).replace('{total}', actions.length)}
            </p>
          </section>

          <ol className="flex flex-col rounded-card border border-border bg-card px-4 shadow-card">
            {byKey.form_link ? (
              <ActionStep
                number={1}
                done={byKey.form_link.done}
                busy={byKey.form_link.generating}
                title={t(
                  application.link_state === 'searching'
                    ? 'applications.formStepSearching'
                    : application.link_state === 'checking'
                      ? 'applications.formStepChecking'
                      : 'applications.formStepFound',
                )}
                testId="action-form-link"
              >
                <FormLinkStepText application={application} />
              </ActionStep>
            ) : null}
            <ActionStep number={1 + offset} done={byKey.answers.done} title={t('applications.answersTitle')} testId="action-answers">
              {byKey.answers.done ? (
                <p className="text-sm text-muted-foreground">{t('applications.answersDone')}</p>
              ) : (
                <>
                  <p className="text-sm text-muted-foreground">{t('applications.answersTodo')}</p>
                  <Button className="self-start" onClick={() => navigate(`/applications/answers?next=/applications/${jobId}`)}>
                    {t('applications.answersFill')}
                  </Button>
                </>
              )}
            </ActionStep>
            <ActionStep number={2 + offset} done={byKey.cv.done} title={t('applications.cvTitle')} testId="action-cv">
              {byKey.cv.generating ? (
                <p className="flex items-center gap-2 text-sm text-muted-foreground" data-testid="cv-generating">
                  <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
                  {t('applications.cvGenerating')}
                </p>
              ) : byKey.cv.done ? (
                <p className="text-sm text-muted-foreground">{t('applications.cvDone')}</p>
              ) : (
                <>
                  <p className="text-sm text-muted-foreground">{t('applications.cvTodo')}</p>
                  <div className="flex flex-wrap gap-2">
                    <Button disabled={busy} onClick={handleGenerateCv}>
                      {t('applications.cvAuto')}
                    </Button>
                    <Button variant="secondary" onClick={() => navigate(`/jobs/${jobId}`, { state: { open: 'cv' } })}>
                      {t('applications.cvEdit')}
                    </Button>
                  </div>
                </>
              )}
            </ActionStep>
            {byKey.agent ? (
              <ActionStep number={3 + offset} done={false} title={t('applications.agentStepTitle')} testId="action-agent">
                <p className="text-sm text-muted-foreground">
                  {t(linkSearching(application) ? 'applications.agentStepTextAfterLink' : 'applications.agentStepText')}
                </p>
              </ActionStep>
            ) : (
              <>
                <ActionStep number={3} done={byKey.cover_letter.done} title={t('applications.coverTitle')} testId="action-cover">
                  {byKey.cover_letter.skipped ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm text-muted-foreground">{t('applications.coverSkipped')}</p>
                      <Button variant="text" size="sm" disabled={busy} onClick={() => run(skipApplicationCoverLetter(jobId, false))}>
                        {t('applications.coverUnskip')}
                      </Button>
                    </div>
                  ) : byKey.cover_letter.done ? (
                    <p className="text-sm text-muted-foreground">{t('applications.coverDone')}</p>
                  ) : (
                    <>
                      <p className="text-sm text-muted-foreground">{t('applications.coverTodo')}</p>
                      <div className="flex flex-wrap gap-2">
                        <Button variant="secondary" onClick={() => navigate(`/jobs/${jobId}`, { state: { open: 'cover_letter' } })}>
                          {t('applications.coverGenerate')}
                        </Button>
                        <Button variant="text" disabled={busy} onClick={() => run(skipApplicationCoverLetter(jobId, true))}>
                          {t('applications.coverSkip')}
                        </Button>
                      </div>
                    </>
                  )}
                </ActionStep>
                <ActionStep number={4} done={false} title={t('applications.sendTitle')} testId="action-send">
                  <p className="text-sm text-muted-foreground">{t(`applications.sendText_${application.manual_reason}`)}</p>
                  <div className="flex flex-wrap gap-2">
                    <Button onClick={() => setPackageOpen(true)}>{t('applications.sendOpen')}</Button>
                    {application.form_url ? (
                      <Button variant="secondary" onClick={openForm} data-testid="open-company-form">
                        <ExternalLink className="h-4 w-4" aria-hidden="true" />
                        {application.link_kind === 'posting' ? t('applications.openPostingCompany') : t('applications.openForm')}
                      </Button>
                    ) : null}
                    {application.manual_reason === 'no_form_link' ? (
                      <Button variant="secondary" disabled={busy} onClick={() => run(retryApplication(jobId))}>
                        {t('applications.retryLink')}
                      </Button>
                    ) : null}
                  </div>
                  {/* Sprint 95 (strada A): portale con account. Con l'accesso
                      salvato per il sito l'agente accede e compila. */}
                  {['login_required', 'login_rejected'].includes(application.manual_reason) && application.form_url ? (
                    <div className="flex flex-col gap-2 pt-1" data-testid="application-portal-login">
                      <p className="text-sm text-muted-foreground">
                        {application.saved_login ? t('applications.portalReady') : t('applications.portalHint')}
                      </p>
                      <div className="flex flex-wrap gap-2">
                        {application.saved_login ? (
                          <Button disabled={busy} onClick={() => run(retryApplication(jobId))} data-testid="application-portal-retry">
                            {t('applications.portalRetry')}
                          </Button>
                        ) : null}
                        <Button
                          variant={application.saved_login ? 'text' : 'secondary'}
                          onClick={() =>
                            navigate(`/applications/accounts?host=${encodeURIComponent(application.form_host || '')}&next=/applications/${jobId}`)
                          }
                        >
                          {application.saved_login ? t('applications.portalChange') : t('applications.portalAddShort')}
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </ActionStep>
              </>
            )}
          </ol>

          <Button variant="text" className="self-center" disabled={busy} onClick={handleRemove}>
            {t('applications.removeLong')}
          </Button>
        </>
      )}

      <PackageSheet
        open={packageOpen}
        onOpenChange={setPackageOpen}
        application={application}
        onOpenForm={openForm}
        onAlreadySent={() => {
          setPackageOpen(false)
          setAskSent(true)
        }}
      />

      <Modal open={askSent} onOpenChange={(open) => !open && answerSent(false)}>
        <ModalContent data-testid="application-sent-question">
          <ModalTitle>{t('applications.sentQuestion')}</ModalTitle>
          <ModalDescription className="text-[15px]">
            {job.title} · {job.company}
          </ModalDescription>
          <ModalActions>
            <Button size="lg" disabled={busy} onClick={() => answerSent(true)}>
              {t('applications.sentYes')}
            </Button>
            <Button variant="secondary" onClick={() => answerSent(false)}>
              {t('applications.sentNotYet')}
            </Button>
          </ModalActions>
          <p className="text-sm text-muted-foreground">{t('applications.sentQuestionHint')}</p>
        </ModalContent>
      </Modal>
      {costDialog}
    </div>
  )
}

function Navigate404() {
  const navigate = useNavigate()
  useEffect(() => {
    navigate('/applications', { replace: true })
  }, [navigate])
  return null
}
