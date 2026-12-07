// Stati della candidatura (Sprint 90–91, SPEC-DELTA A31–A32), distinti dai
// tre stati del job. Gruppi dei filtri della lista (mockup
// `candidature-lista`): "In corso" sono le candidature in mano all'agente.
export const SENT_STATUSES = ['submitted', 'interview', 'offer', 'rejected']
export const AGENT_WORKING_STATUSES = ['queued', 'running', 'submitting']

export const FILTERS = [
  { key: 'todo', statuses: ['to_complete', 'manual_required', 'needs_input', 'ready_to_submit', 'failed'] },
  { key: 'in_progress', statuses: AGENT_WORKING_STATUSES },
  { key: 'submitted', statuses: ['submitted'] },
  { key: 'interview', statuses: ['interview'] },
  { key: 'offer', statuses: ['offer'] },
  { key: 'rejected', statuses: ['rejected'] },
]

export const STATUS_BADGE = {
  to_complete: 'wish',
  queued: 'neutral',
  running: 'primary',
  needs_input: 'destructive',
  ready_to_submit: 'success',
  submitting: 'primary',
  failed: 'destructive',
  manual_required: 'neutral',
  submitted: 'primary',
  interview: 'success',
  offer: 'success',
  rejected: 'destructive',
}

export function isSent(application) {
  return SENT_STATUSES.includes(application.status)
}

export function agentWorking(application) {
  return AGENT_WORKING_STATUSES.includes(application.status)
}
