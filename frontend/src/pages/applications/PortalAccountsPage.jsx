import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { KeyRound, Trash2 } from 'lucide-react'
import { useAuth } from '../../auth/AuthContext'
import { useLanguage } from '../../i18n/LanguageContext'
import { deletePortalCredential, fetchPortalCredentials, savePortalCredential } from '../../api/applications'
import { ApiError } from '../../api/client'
import { hasApplications } from '../../utils/plan'
import { formatShortDate } from '../../utils/date'
import { useToast } from '@/components/ToastProvider'
import { SettingsSubpageHeader } from '@/components/settings/SettingsList'
import { Banner } from '@/components/ui/banner'
import { Button } from '@/components/ui/button'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'

// Accessi ai portali (Sprint 95, Parte 4 strada A): l'utente salva utente e
// password dei portali che chiedono un account (Workday, SuccessFactors…).
// Li usa solo il sistema per accedere a quel sito durante la compilazione:
// cifrati sul server, mai all'AI né nei log; la password non torna mai
// indietro dall'API.
function firstError(data) {
  if (!data || typeof data !== 'object') return null
  for (const value of Object.values(data)) {
    if (typeof value === 'string') return value
    if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
  }
  return null
}

export default function PortalAccountsPage() {
  const { t, lang } = useLanguage()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { showToast } = useToast()
  const [data, setData] = useState(null)
  const [error, setError] = useState(false)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState({ host: searchParams.get('host') || '', username: '', password: '' })
  const allowed = hasApplications(user)
  const next = searchParams.get('next')
  const backTo = next && next.startsWith('/applications/') ? next : '/applications'

  useEffect(() => {
    if (!allowed) {
      navigate('/applications', { replace: true })
      return
    }
    fetchPortalCredentials()
      .then(setData)
      .catch(() => setError(true))
  }, [allowed, navigate])

  async function handleSave(event) {
    event.preventDefault()
    setSaving(true)
    try {
      await savePortalCredential(form)
      setForm({ host: '', username: '', password: '' })
      setData(await fetchPortalCredentials())
      showToast(t('applications.portalSaved'))
      if (next) navigate(backTo)
    } catch (err) {
      showToast((err instanceof ApiError && firstError(err.data)) || t('common.genericError'))
    } finally {
      setSaving(false)
    }
  }

  async function handleDelete(id) {
    try {
      await deletePortalCredential(id)
      setData(await fetchPortalCredentials())
      showToast(t('applications.portalDeleted'))
    } catch {
      showToast(t('common.genericError'))
    }
  }

  if (!allowed) return null
  if (error) {
    return (
      <div className="mx-auto max-w-[640px] px-4 py-8">
        <Banner variant="error">{t('common.genericError')}</Banner>
      </div>
    )
  }
  if (!data) {
    return (
      <div className="flex justify-center pt-16">
        <Spinner size={28} />
      </div>
    )
  }

  return (
    <div className="mx-auto flex max-w-[640px] flex-col gap-4 px-4 pt-3 pb-8 lg:pt-6">
      <SettingsSubpageHeader
        title={t('applications.portalTitle')}
        description={t('applications.portalIntro')}
        backTo={backTo}
        backLabel={t('applications.navLink')}
      />
      <Banner variant="note">{t('applications.portalPrivacy')}</Banner>

      {data.credentials.length ? (
        <section className="flex flex-col rounded-card border border-border bg-card px-4 py-1 shadow-card" data-testid="portal-list">
          {data.credentials.map((item) => (
            <div key={item.id} className="flex items-center gap-3 border-b border-border py-3 last:border-b-0" data-testid="portal-row">
              <KeyRound className="h-[18px] w-[18px] shrink-0 text-primary" aria-hidden="true" />
              <div className="flex min-w-0 flex-1 flex-col">
                <span className="text-[15px] font-bold [overflow-wrap:anywhere]">{item.host}</span>
                <span className="text-[13px] text-muted-foreground [overflow-wrap:anywhere]">{item.username}</span>
                <span className={item.last_result === 'rejected' ? 'text-[13px] font-semibold text-destructive-text' : 'text-[13px] text-muted-foreground'}>
                  {item.last_result === 'rejected'
                    ? t('applications.portalRejected')
                    : item.last_used_at
                      ? t('applications.portalUsed').replace('{date}', formatShortDate(item.last_used_at, lang))
                      : t('applications.portalNeverUsed')}
                </span>
              </div>
              <Button variant="text" size="sm" aria-label={t('applications.portalDelete').replace('{host}', item.host)} onClick={() => handleDelete(item.id)}>
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          ))}
        </section>
      ) : (
        <p className="text-sm text-muted-foreground">{t('applications.portalEmpty')}</p>
      )}

      {data.available ? (
        <form className="flex flex-col gap-4 rounded-card border border-border bg-card p-4 shadow-card" onSubmit={handleSave} data-testid="portal-form">
          <h2 className="text-base font-bold text-foreground">{t('applications.portalAdd')}</h2>
          <Field label={t('applications.portalHost')} hint={t('applications.portalHostHint')}>
            <Input value={form.host} maxLength={2000} required autoComplete="off" onChange={(event) => setForm({ ...form, host: event.target.value })} />
          </Field>
          <Field label={t('applications.portalUser')}>
            <Input value={form.username} maxLength={254} required autoComplete="off" onChange={(event) => setForm({ ...form, username: event.target.value })} />
          </Field>
          <Field label={t('applications.portalPassword')} hint={t('applications.portalPasswordHint')}>
            <Input type="password" value={form.password} maxLength={200} required autoComplete="new-password" onChange={(event) => setForm({ ...form, password: event.target.value })} />
          </Field>
          <Button type="submit" size="lg" disabled={saving}>
            {saving ? t('applications.saving') : t('applications.portalSave')}
          </Button>
        </form>
      ) : (
        <Banner variant="note">{t('applications.portalUnavailable')}</Banner>
      )}
    </div>
  )
}
