import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Check, ExternalLink, Loader2 } from 'lucide-react'
import { useLanguage } from '../../i18n/LanguageContext'
import { formatShortDate } from '../../utils/date'
import { ActionBar } from '@/components/ui/action-bar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { SegmentedControl } from '@/components/ui/segmented'
import { Textarea } from '@/components/ui/textarea'

// Schermate dell'agente delle candidature (Sprint 91, SPEC-DELTA A32; mockup
// `candidatura-in-compilazione`, `candidatura-servono-risposte`,
// `candidatura-pronta`).

function formName(application) {
  return application.ats || application.form_host || ''
}

function ProgressRow({ state, children }) {
  return (
    <li className="flex items-center gap-3 py-2" data-state={state}>
      <span
        className={
          state === 'done'
            ? 'flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-success text-primary-foreground'
            : state === 'current'
              ? 'flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary-soft text-primary'
              : 'flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-border bg-card'
        }
        aria-hidden="true"
      >
        {state === 'done' ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : null}
        {state === 'current' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
      </span>
      <span className={state === 'todo' ? 'text-[15px] text-muted-foreground' : 'text-[15px] font-semibold text-foreground'}>{children}</span>
    </li>
  )
}

export function AgentProgress({ application }) {
  const { t, lang } = useLanguage()
  const { status } = application
  const name = formName(application)
  const queued = status === 'queued'
  const submitting = status === 'submitting'
  const opened = !queued && (submitting || application.progress_page > 0)
  return (
    <section className="flex flex-col gap-3 rounded-card border border-border bg-card p-4 shadow-card" data-testid="application-agent-progress">
      <h2 className="text-xs font-bold uppercase tracking-[0.06em] text-muted-foreground">{t('applications.agentTitle')}</h2>
      <ol className="flex flex-col">
        <ProgressRow state="done">{t('applications.agentStepReady')}</ProgressRow>
        {queued ? (
          <ProgressRow state="current">
            {application.starts_later
              ? t('applications.agentQueuedOn').replace('{date}', formatShortDate(application.run_date, lang))
              : t('applications.agentQueued')}
          </ProgressRow>
        ) : (
          <ProgressRow state={opened ? 'done' : 'current'}>
            {name ? t('applications.agentStepOpenedOn').replace('{name}', name) : t('applications.agentStepOpened')}
          </ProgressRow>
        )}
        <ProgressRow state={submitting ? 'done' : opened ? 'current' : 'todo'}>
          {opened && !submitting && application.progress_page > 1
            ? t('applications.agentStepFillingPage').replace('{page}', application.progress_page)
            : t('applications.agentStepFilling')}
        </ProgressRow>
        <ProgressRow state={submitting ? 'current' : 'todo'}>
          {submitting ? t('applications.agentStepSubmitting') : t('applications.agentStepConfirm')}
        </ProgressRow>
      </ol>
      <p className="text-sm text-muted-foreground">{t('applications.agentWaitText')}</p>
      {queued ? <p className="text-sm text-muted-foreground">{t('applications.agentQueueText')}</p> : null}
    </section>
  )
}

function QuestionInput({ question, value, onChange }) {
  const { t } = useLanguage()
  if (question.kind === 'yes_no') {
    return (
      <SegmentedControl
        name={`question-${question.id}`}
        label={question.label}
        value={value}
        onChange={onChange}
        options={[
          { value: t('applications.yesNo_yes'), label: t('applications.yesNo_yes') },
          { value: t('applications.yesNo_no'), label: t('applications.yesNo_no') },
        ]}
      />
    )
  }
  if (question.kind === 'choice' && question.options?.length && question.options.length <= 4) {
    return (
      <SegmentedControl
        name={`question-${question.id}`}
        label={question.label}
        value={value}
        onChange={onChange}
        options={question.options.map((option) => ({ value: option, label: option }))}
      />
    )
  }
  if (question.kind === 'number') {
    return <Input inputMode="decimal" value={value} maxLength={40} onChange={(event) => onChange(event.target.value)} />
  }
  if (question.kind === 'code') {
    // Sprint 95: codice di verifica che il sito ha mandato per email o SMS.
    // Non va al modello AI e non si salva tra le risposte standard.
    return (
      <Input
        autoComplete="one-time-code"
        value={value}
        maxLength={20}
        onChange={(event) => onChange(event.target.value)}
        data-testid="application-question-code"
      />
    )
  }
  return <Textarea value={value} maxLength={1000} rows={3} onChange={(event) => onChange(event.target.value)} />
}

// Sprint 95: ora entro cui rispondere quando il sito tiene aperta la pagina
// del modulo (codice di verifica, sessione aperta).
function liveTime(application, lang) {
  if (!application.live_until) return ''
  return new Date(application.live_until).toLocaleTimeString(lang === 'en' ? 'en-GB' : 'it-IT', { hour: '2-digit', minute: '2-digit' })
}

export function QuestionsView({ application, busy, onSubmit }) {
  const { t, lang } = useLanguage()
  const navigate = useNavigate()
  const questions = application.pending_questions || []
  const [values, setValues] = useState({})
  const [save, setSave] = useState(true)
  const answerable = questions.filter((question) => question.kind !== 'cover_letter')
  const savable = answerable.filter((question) => question.kind !== 'code')
  const until = liveTime(application, lang)
  const needsCover = questions.some((question) => question.kind === 'cover_letter')
  const coverReady = Boolean(application.job.cover_letter_pdf_url)
  const complete = answerable.every((question) => (values[question.id] || '').trim()) && (!needsCover || coverReady)

  function submit() {
    onSubmit({
      answers: answerable.map((question) => ({ id: question.id, answer: (values[question.id] || '').trim() })),
      save: save ? savable.map((question) => question.id) : [],
    })
  }

  return (
    <>
      <p className="text-[15px] text-foreground" data-testid="application-questions-intro">
        {(questions.length === 1 ? t('applications.questionsIntroOne') : t('applications.questionsIntroMany')).replace('{count}', questions.length)}
      </p>
      {questions.map((question) => (
        <section key={question.id} className="flex flex-col gap-3 rounded-card border border-border bg-card p-4 shadow-card" data-testid="application-question">
          {question.kind === 'cover_letter' ? (
            <>
              <h2 className="text-base font-bold text-foreground">{t('applications.questionCoverTitle')}</h2>
              <p className="text-sm text-muted-foreground">{coverReady ? t('applications.questionCoverReady') : t('applications.questionCoverText')}</p>
              {coverReady ? null : (
                <Button variant="secondary" className="self-start" onClick={() => navigate(`/jobs/${application.job.id}`, { state: { open: 'cover_letter' } })}>
                  {t('applications.coverGenerate')}
                </Button>
              )}
            </>
          ) : (
            <Field
              label={question.label}
              hint={question.kind === 'code' ? t('applications.questionCodeHint').replace('{time}', until) : t('applications.questionRequired')}
            >
              <QuestionInput
                question={question}
                value={values[question.id] || ''}
                onChange={(value) => setValues((current) => ({ ...current, [question.id]: value }))}
              />
            </Field>
          )}
        </section>
      ))}
      {until && !questions.some((question) => question.kind === 'code') ? (
        <p className="text-sm font-semibold text-foreground" data-testid="application-live-until">
          {t('applications.liveAnswerHint').replace('{time}', until)}
        </p>
      ) : null}
      {savable.length ? (
        <label className="flex items-center gap-3 text-[15px] text-foreground">
          <Checkbox checked={save} onCheckedChange={(checked) => setSave(checked === true)} aria-label={t('applications.questionsSave')} />
          <span>{t('applications.questionsSave')}</span>
        </label>
      ) : null}
      <Button size="lg" disabled={busy || !complete} onClick={submit} data-testid="application-questions-submit">
        {t('applications.questionsSubmit')}
      </Button>
      <p className="text-sm text-muted-foreground">{t('applications.questionsNote')}</p>
    </>
  )
}

const SOURCE_KEYS = ['answers', 'profile', 'cv', 'cover_letter', 'user', 'chosen', 'skipped', 'credentials']
const VISIBLE_ROWS = 5

function rowValue(row, t) {
  if (row.source === 'skipped') return t('applications.summarySkipped')
  if (row.kind === 'check') return row.value === 'yes' ? t('applications.yesNo_yes') : t('applications.yesNo_no')
  return row.value
}

export function ReadyView({ application, busy, onSend, onCancel }) {
  const { t, lang } = useLanguage()
  const until = liveTime(application, lang)
  const [all, setAll] = useState(false)
  const rows = application.summary || []
  const visible = all ? rows : rows.slice(0, VISIBLE_ROWS)
  const name = formName(application)
  const pages = Math.max(1, application.progress_page || 1)
  const attachments = rows.some((row) => row.kind === 'upload' && row.source === 'cover_letter')
    ? t('applications.readyAttachmentsBoth')
    : t('applications.readyAttachmentsCv')
  return (
    <>
      <section className="flex flex-col gap-2 rounded-card border border-border bg-card p-4 shadow-card">
        <h2 className="text-base font-bold text-foreground">{t('applications.readyTitle')}</h2>
        <p className="text-sm text-muted-foreground">
          {[name, (pages === 1 ? t('applications.readyPagesOne') : t('applications.readyPagesMany')).replace('{count}', pages), attachments]
            .filter(Boolean)
            .join(' · ')}
        </p>
        {until ? (
          <p className="text-sm font-semibold text-foreground" data-testid="application-live-until">
            {t('applications.liveConfirmHint').replace('{time}', until)}
          </p>
        ) : null}
        {application.form_screenshot_url ? (
          <a
            href={application.form_screenshot_url}
            target="_blank"
            rel="noopener noreferrer"
            className="flex w-fit items-center gap-1 text-[15px] font-semibold text-primary hover:underline"
          >
            <ExternalLink className="h-4 w-4" aria-hidden="true" />
            {t('applications.readyScreenshot')}
          </a>
        ) : null}
      </section>
      <section className="flex flex-col rounded-card border border-border bg-card px-4 pt-3 pb-1 shadow-card" data-testid="application-summary">
        <h2 className="pb-1 text-xs font-bold uppercase tracking-[0.06em] text-muted-foreground">{t('applications.readyWhat')}</h2>
        {visible.map((row) => (
          <div key={row.key} className="flex flex-col gap-1 border-b border-border py-2.5 last:border-b-0" data-testid="application-summary-row">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[13px] text-muted-foreground">{row.kind === 'sign_in' ? t('applications.summarySignIn') : row.label}</span>
              <Badge variant={row.source === 'chosen' || row.source === 'skipped' ? 'wish' : 'neutral'} className="text-[11px]">
                {t(`applications.source_${SOURCE_KEYS.includes(row.source) ? row.source : 'chosen'}`)}
              </Badge>
            </div>
            <p className={row.source === 'skipped' ? 'text-[15px] text-muted-foreground' : 'text-[15px] text-foreground [overflow-wrap:anywhere]'}>
              {rowValue(row, t)}
            </p>
          </div>
        ))}
        {rows.length > VISIBLE_ROWS ? (
          <Button variant="text" className="self-start" onClick={() => setAll((value) => !value)}>
            {all ? t('applications.readyFewer') : t('applications.readyAll').replace('{count}', rows.length)}
          </Button>
        ) : null}
      </section>
      <ActionBar>
        <div className="flex gap-2.5">
          <Button variant="secondary" size="lg" className="min-w-0 flex-1 px-3" disabled={busy} onClick={onCancel}>
            {t('applications.readyCancel')}
          </Button>
          <Button size="lg" className="min-w-0 flex-1 px-3" disabled={busy} onClick={onSend} data-testid="application-send">
            {t('applications.readySend')}
          </Button>
        </div>
      </ActionBar>
    </>
  )
}
