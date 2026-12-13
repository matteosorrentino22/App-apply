import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ChevronRight, KeyRound, ListChecks, Lock, RefreshCw, Send, Trash2 } from 'lucide-react'
import { useAuth } from '../../auth/AuthContext'
import { useLanguage } from '../../i18n/LanguageContext'
import { createApplication, deleteApplication, fetchApplications } from '../../api/applications'
import { ApiError } from '../../api/client'
import { hasApplications } from '../../utils/plan'
import { formatShortDate } from '../../utils/date'
import { useToast } from '@/components/ToastProvider'
import SwipeToArchive from '@/components/SwipeToArchive'
import { Badge } from '@/components/ui/badge'
import { Banner } from '@/components/ui/banner'
import { Button } from '@/components/ui/button'
import { EmptyState } from '@/components/ui/empty-state'
import { FilterPill } from '@/components/ui/pill'
import { Spinner } from '@/components/ui/spinner'
import { FILTERS, STATUS_BADGE, agentWorking, awaitingConfirmation, isSent, linkSearching } from './applicationStatus'
import { AutomaticBadge } from './LinkViews'

// Sezione Candidature (Sprint 90–91, SPEC-DELTA A29–A32, mockup
// `candidature-lista`; per Free e Pro `candidature-bloccata`). In cima le
// Risposte standard, poi i filtri e le card piccole con stato e "N azioni".
// Swipe a sinistra su una card = rimuovi, con Annulla.

function LockedView() {
  const { t } = useLanguage()
  const navigate = useNavigate()
  const points = ['lockedPoint1', 'lockedPoint2', 'lockedPoint3', 'lockedPoint4']
  return (
    <section className="flex flex-col gap-4 rounded-card border border-border bg-card p-5 shadow-card" data-testid="applications-locked">
      <Badge variant="primary" className="gap-1 text-xs tracking-[0.06em]">
        <Lock className="h-3 w-3" aria-hidden="true" />
        EXECUTIVE
      </Badge>
      <h2 className="text-xl font-bold leading-tight text-foreground">{t('applications.lockedTitle')}</h2>
      <ul className="flex list-disc flex-col gap-2 pl-5 text-[15px] leading-snug text-foreground">
        {points.map((point) => (
          <li key={point}>{t(`applications.${point}`)}</li>
        ))}
      </ul>
      <Button size="lg" onClick={() => navigate('/settings')}>
        {t('applications.discoverExecutive')}
      </Button>
      <p className="text-sm text-muted-foreground">
        {t('applications.upsellIncludesPro')} {t('applications.planByAdmin')}
      </p>
    </section>
  )
}

function cardHint(application, t, lang) {
  if (isSent(application)) {
    return application.submitted_at
      ? t('applications.sentOn').replace('{date}', formatShortDate(application.submitted_at, lang))
      : t(`applications.status_${application.status}`)
  }
  // Sprint 91: stati dell'agente.
  if (application.status === 'queued') {
    return application.starts_later
      ? t('applications.hintQueuedOn').replace('{date}', formatShortDate(application.run_date, lang))
      : t('applications.hintQueued')
  }
  if (application.status === 'running') {
    return application.progress_page > 0
      ? t('applications.hintRunningPage').replace('{page}', application.progress_page)
      : t('applications.hintRunning')
  }
  if (application.status === 'submitting') return t('applications.hintSubmitting')
  // Sprint 92: ricerca del link al modulo.
  if (application.status === 'needs_link') return t('applications.hintNeedsLink')
  if (application.link_state === 'searching') return t('applications.hintSearchingForm')
  if (application.link_state === 'checking') return t('applications.hintCheckingLink')
  if (application.status === 'needs_input') return t('applications.hintNeedsInput')
  if (application.status === 'ready_to_submit') return t('applications.hintReadyToSubmit')
  if (application.status === 'failed') return t('applications.hintFailed')
  if (application.status === 'manual_required') return t(`applications.hintManual_${application.manual_reason}`)
  const missing = application.actions.find((action) => !action.done)
  if (!missing || missing.key === 'agent') return application.uses_agent ? t('applications.hintAgentStarts') : t('applications.hintReady')
  if (missing.key === 'cv' && missing.generating) return t('applications.hintCvGenerating')
  return t(`applications.hint_${missing.key}`)
}

function ApplicationCard({ application, onRemove }) {
  const { t, lang } = useLanguage()
  const { job } = application
  const pending = application.pending_actions
  return (
    <SwipeToArchive onSwipe={() => onRemove(application)} actionLabel={t('applications.remove')} actionIcon={Trash2}>
      <article
        className="relative flex items-center gap-3 rounded-card border border-border bg-card px-3.5 py-3 has-[a:focus-visible]:ring-3 has-[a:focus-visible]:ring-ring/30"
        data-testid="application-card"
      >
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant={STATUS_BADGE[application.status]} className="font-bold">
              {t(`applications.status_${application.status}`)}
            </Badge>
            {application.automatic && !isSent(application) ? <AutomaticBadge /> : null}
          </div>
          <Link
            to={`/applications/${job.id}`}
            data-card-link
            draggable={false}
            className="truncate text-[15px] font-bold leading-snug text-foreground outline-none after:absolute after:inset-0 after:content-['']"
          >
            {job.title}
          </Link>
          {/* Sprint 92: con un'azienda lunga il motivo (es. "Easy Apply di
              LinkedIn") non si perde: se non sta sulla riga va sotto, intero. */}
          <span className="flex min-w-0 flex-wrap text-[13px] leading-snug text-muted-foreground" data-testid="application-card-hint">
            <span className="max-w-full truncate">{job.company}</span>
            <span className="min-w-0 [overflow-wrap:anywhere]">
              <span aria-hidden="true">{'\u00a0·\u00a0'}</span>
              {cardHint(application, t, lang)}
            </span>
          </span>
        </div>
        {!isSent(application) && pending > 0 ? (
          <span className="flex h-7 shrink-0 items-center rounded-full bg-primary px-2.5 text-xs font-bold text-primary-foreground">
            {pending === 1 ? t('applications.actionsOne') : t('applications.actionsMany').replace('{count}', pending)}
          </span>
        ) : null}
        <ChevronRight className="h-[18px] w-[18px] shrink-0 text-muted-foreground" aria-hidden="true" />
      </article>
    </SwipeToArchive>
  )
}

function ExecutiveView() {
  const { t, lang } = useLanguage()
  const { showToast } = useToast()
  const [data, setData] = useState(null)
  const [error, setError] = useState(false)
  const [filter, setFilter] = useState('todo')
  const [refreshing, setRefreshing] = useState(false)
  const [updatedAt, setUpdatedAt] = useState(null)
  const [visibleDoc, setVisibleDoc] = useState(() => document.visibilityState !== 'hidden')

  const load = useCallback(() => {
    return fetchApplications()
      .then((result) => {
        setData(result)
        setError(false)
        setUpdatedAt(new Date())
      })
      .catch(() => setError(true))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  // Sprint 93 (A36a): "Aggiorna" a mano; la lista resta visibile e il
  // pulsante mostra la rotellina.
  async function refresh() {
    if (refreshing) return
    setRefreshing(true)
    await load()
    setRefreshing(false)
  }

  useEffect(() => {
    const onVisibility = () => setVisibleDoc(document.visibilityState !== 'hidden')
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [])

  // Finché c'è qualcosa in corso (ricerca o controllo del link, in coda, in
  // compilazione, invio, CV "Generalo tu") la lista si ricarica ogni 10
  // secondi, solo con la pagina visibile (Sprint 93). Al ritorno sulla
  // pagina si ricarica subito.
  const working = Boolean(
    data?.applications.some((item) => (agentWorking(item) && !item.starts_later) || linkSearching(item)),
  )
  const generating = working || Boolean(data?.applications.some((item) => item.actions.some((action) => action.generating)))
  useEffect(() => {
    if (!generating || !visibleDoc) return undefined
    const timer = setInterval(load, 10000)
    return () => clearInterval(timer)
  }, [generating, visibleDoc, load])
  useEffect(() => {
    if (visibleDoc && generating) load()
    // Solo al cambio di visibilità.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleDoc])

  async function handleRemove(application) {
    // Sprint 94: dopo un invio non confermato prima la risposta sull'email.
    if (awaitingConfirmation(application)) {
      showToast(t('applications.confirmEmailFirst'))
      return
    }
    setData((current) => ({ ...current, applications: current.applications.filter((item) => item.id !== application.id) }))
    try {
      await deleteApplication(application.job.id)
    } catch (err) {
      showToast(err instanceof ApiError && err.data?.detail ? err.data.detail : t('common.genericError'))
      load()
      return
    }
    showToast(t('applications.removedToast'), {
      action: {
        label: t('jobs.undo'),
        onClick: async () => {
          await createApplication(application.job.id)
          load()
        },
      },
    })
  }

  const header = (
    // Con il testo Grande su schermi stretti il pulsante va sotto il titolo.
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
      <h1 className="min-w-0 text-[28px] font-bold leading-tight tracking-[-0.01em] text-foreground">{t('applications.navLink')}</h1>
      <Button
        variant="secondary"
        className="min-h-[44px] shrink-0 gap-1.5 px-3.5 text-sm font-bold"
        aria-label={t('applications.refreshLabel')}
        aria-busy={refreshing}
        disabled={!data && !error}
        onClick={refresh}
        data-testid="applications-refresh"
      >
        {refreshing ? <Spinner size={16} /> : <RefreshCw className="h-4 w-4" aria-hidden="true" />}
        {t('applications.refresh')}
      </Button>
    </div>
  )

  if (error && !data) {
    return (
      <>
        {header}
        <Banner variant="error">{t('common.genericError')}</Banner>
      </>
    )
  }
  if (!data) {
    return (
      <>
        {header}
        <div className="flex justify-center pt-10">
          <Spinner size={28} />
        </div>
      </>
    )
  }

  const applications = data.applications
  const counts = Object.fromEntries(
    FILTERS.map((item) => [item.key, applications.filter((application) => item.statuses.includes(application.status)).length]),
  )
  const current = FILTERS.find((item) => item.key === filter)
  const visible = applications.filter((application) => current.statuses.includes(application.status))

  const time = updatedAt
    ? updatedAt.toLocaleTimeString(lang === 'en' ? 'en-GB' : 'it-IT', { hour: '2-digit', minute: '2-digit' })
    : ''
  return (
    <>
      {header}
      {error ? <Banner variant="error">{t('common.genericError')}</Banner> : null}
      <Link
        to="/applications/answers"
        className="flex items-center gap-3 rounded-card border border-border bg-card p-4 text-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
        data-testid="applications-answers-row"
      >
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-primary-soft text-primary">
          <ListChecks className="h-[18px] w-[18px]" aria-hidden="true" />
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="text-[15px] font-bold">{t('applications.answersTitle')}</span>
          <span className={data.answers_complete ? 'text-[13px] font-semibold text-success' : 'text-[13px] font-semibold text-destructive-text'}>
            {data.answers_complete ? t('applications.answersComplete') : t('applications.answersIncomplete')}
          </span>
        </span>
        <ChevronRight className="h-[18px] w-[18px] shrink-0 text-muted-foreground" aria-hidden="true" />
      </Link>
      {/* Sprint 95 (strada A): accessi ai portali che chiedono un account. */}
      <Link
        to="/applications/accounts"
        className="-mt-2 flex items-center gap-3 rounded-card border border-border bg-card p-4 text-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
        data-testid="applications-portals-row"
      >
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-primary-soft text-primary">
          <KeyRound className="h-[18px] w-[18px]" aria-hidden="true" />
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="text-[15px] font-bold">{t('applications.portalTitle')}</span>
          <span className="text-[13px] text-muted-foreground">{t('applications.portalRowHint')}</span>
        </span>
        <ChevronRight className="h-[18px] w-[18px] shrink-0 text-muted-foreground" aria-hidden="true" />
      </Link>

      <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1" role="group" aria-label={t('applications.filtersLabel')}>
        {FILTERS.map((item) => (
          // Sprint 91 (correzione dello Sprint 90): numero staccato
          // dall'etichetta e un po' più tenue, come nel mockup ("Da fare 3").
          <FilterPill key={item.key} pressed={filter === item.key} onClick={() => setFilter(item.key)} className="shrink-0 gap-1.5">
            <span>{t(`applications.filter_${item.key}`)}</span>
            <span className="font-semibold tabular-nums opacity-70" data-testid={`applications-count-${item.key}`}>
              {counts[item.key]}
            </span>
          </FilterPill>
        ))}
      </div>
      <p className="-mt-2 text-xs text-muted-foreground" data-testid="applications-updated">
        {t('applications.updatedAt').replace('{time}', time)}
        {working ? t('applications.updatedAuto') : ''}
      </p>

      {visible.length ? (
        <div className="flex flex-col gap-2.5" data-testid="applications-list">
          {visible.map((application) => (
            <ApplicationCard key={application.id} application={application} onRemove={handleRemove} />
          ))}
        </div>
      ) : (
        <EmptyState
          icon={Send}
          title={applications.length ? t('applications.emptyFilterTitle') : t('applications.emptyTitle')}
          description={t('applications.emptyText')}
        />
      )}
    </>
  )
}

export default function ApplicationsPage() {
  const { t } = useLanguage()
  const { user } = useAuth()
  return (
    <div className="mx-auto flex max-w-[640px] flex-col gap-4 px-4 pt-6 pb-8 lg:pt-7">
      {hasApplications(user) ? (
        <ExecutiveView />
      ) : (
        <>
          <h1 className="text-[28px] font-bold leading-tight tracking-[-0.01em] text-foreground">{t('applications.navLink')}</h1>
          <LockedView />
        </>
      )}
    </div>
  )
}
