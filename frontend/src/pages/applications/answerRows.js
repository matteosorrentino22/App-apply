// Righe del pacchetto per l'invio a mano (mockup `candidatura-a-mano-pacchetto`):
// dati del profilo e risposte standard, ognuno con "Copia". Solo i campi
// compilati; i dati sensibili solo con il consenso (il backend li svuota
// senza consenso).
export function answerRows({ user, profile, answers, t }) {
  const rows = []
  const add = (key, label, value) => {
    const text = typeof value === 'string' ? value.trim() : value
    if (text) rows.push({ key, label, value: text })
  }
  add('name', t('applications.rowName'), [user?.first_name, user?.last_name].filter(Boolean).join(' '))
  add('email', t('applications.rowEmail'), profile?.email || user?.email)
  add('phone', t('applications.rowPhone'), profile?.phone)
  if (!answers) return rows
  add('expected_salary', t('applications.fieldExpectedSalary'), answers.expected_salary)
  add('current_salary', t('applications.fieldCurrentSalary'), answers.current_salary)
  add('notice_period', t('applications.fieldNoticePeriod'), answers.notice_period)
  ;(answers.work_authorizations || []).forEach((item, index) => {
    add(
      `work_${index}`,
      t('applications.rowWorkPermit').replace('{country}', item.country),
      t(`applications.workAuth_${item.status}`),
    )
  })
  if (answers.visa_sponsorship) add('visa', t('applications.fieldVisa'), t(`applications.yesNo_${answers.visa_sponsorship}`))
  if (answers.relocation) add('relocation', t('applications.fieldRelocation'), t(`applications.relocation_${answers.relocation}`))
  if (answers.travel) add('travel', t('applications.fieldTravel'), t(`applications.travel_${answers.travel}`))
  if (answers.preferred_work_mode) add('work_mode', t('applications.fieldWorkMode'), t(`applications.workMode_${answers.preferred_work_mode}`))
  add('address', t('applications.fieldAddress'), answers.address)
  ;(answers.links || []).forEach((link, index) => add(`link_${index}`, t('applications.rowLink'), link))
  add('driving_license', t('applications.fieldDrivingLicense'), answers.driving_license)
  add('how_heard', t('applications.fieldHowHeard'), answers.how_heard)
  if (answers.future_selections_consent) {
    add('future', t('applications.fieldFutureConsent'), t(`applications.yesNo_${answers.future_selections_consent}`))
  }
  if (answers.has_sensitive_consent) {
    if (answers.protected_category) add('protected', t('applications.fieldProtected'), t(`applications.yesNo_${answers.protected_category}`))
    add('eeo_gender', t('applications.fieldGender'), answers.eeo_gender)
    add('eeo_ethnicity', t('applications.fieldEthnicity'), answers.eeo_ethnicity)
    add('eeo_disability', t('applications.fieldDisability'), answers.eeo_disability)
    add('eeo_veteran', t('applications.fieldVeteran'), answers.eeo_veteran)
  }
  ;(answers.custom_answers || []).forEach((item, index) => add(`custom_${index}`, item.question, item.answer))
  return rows
}
