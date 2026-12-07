import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Plus, X } from 'lucide-react'
import { useAuth } from '../../auth/AuthContext'
import { useLanguage } from '../../i18n/LanguageContext'
import { fetchApplicationAnswers, saveApplicationAnswers } from '../../api/applications'
import { ApiError } from '../../api/client'
import { hasApplications } from '../../utils/plan'
import { useToast } from '@/components/ToastProvider'
import { SettingsSubpageHeader } from '@/components/settings/SettingsList'
import { ActionBar } from '@/components/ui/action-bar'
import { Banner } from '@/components/ui/banner'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { SegmentedControl } from '@/components/ui/segmented'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import {
  MAX_CUSTOM_ANSWERS,
  MAX_LINKS,
  MAX_WORK_AUTHORIZATIONS,
  RELOCATION,
  TRAVEL,
  WORK_AUTH_STATUSES,
  WORK_MODES,
  YES_NO,
} from './answerOptions'

// Risposte standard (Sprint 90, SPEC-DELTA A31, mockup `risposte-standard`):
// si compilano una volta e si usano in ogni candidatura. Obbligatori:
// permesso di lavoro, visto, RAL attesa, preavviso, trasferimento. I dati
// sensibili si mostrano e si salvano solo con il consenso esplicito; senza,
// in ogni candidatura vale "Preferisco non rispondere" (la revoca li cancella).
const TEXT_FIELDS = ['expected_salary', 'current_salary', 'notice_period', 'address', 'driving_license', 'how_heard']
const SENSITIVE_TEXT = ['eeo_gender', 'eeo_ethnicity', 'eeo_disability', 'eeo_veteran']

function toForm(data) {
  return {
    ...data,
    work_authorizations: data.work_authorizations?.length ? data.work_authorizations : [{ country: '', status: 'yes' }],
    links: data.links?.length ? data.links : [''],
    custom_answers: data.custom_answers || [],
    sensitive_consent: Boolean(data.has_sensitive_consent),
  }
}

function toPayload(form) {
  const payload = {
    work_authorizations: form.work_authorizations
      .map((item) => ({ country: item.country.trim(), status: item.status }))
      .filter((item) => item.country),
    links: form.links.map((link) => link.trim()).filter(Boolean),
    custom_answers: form.custom_answers
      .map((item) => ({ question: item.question.trim(), answer: item.answer.trim() }))
      .filter((item) => item.question),
    visa_sponsorship: form.visa_sponsorship || '',
    relocation: form.relocation || '',
    travel: form.travel || '',
    preferred_work_mode: form.preferred_work_mode || '',
    future_selections_consent: form.future_selections_consent || '',
    sensitive_consent: form.sensitive_consent,
  }
  TEXT_FIELDS.forEach((field) => {
    payload[field] = (form[field] || '').trim()
  })
  if (form.sensitive_consent) {
    payload.protected_category = form.protected_category || ''
    SENSITIVE_TEXT.forEach((field) => {
      payload[field] = (form[field] || '').trim()
    })
  }
  return payload
}

function firstError(data) {
  if (!data || typeof data !== 'object') return null
  for (const value of Object.values(data)) {
    if (typeof value === 'string') return value
    if (Array.isArray(value)) {
      for (const item of value) {
        const found = typeof item === 'string' ? item : firstError(item)
        if (found) return found
      }
    } else {
      const found = firstError(value)
      if (found) return found
    }
  }
  return null
}

function ChoiceSelect({ id, value, onChange, options, prefix, label, placeholder }) {
  const { t } = useLanguage()
  return (
    <Select value={value || undefined} onValueChange={onChange}>
      <SelectTrigger id={id} aria-label={label}>
        <SelectValue placeholder={placeholder || t('applications.choose')} />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option} value={option}>
            {t(`applications.${prefix}_${option}`)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

function Group({ title, children, testId }) {
  return (
    <section className="flex flex-col gap-4 rounded-card border border-border bg-card p-4 shadow-card" data-testid={testId}>
      {title ? <h2 className="text-base font-bold text-foreground">{title}</h2> : null}
      {children}
    </section>
  )
}

export default function AnswersPage() {
  const { t } = useLanguage()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { showToast } = useToast()
  const [form, setForm] = useState(null)
  const [error, setError] = useState(false)
  const [saving, setSaving] = useState(false)
  const allowed = hasApplications(user)
  const next = searchParams.get('next')
  const backTo = next && next.startsWith('/applications/') ? next : '/applications'

  useEffect(() => {
    if (!allowed) {
      navigate('/applications', { replace: true })
      return
    }
    fetchApplicationAnswers()
      .then((data) => setForm(toForm(data)))
      .catch(() => setError(true))
  }, [allowed, navigate])

  const set = (field) => (value) => setForm((current) => ({ ...current, [field]: value }))
  const setListItem = (field, index, patch) =>
    setForm((current) => ({
      ...current,
      [field]: current[field].map((item, i) => (i === index ? (typeof patch === 'string' ? patch : { ...item, ...patch }) : item)),
    }))
  const removeListItem = (field, index) =>
    setForm((current) => ({ ...current, [field]: current[field].filter((_, i) => i !== index) }))
  const addListItem = (field, item) => setForm((current) => ({ ...current, [field]: [...current[field], item] }))

  async function handleSave() {
    setSaving(true)
    try {
      const saved = await saveApplicationAnswers(toPayload(form))
      setForm(toForm(saved))
      showToast(saved.is_complete ? t('applications.answersSaved') : t('applications.answersSavedIncomplete'))
      navigate(backTo)
    } catch (err) {
      showToast((err instanceof ApiError && firstError(err.data)) || t('common.genericError'))
    } finally {
      setSaving(false)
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
  if (!form) {
    return (
      <div className="flex justify-center pt-16">
        <Spinner size={28} />
      </div>
    )
  }

  return (
    <div className="mx-auto flex max-w-[640px] flex-col gap-4 px-4 pt-3 pb-8 lg:pt-6">
      <SettingsSubpageHeader
        title={t('applications.answersTitle')}
        description={t('applications.answersIntro')}
        backTo={backTo}
        backLabel={t('applications.navLink')}
      />

      <Group title={t('applications.groupRequired')} testId="answers-required">
        <div className="flex flex-col gap-2">
          <Label>{t('applications.fieldWorkAuth')}</Label>
          {form.work_authorizations.map((item, index) => (
            <div key={index} className="flex min-w-0 flex-wrap gap-2">
              <Input
                value={item.country}
                maxLength={100}
                placeholder={t('applications.countryPlaceholder')}
                aria-label={t('applications.countryLabel')}
                onChange={(event) => setListItem('work_authorizations', index, { country: event.target.value })}
                className="min-w-0 flex-1 basis-40"
              />
              <div className="flex min-w-0 flex-1 basis-40 gap-2">
                <ChoiceSelect
                  value={item.status}
                  onChange={(value) => setListItem('work_authorizations', index, { status: value })}
                  options={WORK_AUTH_STATUSES}
                  prefix="workAuth"
                  label={t('applications.workAuthLabel')}
                />
                {form.work_authorizations.length > 1 ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    className="shrink-0"
                    aria-label={t('common.removeItem').replace('{item}', item.country || t('applications.countryLabel'))}
                    onClick={() => removeListItem('work_authorizations', index)}
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </Button>
                ) : null}
              </div>
            </div>
          ))}
          {form.work_authorizations.length < MAX_WORK_AUTHORIZATIONS ? (
            <Button variant="text" size="sm" className="self-start" onClick={() => addListItem('work_authorizations', { country: '', status: 'yes' })}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {t('applications.addCountry')}
            </Button>
          ) : null}
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>{t('applications.fieldVisa')}</Label>
          <SegmentedControl
            name="visa"
            label={t('applications.fieldVisa')}
            value={form.visa_sponsorship}
            onChange={set('visa_sponsorship')}
            options={YES_NO.map((value) => ({ value, label: t(`applications.yesNo_${value}`) }))}
          />
        </div>
        <Field label={t('applications.fieldExpectedSalary')}>
          <Input value={form.expected_salary} maxLength={80} onChange={(event) => set('expected_salary')(event.target.value)} />
        </Field>
        <Field label={t('applications.fieldCurrentSalary')} hint={t('applications.optional')}>
          <Input value={form.current_salary} maxLength={80} onChange={(event) => set('current_salary')(event.target.value)} />
        </Field>
        <Field label={t('applications.fieldNoticePeriod')}>
          <Input
            value={form.notice_period}
            maxLength={80}
            placeholder={t('applications.noticePlaceholder')}
            onChange={(event) => set('notice_period')(event.target.value)}
          />
        </Field>
        <div className="flex flex-col gap-1.5">
          <Label>{t('applications.fieldRelocation')}</Label>
          <SegmentedControl
            name="relocation"
            label={t('applications.fieldRelocation')}
            value={form.relocation}
            onChange={set('relocation')}
            options={RELOCATION.map((value) => ({ value, label: t(`applications.relocation_${value}`) }))}
          />
        </div>
      </Group>

      <Group title={t('applications.groupOther')} testId="answers-other">
        <Field label={t('applications.fieldTravel')}>
          <ChoiceSelect value={form.travel} onChange={set('travel')} options={TRAVEL} prefix="travel" label={t('applications.fieldTravel')} />
        </Field>
        <Field label={t('applications.fieldWorkMode')}>
          <ChoiceSelect
            value={form.preferred_work_mode}
            onChange={set('preferred_work_mode')}
            options={WORK_MODES}
            prefix="workMode"
            label={t('applications.fieldWorkMode')}
          />
        </Field>
        <div className="flex flex-col gap-2">
          <Label>{t('applications.fieldLinks')}</Label>
          {form.links.map((link, index) => (
            <div key={index} className="flex gap-2">
              <Input
                type="url"
                inputMode="url"
                value={link}
                maxLength={300}
                placeholder="https://"
                aria-label={t('applications.fieldLinks')}
                onChange={(event) => setListItem('links', index, event.target.value)}
              />
              {form.links.length > 1 ? (
                <Button
                  variant="ghost"
                  size="icon"
                  className="shrink-0"
                  aria-label={t('common.removeItem').replace('{item}', link || t('applications.rowLink'))}
                  onClick={() => removeListItem('links', index)}
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </Button>
              ) : null}
            </div>
          ))}
          {form.links.length < MAX_LINKS ? (
            <Button variant="text" size="sm" className="self-start" onClick={() => addListItem('links', '')}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {t('applications.addLink')}
            </Button>
          ) : null}
        </div>
        <Field label={t('applications.fieldAddress')}>
          <Input value={form.address} maxLength={255} autoComplete="street-address" onChange={(event) => set('address')(event.target.value)} />
        </Field>
        <Field label={t('applications.fieldDrivingLicense')}>
          <Input value={form.driving_license} maxLength={60} onChange={(event) => set('driving_license')(event.target.value)} />
        </Field>
        <Field label={t('applications.fieldHowHeard')}>
          <Input value={form.how_heard} maxLength={100} onChange={(event) => set('how_heard')(event.target.value)} />
        </Field>
        <div className="flex flex-col gap-1.5">
          <Label>{t('applications.fieldFutureConsent')}</Label>
          <SegmentedControl
            name="future-consent"
            label={t('applications.fieldFutureConsent')}
            value={form.future_selections_consent}
            onChange={set('future_selections_consent')}
            options={YES_NO.map((value) => ({ value, label: t(`applications.yesNo_${value}`) }))}
          />
        </div>
        <div className="flex flex-col gap-2">
          <Label>{t('applications.fieldCustom')}</Label>
          {form.custom_answers.map((item, index) => (
            <div key={index} className="flex flex-col gap-2 rounded-field bg-tint p-3">
              <div className="flex gap-2">
                <Input
                  value={item.question}
                  maxLength={300}
                  placeholder={t('applications.customQuestion')}
                  aria-label={t('applications.customQuestion')}
                  onChange={(event) => setListItem('custom_answers', index, { question: event.target.value })}
                />
                <Button
                  variant="ghost"
                  size="icon"
                  className="shrink-0"
                  aria-label={t('common.removeItem').replace('{item}', item.question || t('applications.customQuestion'))}
                  onClick={() => removeListItem('custom_answers', index)}
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
              <Textarea
                value={item.answer}
                maxLength={1000}
                rows={2}
                placeholder={t('applications.customAnswer')}
                aria-label={t('applications.customAnswer')}
                onChange={(event) => setListItem('custom_answers', index, { answer: event.target.value })}
              />
            </div>
          ))}
          {form.custom_answers.length < MAX_CUSTOM_ANSWERS ? (
            <Button variant="text" size="sm" className="self-start" onClick={() => addListItem('custom_answers', { question: '', answer: '' })}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {t('applications.addCustom')}
            </Button>
          ) : null}
        </div>
      </Group>

      <Group testId="answers-sensitive">
        <div className="flex items-baseline justify-between gap-3">
          <h2 className="text-base font-bold text-foreground">{t('applications.groupSensitive')}</h2>
          <span className="text-[13px] text-muted-foreground">{t('applications.optional')}</span>
        </div>
        <p className="text-sm leading-normal text-muted-foreground">{t('applications.sensitiveText')}</p>
        <label className="flex items-start gap-3 text-[15px] leading-snug text-foreground">
          <Checkbox
            checked={form.sensitive_consent}
            onCheckedChange={(checked) => set('sensitive_consent')(checked === true)}
            aria-label={t('applications.sensitiveConsent')}
          />
          <span>{t('applications.sensitiveConsent')}</span>
        </label>
        {form.sensitive_consent ? (
          <div className="flex flex-col gap-4" data-testid="answers-sensitive-fields">
            <Field label={t('applications.fieldProtected')}>
              <ChoiceSelect
                value={form.protected_category}
                onChange={set('protected_category')}
                options={YES_NO}
                prefix="yesNo"
                label={t('applications.fieldProtected')}
                placeholder={t('applications.preferNot')}
              />
            </Field>
            {[
              ['eeo_gender', 'fieldGender'],
              ['eeo_ethnicity', 'fieldEthnicity'],
              ['eeo_disability', 'fieldDisability'],
              ['eeo_veteran', 'fieldVeteran'],
            ].map(([field, labelKey]) => (
              <Field key={field} label={t(`applications.${labelKey}`)}>
                <Input value={form[field] || ''} maxLength={60} placeholder={t('applications.preferNot')} onChange={(event) => set(field)(event.target.value)} />
              </Field>
            ))}
          </div>
        ) : form.has_sensitive_consent ? (
          <Banner variant="note">{t('applications.sensitiveRevokeHint')}</Banner>
        ) : null}
      </Group>

      <ActionBar>
        <Button size="lg" disabled={saving} onClick={handleSave}>
          {saving ? t('applications.saving') : t('applications.save')}
        </Button>
      </ActionBar>
    </div>
  )
}
