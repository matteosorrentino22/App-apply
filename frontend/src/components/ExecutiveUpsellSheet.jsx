import { useNavigate } from 'react-router-dom'
import { useLanguage } from '../i18n/LanguageContext'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Sheet, SheetBody, SheetContent, SheetFooter, SheetHeader } from '@/components/ui/sheet'

// Invito a Executive (Sprint 90, SPEC-DELTA A29–A30, mockup
// `candidature-swipe-upsell`): lo apre lo swipe a destra o "Candidati" per
// i piani Free e Pro. Nessun checkout self-service: "Scopri Executive" porta
// alle Impostazioni (piano e credito, gestiti dall'amministratore).
export default function ExecutiveUpsellSheet({ open, onOpenChange }) {
  const { t } = useLanguage()
  const navigate = useNavigate()
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent data-testid="executive-upsell">
        <SheetHeader title={t('applications.navLink')} />
        <SheetBody>
          <Badge variant="primary" className="self-start text-xs tracking-[0.06em]">
            EXECUTIVE
          </Badge>
          <p className="text-[15px] leading-normal text-foreground">{t('applications.upsellText')}</p>
          <p className="text-sm text-muted-foreground">
            {t('applications.upsellIncludesPro')} {t('applications.planByAdmin')}
          </p>
        </SheetBody>
        <SheetFooter>
          <Button
            size="lg"
            onClick={() => {
              onOpenChange(false)
              navigate('/settings')
            }}
          >
            {t('applications.discoverExecutive')}
          </Button>
          <Button variant="text" onClick={() => onOpenChange(false)}>
            {t('applications.notNow')}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}
