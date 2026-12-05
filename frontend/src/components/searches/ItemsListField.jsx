import { useState } from 'react'
import { ArrowDown, ArrowUp, Plus, X } from 'lucide-react'
import { useLanguage } from '../../i18n/LanguageContext'
import { Label } from '@/components/ui/label'

// Lista ordinata per priorità dei ruoli/parole chiave o delle aziende di una
// ricerca (Sprint 87, SPEC-DELTA A22, mockup `ricerca-ruolo-pro`,
// `ricerca-azienda-pro`): righe numerate, frecce ↑ ↓ per riordinare (anche
// da tastiera, senza librerie di trascinamento), ✕ per togliere, campo per
// aggiungere (Invio o pulsante), contatore n / max.
// `onDraft` riceve il testo non ancora aggiunto: chi salva lo unisce alla
// lista (chi scrive un ruolo e preme subito "Salva" non lo perde).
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

  function move(index, delta) {
    const next = [...items]
    const [item] = next.splice(index, 1)
    next.splice(index + delta, 0, item)
    onChange(next)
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
        <ol className="flex flex-col gap-1.5" aria-label={label}>
          {items.map((item, index) => (
            <li key={item} className="flex min-h-11 items-center gap-1 rounded-field border border-border bg-card pl-3">
              <span className="w-5 shrink-0 text-sm font-bold tabular-nums text-muted-foreground">{index + 1}</span>
              <span className="min-w-0 flex-1 py-2 text-[15px] text-foreground [overflow-wrap:anywhere]">{item}</span>
              <button
                type="button"
                disabled={index === 0}
                onClick={() => move(index, -1)}
                aria-label={t('searches.moveUp').replace('{item}', item)}
                className="flex h-11 w-9 shrink-0 items-center justify-center text-chip-foreground disabled:opacity-30"
              >
                <ArrowUp className="h-4 w-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                disabled={index === items.length - 1}
                onClick={() => move(index, 1)}
                aria-label={t('searches.moveDown').replace('{item}', item)}
                className="flex h-11 w-9 shrink-0 items-center justify-center text-chip-foreground disabled:opacity-30"
              >
                <ArrowDown className="h-4 w-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => onChange(items.filter((_, i) => i !== index))}
                aria-label={t('common.removeItem').replace('{item}', item)}
                className="flex h-11 w-10 shrink-0 items-center justify-center text-chip-foreground"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ol>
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
