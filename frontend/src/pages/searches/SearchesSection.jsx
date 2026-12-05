import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, Info, Lock, Pencil, Plus, Star, Trash2 } from 'lucide-react'
import { useAuth } from '../../auth/AuthContext'
import { useLanguage } from '../../i18n/LanguageContext'
import {
  activateSearch,
  createSearch,
  deactivateSearch,
  deleteSearch,
  fetchJobWish,
  fetchSearchLimits,
  fetchSearches,
  updateSearch,
} from '../../api/searches'
import { countryLabel } from '../../utils/countries'
import { ApiError } from '../../api/client'
import { useToast } from '@/components/ToastProvider'
import CityChipsField from '@/components/CityChipsField'
import AutoCollectionRow from '@/components/searches/AutoCollectionRow'
import ItemsListField from '@/components/searches/ItemsListField'
import { SettingsGroup, SettingsRow } from '@/components/settings/SettingsList'
import { Badge } from '@/components/ui/badge'
import { Banner } from '@/components/ui/banner'
import { Button, buttonVariants } from '@/components/ui/button'
import { EmptyState } from '@/components/ui/empty-state'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Modal, ModalActions, ModalContent, ModalDescription, ModalTitle } from '@/components/ui/modal'
import { SegmentedControl } from '@/components/ui/segmented'
import { Sheet, SheetBody, SheetContent, SheetFooter, SheetHeader } from '@/components/ui/sheet'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

// Sezione Ricerche (Sprint 87, SPEC-DELTA A21–A23, mockup
// `ricerche-sezione-pro`, `ricerche-sezione-free`, `ricerche-limite-5`,
// `ricerca-ruolo-pro`, `ricerca-azienda-pro`, `ricerca-ruolo-free`): 4ª voce
// della barra, con il riquadro sul tetto giornaliero di job valutati,
// raccolta automatica e Lavoro dei desideri (Pro; bloccati per i Free),
// ricerche compatte (lista ordinata di ruoli o aziende, città o tutto il
// paese) con il loro tetto di job per raccolta. Tutti i numeri arrivano da
// `/api/search-limits/` (dal `.env` del server). Prima la pagina era
// /settings/searches (Sprint 78).

const EMPTY_SEARCH = { search_type: 'job_role', name: '', items: [], country: '', cities: [], whole_country: false, work_mode: '' }
const WORK_MODES = ['', 'remote', 'hybrid', 'on_site']

function errorText(err, t) {
  return err instanceof ApiError && err.data?.detail ? err.data.detail : t('common.genericError')
}

function ProBadge() {
  return (
    <Badge variant="primary" className="gap-1 bg-primary text-primary-foreground">
      <Lock className="h-3 w-3" aria-hidden="true" />
      PRO
    </Badge>
  )
}

function SearchSheet({ open, onOpenChange, title, submitLabel, initial, onSubmit, limits }) {
  const { t } = useLanguage()
  const { user } = useAuth()
  const isPro = user?.plan === 'pro'
  const [form, setForm] = useState(initial)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const draft = useRef('')

  // Solo all'apertura: `initial` cambia identità a ogni render del genitore.
  useEffect(() => {
    if (open) {
      setForm(initial)
      setError('')
      draft.current = ''
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const isCompany = form.search_type === 'company'
  const maxItems = (isCompany ? limits?.max_company_items : limits?.max_role_items) || 1
  const maxResults = (isCompany ? limits?.company_max_results : limits?.role_max_results) || 0
  const typeKey = isCompany ? 'Company' : 'Role'

  async function handleSubmit(event) {
    event.preventDefault()
    const pending = draft.current.trim()
    const items = pending && form.items.length < maxItems && !form.items.some((i) => i.toLowerCase() === pending.toLowerCase())
      ? [...form.items, pending]
      : form.items
    setBusy(true)
    setError('')
    try {
      await onSubmit({ ...form, items })
      onOpenChange(false)
    } catch (err) {
      setError(errorText(err, t))
    } finally {
      setBusy(false)
    }
  }

  const where = (
    <div className="flex flex-col gap-1.5">
      <p className="flex items-center gap-2 text-[13px] font-semibold text-label" aria-hidden="true">
        {t('searches.where')}
        {limits?.whole_country ? null : <ProBadge />}
      </p>
      <SegmentedControl
        name="search-where"
        label={t('searches.where')}
        value={form.whole_country ? 'country' : 'cities'}
        onChange={(value) => limits?.whole_country && setForm({ ...form, whole_country: value === 'country' })}
        options={[
          { value: 'cities', label: t('searches.whereCities') },
          { value: 'country', label: t('searches.whereCountry'), disabled: !limits?.whole_country },
        ]}
      />
    </div>
  )

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent>
        <SheetHeader title={title} />
        <form id="search-form" onSubmit={handleSubmit} className="contents">
          <SheetBody className="pt-3">
            {error ? <Banner variant="error">{error}</Banner> : null}
            <div className="flex flex-col gap-1.5">
              <p className="text-[13px] font-semibold text-label" aria-hidden="true">
                {t('account.searchTypeLabel')}
              </p>
              <SegmentedControl
                name="search-type"
                label={t('account.searchTypeLabel')}
                value={form.search_type}
                onChange={(search_type) => setForm({ ...form, search_type })}
                options={[
                  { value: 'job_role', label: t('account.searchType_job_role') },
                  { value: 'company', label: t('account.searchType_company') },
                ]}
              />
            </div>
            <Field label={t('searches.name')} hint={t('searches.nameHint')}>
              <Input
                id="search-name"
                value={form.name}
                maxLength={100}
                placeholder={form.items[0] || ''}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
              />
            </Field>
            <ItemsListField
              id="search-items"
              label={t(`searches.items${typeKey}`)}
              items={form.items}
              max={maxItems}
              onChange={(items) => setForm({ ...form, items })}
              onDraft={(value) => {
                draft.current = value
              }}
              addLabel={t(`searches.add${typeKey}`)}
              placeholder={t(`searches.add${typeKey}`)}
            />
            <Banner variant="note" icon={Info}>
              <span data-testid="search-cap-hint">
                {t(`searches.capHint${typeKey}`).replace('{max}', maxResults)}
              </span>
            </Banner>
            <CityChipsField
              idPrefix="search"
              country={form.country}
              onCountryChange={(country) => setForm({ ...form, country, cities: [] })}
              cities={form.cities}
              onCitiesChange={(cities) => setForm({ ...form, cities })}
              maxCities={limits?.max_cities_per_search || 1}
              between={where}
              hideCities={form.whole_country}
              hint={form.whole_country ? t('searches.wholeCountryHint') : t('searches.radiusHint')}
            />
            <div className="flex flex-col gap-1.5">
              <p className="flex items-center gap-2 text-[13px] font-semibold text-label" aria-hidden="true">
                {t('searches.workMode')}
                {isPro ? null : <ProBadge />}
              </p>
              <div className={isPro ? '' : 'pointer-events-none'}>
                <SegmentedControl
                  name="search-work-mode"
                  label={t('searches.workMode')}
                  disabled={!isPro}
                  value={form.work_mode || ''}
                  onChange={(work_mode) => isPro && setForm({ ...form, work_mode })}
                  options={WORK_MODES.map((value) => ({ value, label: t(`searches.workMode_${value || 'any'}`) }))}
                />
              </div>
              <p className="text-[13px] leading-snug text-muted-foreground">
                {isPro
                  ? t('searches.workModeHint')
                  : t('searches.freeUpgradeHint')
                      .replace('{roles}', limits?.pro_max_role_items ?? 5)
                      .replace('{companies}', limits?.pro_max_company_items ?? 20)
                      .replace('{cities}', limits?.pro_max_cities_per_search ?? 10)}
              </p>
            </div>
          </SheetBody>
          <SheetFooter>
            <Button type="submit" size="lg" form="search-form" disabled={busy}>
              {submitLabel}
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  )
}

function itemsText(items, t) {
  if (items.length <= 3) return items.join(', ')
  return t('searches.itemsMore').replace('{items}', items.slice(0, 3).join(', ')).replace('{count}', items.length - 3)
}

function placeText(search, lang, t) {
  const country = countryLabel(search.country, lang)
  if (search.whole_country) return t('searches.wholeCountryLabel').replace('{country}', country)
  const cities = search.cities || []
  const shown = cities.slice(0, 3).join(', ') + (cities.length > 3 ? ` +${cities.length - 3}` : '')
  return `${shown} · ${country}`
}

function SearchCard({ search, busy, onToggle, onEdit, onDelete }) {
  const { t, lang } = useLanguage()
  return (
    <article className="flex flex-col gap-3 rounded-card border border-border bg-card p-4 shadow-card" data-testid="search-card">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1.5">
          <span className="flex flex-wrap gap-1.5">
            <Badge variant="neutral" className="text-xs">
              {t(`account.searchType_${search.search_type}`)}
            </Badge>
            {search.work_mode ? (
              <Badge variant="neutral" className="text-xs">
                {t(`searches.workMode_${search.work_mode}`)}
              </Badge>
            ) : null}
          </span>
          <p className="break-words text-[17px] font-bold leading-tight text-foreground">{search.label}</p>
          <p className="break-words text-[15px] text-foreground">{itemsText(search.items || [], t)}</p>
          <p className="break-words text-[15px] text-muted-foreground">{placeText(search, lang, t)}</p>
          <p className="text-[13px] font-semibold text-muted-foreground">
            {t('searches.upToJobs').replace('{max}', search.max_results)}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <Switch
            checked={search.is_active}
            disabled={busy}
            label={t('settings.searchToggleLabel').replace('{name}', search.label)}
            onCheckedChange={() => onToggle(search)}
          />
          <span className="text-xs font-semibold text-muted-foreground">
            {search.is_active ? t('searches.active') : t('searches.inactive')}
          </span>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2.5">
        <Button variant="secondary" disabled={busy} onClick={() => onEdit(search)}>
          <Pencil className="h-4 w-4" aria-hidden="true" />
          {t('account.edit')}
        </Button>
        <Button variant="secondary" className="text-destructive-text" disabled={busy} onClick={() => onDelete(search)}>
          <Trash2 className="h-4 w-4" aria-hidden="true" />
          {t('account.delete')}
        </Button>
      </div>
    </article>
  )
}

function WishRow({ isPro }) {
  const { t } = useLanguage()
  const [wish, setWish] = useState(null)
  useEffect(() => {
    if (isPro) fetchJobWish().then(setWish).catch(() => setWish(null))
  }, [isPro])
  const subtitle = !isPro
    ? t('searches.wishFreeHint')
    : !wish?.exists
      ? t('settings.wishNotSet')
      : `${wish.is_active ? t('settings.wishOn') : t('settings.wishOff')} · ${wish.cities.join(', ')} · ${t('searches.wishExtra')}`
  return (
    <SettingsRow
      icon={Star}
      title={
        <span className="flex flex-wrap items-center gap-2">
          {t('wish.title')}
          {isPro ? null : (
            <Badge variant="neutral" className="gap-1 text-xs">
              <Lock className="h-3 w-3" aria-hidden="true" />
              PRO
            </Badge>
          )}
        </span>
      }
      subtitle={subtitle}
      to="/searches/wish"
      testId="settings-wish"
    />
  )
}

function FreeUpsell({ limits }) {
  const { t } = useLanguage()
  const points = [
    t('searches.upsell1').replace('{max}', limits?.pro_max_active ?? 5).replace('{free}', limits?.max_active ?? 1),
    t('searches.upsell2')
      .replace('{roles}', limits?.pro_max_role_items ?? 5)
      .replace('{companies}', limits?.pro_max_company_items ?? 20)
      .replace('{cities}', limits?.pro_max_cities_per_search ?? 10),
    t('searches.upsell3').replace('{max}', limits?.pro_daily_scored ?? 150).replace('{free}', limits?.daily_scored ?? 30),
    t('searches.upsell4'),
  ]
  return (
    <section className="flex flex-col gap-3 rounded-card border border-border bg-card p-4 shadow-card" data-testid="searches-upsell">
      <p className="flex items-center gap-2 text-[15px] font-bold text-foreground">
        <ProBadge />
        {t('searches.upsellTitle')}
      </p>
      <ul className="flex flex-col gap-1.5 text-[15px] text-foreground">
        {points.map((point) => (
          <li key={point} className="flex gap-2">
            <Check className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {point}
          </li>
        ))}
      </ul>
      <Link to="/settings/limits" className={cn(buttonVariants({ size: 'lg' }), 'w-full')}>
        {t('wish.discoverPro')}
      </Link>
    </section>
  )
}

export default function SearchesSection() {
  const { t } = useLanguage()
  const { user } = useAuth()
  const { showToast } = useToast()
  const isPro = user?.plan === 'pro'
  const [searches, setSearches] = useState(null)
  const [error, setError] = useState('')
  const [limitNotice, setLimitNotice] = useState(false)
  const [busyId, setBusyId] = useState(null)
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [limits, setLimits] = useState(null)

  function refreshLimits() {
    fetchSearchLimits().then(setLimits).catch(() => {})
  }

  useEffect(() => {
    refreshLimits()
    fetchSearches()
      .then(setSearches)
      .catch(() => {
        setSearches([])
        showToast(t('common.genericError'))
      })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function replace(updated) {
    setSearches((current) => current.map((s) => (s.id === updated.id ? updated : s)))
  }

  async function handleToggle(search) {
    setError('')
    setLimitNotice(false)
    // A21: avviso quando si prova ad attivare una ricerca oltre il massimale.
    if (!search.is_active && limits && limits.active >= limits.max_active) {
      setLimitNotice(true)
      return
    }
    setBusyId(search.id)
    try {
      replace(search.is_active ? await deactivateSearch(search.id) : await activateSearch(search.id))
    } catch (err) {
      setError(errorText(err, t))
    } finally {
      setBusyId(null)
      refreshLimits()
    }
  }

  async function handleCreate(form) {
    const created = await createSearch(form)
    setSearches((current) => [...current, created])
    showToast(t('settings.searchCreatedToast'))
    refreshLimits()
  }

  async function handleUpdate(form) {
    replace(await updateSearch(editing.id, form))
    refreshLimits()
  }

  async function handleDelete() {
    const search = deleting
    setBusyId(search.id)
    try {
      await deleteSearch(search.id)
      setSearches((current) => current.filter((s) => s.id !== search.id))
      setDeleting(null)
      refreshLimits()
    } catch {
      showToast(t('common.genericError'))
    } finally {
      setBusyId(null)
    }
  }

  const canCreate = limits ? limits.saved < limits.max_saved : false
  const single = limits?.max_saved === 1
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-4 px-4 pb-6 pt-5 lg:pt-8">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-[28px] font-bold leading-tight tracking-[-0.01em] text-foreground">{t('searches.navLink')}</h1>
        <Button onClick={() => setCreating(true)} disabled={!canCreate} data-testid="new-search">
          <Plus className="h-5 w-5" aria-hidden="true" />
          {t('searches.new')}
        </Button>
      </div>
      <Banner variant="info" icon={Info}>
        <span data-testid="daily-cap-hint">
          {t(isPro ? 'searches.dailyCapPro' : 'searches.dailyCapFree').replace('{max}', limits?.daily_scored ?? '…')}
        </span>
      </Banner>

      {isPro ? (
        <SettingsGroup>
          <AutoCollectionRow />
          <WishRow isPro />
        </SettingsGroup>
      ) : null}

      <div className="flex items-baseline justify-between gap-3 px-1">
        <h2 className="text-xs font-bold uppercase tracking-[0.08em] text-muted-foreground">
          {single ? t('searches.yourSearch') : t('searches.yourSearches')}
        </h2>
        {limits ? (
          <span className="text-[13px] tabular-nums text-muted-foreground" data-testid="active-count">
            {single
              ? t('searches.savedOf').replace('{used}', limits.saved).replace('{max}', limits.max_saved)
              : t('searches.activeOf').replace('{used}', limits.active).replace('{max}', limits.max_active)}
          </span>
        ) : null}
      </div>
      {limitNotice ? (
        <Banner variant="note" title={t('searches.limitTitle').replace('{max}', limits?.max_active ?? '')}>
          {t('searches.limitBody')}
        </Banner>
      ) : null}
      {error ? <Banner variant="error">{error}</Banner> : null}
      {searches == null ? (
        <div className="flex justify-center py-10">
          <Spinner size={28} />
        </div>
      ) : searches.length === 0 ? (
        <EmptyState icon={Plus} title={t('account.noSearches')} description={t('settings.noSearchesHint')} />
      ) : (
        searches.map((search) => (
          <SearchCard
            key={search.id}
            search={search}
            busy={busyId === search.id}
            onToggle={handleToggle}
            onEdit={setEditing}
            onDelete={setDeleting}
          />
        ))
      )}

      {!isPro ? (
        <>
          <SettingsGroup>
            <AutoCollectionRow />
            <WishRow isPro={false} />
          </SettingsGroup>
          <FreeUpsell limits={limits} />
        </>
      ) : null}

      <SearchSheet
        open={creating}
        onOpenChange={setCreating}
        title={t('account.newSearch')}
        submitLabel={t('searches.save')}
        initial={EMPTY_SEARCH}
        onSubmit={handleCreate}
        limits={limits}
      />
      <SearchSheet
        open={editing != null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={t('settings.editSearchTitle')}
        submitLabel={t('account.save')}
        initial={
          editing
            ? {
                search_type: editing.search_type,
                name: editing.name || '',
                items: editing.items || [],
                country: editing.country,
                cities: editing.cities || [],
                whole_country: Boolean(editing.whole_country),
                work_mode: editing.work_mode || '',
              }
            : EMPTY_SEARCH
        }
        onSubmit={handleUpdate}
        limits={limits}
      />
      <Modal open={deleting != null} onOpenChange={(open) => !open && setDeleting(null)}>
        <ModalContent>
          <ModalTitle>{t('settings.deleteSearchTitle')}</ModalTitle>
          <ModalDescription className="text-[15px]">
            {t('settings.deleteSearchBody').replace('{name}', deleting?.label || '')}
          </ModalDescription>
          <ModalActions>
            <Button variant="destructive" size="lg" disabled={busyId != null} onClick={handleDelete}>
              {t('account.delete')}
            </Button>
            <Button variant="text" onClick={() => setDeleting(null)}>
              {t('account.cancel')}
            </Button>
          </ModalActions>
        </ModalContent>
      </Modal>
    </div>
  )
}
