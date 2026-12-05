import { useState } from 'react'
import { Plus, X } from 'lucide-react'
import { useLanguage } from '../../i18n/LanguageContext'
import { Label } from '@/components/ui/label'

// Ruoli/parole chiave o aziende di una ricerca (Sprint 87, SPEC-DELTA A22):
// chip semplici come le città, ✕ per togliere, campo per aggiungere (Invio o
// pulsante), contatore n / max. Nessun ordine di priorità: la fonte non lo
// rispetta (chiamata di prova del 2026-12-05) e i job più adatti li sceglie
// lo screening. `onDraft` riceve il testo non ancora aggiunto: chi salva lo
// unisce alla lista (chi scrive un ruolo e preme subito "Salva" non lo perde).
export default function ItemsListField({ id, label, items, onChange, max, addLabel, placeholder, onDraft }) {
  const { t } = useLanguage()
  const [draft, setDraftState] = useState('')
  const setDraft = (value) => {
    setDraftState(value)
    onDraft?.(value)
  }

  function add() {
    const value = draft.trim()
    if (!value || items.length >= max) return
    if (!items.some((item) => item.toLowerCase() === value.toLowerCase())) onChange([...items, value])
    setDraft('')
  }

  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <Label htmlFor={`${id}-add`}>{label}</Label>
        <span className="text-[13px] tabular-nums text-muted-foreground" data-testid={`${id}-count`}>
          {items.length} / {max}
        </span>
      </div>
      {items.length ? (
        <ul className="flex flex-wrap gap-2" aria-label={label}>
          {items.map((item) => (
            <li key={item} className="flex min-h-11 max-w-full items-center gap-1.5 rounded-[10px] bg-primary-soft pl-3 text-[15px] text-foreground">
              <span className="min-w-0 [overflow-wrap:anywhere]">{item}</span>
              <button
                type="button"
                onClick={() => onChange(items.filter((current) => current !== item))}
                aria-label={t('common.removeItem').replace('{item}', item)}
                className="flex h-11 w-10 shrink-0 items-center justify-center rounded-[10px] text-chip-foreground hover:bg-primary/10"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {items.length < max ? (
        <div className="flex min-w-0 gap-2">
          <input
            id={`${id}-add`}
            value={draft}
            placeholder={placeholder}
            autoComplete="off"
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault()
                add()
              }
            }}
            className="flex h-12 w-full min-w-0 rounded-field border border-input bg-card px-3.5 text-base text-foreground outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/20"
          />
          <button
            type="button"
            onClick={add}
            aria-label={addLabel}
            className="flex h-12 w-12 shrink-0 items-center justify-center rounded-field border border-input bg-card text-primary"
          >
            <Plus className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>
      ) : null}
    </div>
  )
}
