import { apiFetch } from './client'

// Candidature (Sprint 90, SPEC-DELTA A29–A33): solo piano Executive.
export function fetchApplications() {
  return apiFetch('/api/applications/')
}

export function fetchApplication(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/`)
}

export function createApplication(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/`, { method: 'POST' })
}

export function deleteApplication(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/`, { method: 'DELETE' })
}

export function setApplicationOutcome(jobId, status) {
  return apiFetch(`/api/jobs/${jobId}/application/`, { method: 'PATCH', body: { status } })
}

export function startApplicationCv(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/cv/`, { method: 'POST' })
}

export function skipApplicationCoverLetter(jobId, skipped = true) {
  return apiFetch(`/api/jobs/${jobId}/application/cover-letter/skip/`, { method: 'POST', body: { skipped } })
}

export function confirmApplicationSubmitted(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/submitted/`, { method: 'POST' })
}

// Sprint 94: "È arrivata l'email di conferma?" → No (il Sì è
// confirmApplicationSubmitted).
export function confirmApplicationNotReceived(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/not-received/`, { method: 'POST' })
}

export function fetchApplicationAnswers() {
  return apiFetch('/api/application-answers/')
}

export function saveApplicationAnswers(answers) {
  return apiFetch('/api/application-answers/', { method: 'PUT', body: answers })
}

// Sprint 91 (A32): agente delle candidature.
export function answerApplicationQuestions(jobId, { answers, save }) {
  return apiFetch(`/api/jobs/${jobId}/application/questions/`, { method: 'POST', body: { answers, save } })
}

export function sendApplication(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/send/`, { method: 'POST' })
}

export function cancelApplicationAgent(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/cancel/`, { method: 'POST' })
}

export function retryApplication(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/retry/`, { method: 'POST' })
}

// Sprint 92 (A35): link al modulo incollato dall'utente e "La faccio a mano".
export function setApplicationFormLink(jobId, url) {
  return apiFetch(`/api/jobs/${jobId}/application/form-link/`, { method: 'POST', body: { url } })
}

export function doApplicationByHand(jobId) {
  return apiFetch(`/api/jobs/${jobId}/application/by-hand/`, { method: 'POST' })
}

// Sprint 95 (strada A): accessi ai portali salvati dall'utente. La password
// si manda solo al salvataggio e non torna mai indietro.
export function fetchPortalCredentials() {
  return apiFetch('/api/portal-credentials/')
}

export function savePortalCredential({ host, username, password }) {
  return apiFetch('/api/portal-credentials/', { method: 'POST', body: { host, username, password } })
}

export function deletePortalCredential(id) {
  return apiFetch(`/api/portal-credentials/${id}/`, { method: 'DELETE' })
}
