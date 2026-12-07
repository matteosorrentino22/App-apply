// Piani (Sprint 90, SPEC-DELTA A29): Executive ha tutte le funzioni del Pro
// più le Candidature.
export function hasProFeatures(user) {
  return user?.plan === 'pro' || user?.plan === 'executive'
}

export function hasApplications(user) {
  return user?.plan === 'executive'
}
