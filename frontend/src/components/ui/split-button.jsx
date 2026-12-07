import { ChevronUp } from 'lucide-react'
import { cn } from '@/lib/utils'
import { Menu } from './menu'

// Bottone primario con ▾ attaccato (Sprint 75, DESIGN.md §6 `SplitButton`,
// mockup `detail-nuovo`): l'azione principale a sinistra, il menu delle
// azioni collegate a destra (si apre verso l'alto: sta nella barra in
// basso). `disabled` spegne solo l'azione principale; `menuDisabled` il ▾.
// Sprint 90: `variant="secondary"` (bordo, sfondo bianco) accanto a "Candidati".
function SplitButton({ icon: Icon, children, onClick, disabled, menuLabel, items, menuDisabled, className, variant = 'primary' }) {
  const secondary = variant === 'secondary'
  const half = cn(
    'inline-flex min-h-[52px] items-center justify-center outline-none transition-colors focus-visible:ring-3 focus-visible:ring-ring/30 disabled:pointer-events-none disabled:opacity-45',
    secondary ? 'border border-input bg-card text-primary hover:bg-tint' : 'bg-primary text-primary-foreground hover:bg-primary/90',
  )
  return (
    <div className={cn('flex w-full items-stretch', className)}>
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        className={cn(half, secondary ? 'px-3' : 'px-5', 'min-w-0 flex-1 gap-2 rounded-l-button py-3 text-center text-base font-bold leading-tight')}
      >
        {Icon ? <Icon className="h-5 w-5 shrink-0" aria-hidden="true" /> : null}
        {children}
      </button>
      <Menu
        label={menuLabel}
        items={items}
        side="top"
        align="end"
        trigger={(props) => (
          <button
            {...props}
            aria-label={menuLabel}
            disabled={menuDisabled}
            className={cn(half, secondary ? 'h-full w-11 rounded-r-button border-l-0' : 'h-full w-14 rounded-r-button border-l border-primary-foreground/30')}
          >
            <ChevronUp className="h-5 w-5" aria-hidden="true" />
          </button>
        )}
      />
    </div>
  )
}

export { SplitButton }
