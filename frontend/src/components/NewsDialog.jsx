import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { useAuth } from '../auth/AuthContext'
import { useLanguage } from '../i18n/LanguageContext'
import { dismissNews } from '../api/auth'
import { Banner } from '@/components/ui/banner'
import { Button } from '@/components/ui/button'
import { Modal, ModalActions, ModalContent, ModalDescription, ModalTitle } from '@/components/ui/modal'
import { hasProFeatures } from '../utils/plan'

// Pop-up delle novità (Sprint 87, SPEC-DELTA A27, mockup `novita-popup`).
// Compare se `/me` ha `news_version` (utenti registrati prima del rilascio
// che non l'hanno chiuso con "Non mostrare più"). Testi nelle traduzioni
// `news.v<versione>.*`: punti brevi, "Da fare" (diverso per Free e Pro),
// pulsante verso la sezione. "Chiudi" e "Vai alle Ricerche" lo nascondono
// per la sessione; "Non mostrare più" lo salva sull'account.
const SESSION_KEY = 'appapply.newsClosed'
const POINTS = { 1: ['point1', 'point2', 'point3', 'point4'] }
const TARGET = { 1: '/searches' }

function closedInSession(version) {
  try {
    return window.sessionStorage.getItem(SESSION_KEY) === String(version)
  } catch {
    return false
  }
}

export default function NewsDialog() {
  const { t } = useLanguage()
  const { user, refreshUser } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const version = user?.news_version
  const [closed, setClosed] = useState(() => closedInSession(version))
  const [busy, setBusy] = useState(false)

  if (!version || !POINTS[version] || closed || pathname.startsWith('/onboarding')) return null

  function closeForSession() {
    try {
      window.sessionStorage.setItem(SESSION_KEY, String(version))
    } catch {
      // archivio non disponibile: si chiude solo fino al prossimo caricamento
    }
    setClosed(true)
  }

  async function dismiss() {
    setBusy(true)
    try {
      await dismissNews()
      await refreshUser()
    } finally {
      setBusy(false)
      closeForSession()
    }
  }

  const key = (name) => `news.v${version}.${name}`
  const plan = hasProFeatures(user) ? 'Pro' : 'Free'
  return (
    <Modal open onOpenChange={(open) => !open && closeForSession()}>
      <ModalContent data-testid="news-dialog">
        <div className="flex items-center gap-2 text-primary">
          <Sparkles className="h-5 w-5" aria-hidden="true" />
          <span className="text-xs font-bold uppercase tracking-[0.08em]">{t(key('date'))}</span>
        </div>
        <ModalTitle>{t('news.title')}</ModalTitle>
        <ModalDescription className="sr-only">{t(key('date'))}</ModalDescription>
        <ul className="flex list-disc flex-col gap-2 pl-5 text-[15px] leading-snug text-foreground">
          {POINTS[version].map((point) => (
            <li key={point}>{t(key(point))}</li>
          ))}
        </ul>
        <Banner variant="note">
          <strong>{t('news.todo')}</strong> {t(key(`todo${plan}`))}
        </Banner>
        <ModalActions>
          <Button
            size="lg"
            onClick={() => {
              closeForSession()
              navigate(TARGET[version])
            }}
          >
            {t(key('cta'))}
          </Button>
          <Button variant="secondary" disabled={busy} onClick={dismiss}>
            {t('news.dontShowAgain')}
          </Button>
          <Button variant="text" onClick={closeForSession}>
            {t('news.close')}
          </Button>
        </ModalActions>
      </ModalContent>
    </Modal>
  )
}
