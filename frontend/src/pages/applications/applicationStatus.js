// Stati della candidatura (Sprint 90, SPEC-DELTA A31), distinti dai tre
// stati del job. Gruppi dei filtri della lista (mockup `candidature-lista`):
// nello Sprint 90 non ci sono ancora gli stati dell'agente ("In coda",
// "In compilazione"), quindi niente filtro "In corso".
export const SENT_STATUSES = ['submitted', 'interview', 'offer', 'rejected']

export const FILTERS = [
  { key: 'todo', statuses: ['to_complete', 'manual_required'] },
  { key: 'submitted', statuses: ['submitted'] },
  { key: 'interview', statuses: ['interview'] },
  { key: 'offer', statuses: ['offer'] },
  { key: 'rejected', statuses: ['rejected'] },
]

export const STATUS_BADGE = {
  to_complete: 'wish',
  manual_required: 'neutral',
  submitted: 'primary',
  interview: 'success',
  offer: 'success',
  rejected: 'destructive',
}

export function isSent(application) {
  return SENT_STATUSES.includes(application.status)
}
