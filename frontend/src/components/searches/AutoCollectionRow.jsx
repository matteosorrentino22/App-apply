import { useState } from 'react'
import { Lock, RefreshCw } from 'lucide-react'
import { useAuth } from '../../auth/AuthContext'
import { useLanguage } from '../../i18n/LanguageContext'
import { updateMe } from '../../api/auth'
import { ApiError } from '../../api/client'
import { useToast } from '@/components/ToastProvider'
import { SettingsRow } from '@/components/settings/SettingsList'
import { Badge } from '@/components/ui/badge'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { QUARTER_HOURS, timeZoneLabel } from '../../utils/collection'
import { hasProFeatures } from '../../utils/plan'

// Raccolta automatica (Sprint 77; dallo Sprint 87 nella sezione Ricerche,
// prima in Impostazioni): interruttore e orario per i Pro, dal lunedì al
// venerdì (A26); per i Free bloccata con il badge PRO.
export default function AutoCollectionRow() {
  const { t } = useLanguage()
  const { user, refreshUser } = useAuth()
  const { showToast } = useToast()
  const [saving, setSaving] = useState(false)
  const isPro = hasProFeatures(user)
  const autoOn = isPro && user.auto_collection_enabled
  const autoTime = user.auto_collection_time || '07:00'

  async function change(patch) {
    setSaving(true)
    try {
      await updateMe(patch)
      await refreshUser()
      showToast(t('account.settingsSaved'))
    } catch (err) {
      const detail = err instanceof ApiError ? Object.values(err.data || {}).flat()[0] : null
      showToast(typeof detail === 'string' ? detail : t('common.genericError'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <SettingsRow
      icon={RefreshCw}
      title={
        <span className="flex flex-wrap items-center gap-2">
          {t('home.autoCollectTitle')}
          {isPro ? null : (
            <Badge variant="neutral" className="gap-1 text-xs">
              <Lock className="h-3 w-3" aria-hidden="true" />
              PRO
            </Badge>
          )}
        </span>
      }
      subtitle={
        !isPro
          ? t('searches.autoCollectFreeHint')
          : autoOn
            ? `${t('settings.autoCollectAt').replace('{time}', autoTime)} · ${timeZoneLabel(t, user.timezone)}`
            : t('settings.autoCollectOff')
      }
      testId="settings-auto-collection"
      trailing={
        <Switch
          checked={autoOn}
          disabled={!isPro || saving}
          label={t('home.autoCollectTitle')}
          onCheckedChange={(checked) => change({ auto_collection_enabled: checked })}
        />
      }
    >
      {autoOn ? (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-semibold text-foreground" id="settings-auto-time-label">
            {t('home.autoCollectTimeLabel')}
          </span>
          <Select value={autoTime} disabled={saving} onValueChange={(value) => change({ auto_collection_time: value })}>
            <SelectTrigger aria-labelledby="settings-auto-time-label" className="w-32 font-bold">
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="max-h-72">
              {QUARTER_HOURS.map((value) => (
                <SelectItem key={value} value={value}>
                  {value}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      ) : null}
    </SettingsRow>
  )
}
