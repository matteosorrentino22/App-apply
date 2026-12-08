import { useState } from 'react'
import { Building2, ExternalLink, Link2, Zap } from 'lucide-react'
import { useLanguage } from '../../i18n/LanguageContext'
import { Button } from '@/components/ui/button'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'

// Link al modulo dell'azienda (Sprint 92, SPEC-DELTA A35; mockup
// `candidatura-serve-link`, `candidatura-serve-link-errore`,
// `candidature-lista-automatica`, `candidatura-modulo-trovato`).

// Bollino "Automatica": modulo trovato senza account (colori della scheda).
export function AutomaticBadge() {
  const { t } = useLanguage()
  return (
    <span
      className="inline-flex w-fit items-center gap-1 whitespace-nowrap rounded-full bg-[#2b2317] px-2.5 py-[3px] text-[11px] font-bold text-[#f3e1b8]"
      data-testid="automatic-badge"
    >
      <Zap className="h-3 w-3" aria-hidden="true" />
      {t('applications.automatic')}
    </span>
  )
}

function isLinkedin(url) {
  return /(^|\.|\/\/)linkedin\.|lnkd\.in/i.test(url)
}

export function NeedsLinkView({ application, busy, onUseLink, onByHand }) {
  const { t } = useLanguage()
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const steps = ['needsLinkStep1', 'needsLinkStep2', 'needsLinkStep3']

  async function submit(event) {
    event.preventDefault()
    const value = url.trim()
    if (!value) {
      setError(t('applications.linkEmpty'))
      return
    }
    if (isLinkedin(value)) {
      setError(t('applications.linkIsLinkedin'))
      return
    }
    setError(await onUseLink(value))
  }

  const careersHost = hostOf(application.careers_url)
  const linkField = (
    <Field label={t('applications.formLinkLabel')} error={error}>
      <div className="relative">
        <Link2 className="pointer-events-none absolute top-1/2 left-3 h-5 w-5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input
          type="url"
          inputMode="url"
          autoComplete="off"
          className="pl-10"
          placeholder={t('applications.formLinkPlaceholder')}
          value={url}
          maxLength={2000}
          onChange={(event) => {
            setUrl(event.target.value)
            setError('')
          }}
          aria-label={t('applications.formLinkLabel')}
          data-testid="form-link-input"
        />
      </div>
    </Field>
  )

  return (
    <form className="flex flex-col gap-4" onSubmit={submit} data-testid="application-needs-link" noValidate>
      <p className="text-base leading-snug text-foreground">
        {t('applications.needsLinkLead')} <strong>{t('applications.needsLinkFoundPaste')}</strong>
        {t('applications.needsLinkFoundTail')}
      </p>
      {careersHost ? (
        // Sprint 93 (`candidatura-serve-link-sito`): sito carriere noto.
        <section className="flex flex-col gap-3.5 rounded-card border border-border bg-card p-4 shadow-card" data-testid="careers-site">
          <h2 className="text-xs font-bold uppercase tracking-[0.06em] text-muted-foreground">{t('applications.careersSiteTitle')}</h2>
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-primary-soft text-primary">
              <Building2 className="h-[18px] w-[18px]" aria-hidden="true" />
            </span>
            <span className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="text-[15px] font-bold text-foreground">{t('applications.careersSiteJobs')}</span>
              <span className="truncate text-[13px] text-muted-foreground" data-testid="careers-site-host">{careersHost}</span>
            </span>
          </div>
          <Button asChild size="lg">
            <a href={application.careers_url} target="_blank" rel="noopener noreferrer" data-testid="open-careers-site">
              <ExternalLink className="h-4 w-4" aria-hidden="true" />
              {t('applications.openCareersSite')}
            </a>
          </Button>
          {application.job.apply_url ? (
            <Button asChild variant="text" size="sm" className="self-center text-sm">
              <a href={application.job.apply_url} target="_blank" rel="noopener noreferrer">
                {t('applications.orOpenOnLinkedin')}
              </a>
            </Button>
          ) : null}
        </section>
      ) : null}
      <section className="flex flex-col gap-4 rounded-card border border-border bg-card p-4 shadow-card">
        {careersHost ? null : (
          <>
            <h2 className="text-xs font-bold uppercase tracking-[0.06em] text-muted-foreground">{t('applications.needsLinkHow')}</h2>
            <ol className="flex flex-col gap-3">
              {steps.map((key, index) => (
                <li key={key} className="flex items-start gap-3">
                  <span
                    className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary-soft text-xs font-bold text-primary"
                    aria-hidden="true"
                  >
                    {index + 1}
                  </span>
                  <span className="text-[15px] leading-snug text-foreground">{t(`applications.${key}`)}</span>
                </li>
              ))}
            </ol>
            {application.job.apply_url ? (
              <Button asChild variant="secondary">
                <a href={application.job.apply_url} target="_blank" rel="noopener noreferrer">
                  <ExternalLink className="h-4 w-4" aria-hidden="true" />
                  {t('applications.openOnLinkedin')}
                </a>
              </Button>
            ) : null}
          </>
        )}
        {linkField}
        <p className="text-[13px] leading-snug text-muted-foreground">{t('applications.postingLinkHint')}</p>
      </section>
      <Button type="submit" size="lg" disabled={busy}>
        {t('applications.useThisLink')}
      </Button>
      <Button type="button" variant="text" className="self-center" disabled={busy} onClick={onByHand}>
        {t('applications.doItByHandMyself')}
      </Button>
    </form>
  )
}

function hostOf(url) {
  try {
    return url ? new URL(url).hostname : ''
  } catch {
    return ''
  }
}

// Testo del primo passo "Modulo sul sito dell'azienda" (cercato, in
// controllo, trovato).
export function FormLinkStepText({ application }) {
  const { t } = useLanguage()
  if (application.link_state === 'searching') {
    return <p className="text-sm text-muted-foreground" data-testid="form-link-searching">{t('applications.formSearchingText')}</p>
  }
  if (application.link_state === 'checking') {
    return <p className="text-sm text-muted-foreground" data-testid="form-link-checking">{t('applications.formCheckingText')}</p>
  }
  const name = application.ats
  return (
    <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]" data-testid="form-link-found">
      {t('applications.formFoundText')} {name ? <strong className="text-foreground">{name}</strong> : null}
      {name ? ' · ' : null}
      {application.form_host}
      {application.form_url ? (
        <>
          {' · '}
          <a href={application.form_url} target="_blank" rel="noopener noreferrer" className="font-semibold text-primary hover:underline">
            {t('applications.formFoundOpen')}
          </a>
        </>
      ) : null}
    </p>
  )
}
