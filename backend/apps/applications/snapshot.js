// Sprint 91: elenco compatto dei campi e dei pulsanti visibili di una pagina
// (o di un iframe) per l'agente delle candidature. Ogni elemento riceve un
// attributo `data-aa-id` per ritrovarlo e una `key` stabile (tipo, nome o
// etichetta, occorrenza) per ripetere il piano di compilazione su una nuova
// apertura del modulo. Le password non sono mai elencate.
(prefix) => {
  const MAX_FIELDS = 200
  const MAX_BUTTONS = 60
  const SUBMIT_RE = /\b(submit|send|apply|invia|inviare|candidati|candidatura|candidarsi|bewerb\w*|absenden|postuler|envoyer|enviar|postular|solicitar)\b/i
  // Sprint 93 (A36f): pulsanti d'ingresso che aprono il modulo (anche nella
  // stessa pagina o in una finestra), mai i testi da invio ("Submit",
  // "Invia", "Envoyer", "Absenden").
  // Sprint 95: anche "Apply for this role", "Start application" e simili.
  const ENTRY_RE = /^\s*(apply|apply now|apply here|apply online|apply for this (job|position|role|vacancy|opportunity)|apply to this (job|position|role)|apply for the (job|position|role)|start (your |my )?application|begin (your )?application|postuler|postuler maintenant|postuler en ligne|je postule|bewerben|jetzt bewerben|hier bewerben|online bewerben|candidati|candidati ora|candidarsi|candidatura|postular|solicitar)\s*[!.›»>→]*\s*$/i
  const NEXT_RE = /\b(next|continue|continua|avanti|prosegui|procedi|weiter|suivant|siguiente|review|riepilogo|save and continue|salva e continua)\b/i
  const clean = (value, max = 300) => (value || '').replace(/\s+/g, ' ').trim().slice(0, max)
  window.__aaSeq = window.__aaSeq || 0
  const tag = (el) => {
    if (!el.dataset.aaId) el.dataset.aaId = `${prefix}e${++window.__aaSeq}`
    return el.dataset.aaId
  }
  const isVisible = (el) => {
    const style = window.getComputedStyle(el)
    if (style.visibility === 'hidden' || style.display === 'none') return false
    const rect = el.getBoundingClientRect()
    return rect.width > 0 || rect.height > 0
  }
  const textOf = (id) => (document.getElementById(id) ? document.getElementById(id).innerText : '')
  const labelOf = (el) => {
    let text = ''
    if (el.labels && el.labels.length) text = Array.from(el.labels).map((label) => label.innerText).join(' ')
    if (!text && el.getAttribute('aria-labelledby')) text = el.getAttribute('aria-labelledby').split(/\s+/).map(textOf).join(' ')
    if (!text) text = el.getAttribute('aria-label') || ''
    if (!text && (el.type === 'radio' || el.type === 'checkbox')) {
      const fieldset = el.closest('fieldset')
      const legend = fieldset && fieldset.querySelector('legend')
      if (legend) text = legend.innerText
    }
    if (!text) text = el.getAttribute('placeholder') || ''
    if (!text) {
      // Sprint 94: il contenitore più vicino può essere vuoto (es. domande
      // personalizzate di Lever): si sale di qualche livello prima di usare
      // il nome tecnico del campo.
      const BOX = 'label, .field, .form-group, .application-question, li, p, td, div'
      let box = el.closest(BOX)
      for (let depth = 0; box && depth < 3 && !clean(box.innerText); depth++) {
        box = box.parentElement && box.parentElement.closest(BOX)
      }
      if (box) text = box.innerText
    }
    return clean(text || el.name || el.id, 200)
  }
  // Sprint 95: domande a scelta (radio). Prima l'etichetta del gruppo
  // (aria), poi la legenda del fieldset solo se contiene solo questo gruppo
  // (Phenom racchiude tutte le domande in un fieldset con una legenda
  // tecnica), poi il testo del contenitore più vicino che contiene la
  // domanda, meno il testo delle opzioni.
  const realControl = (c) => !['hidden', 'submit', 'button', 'reset', 'image'].includes((c.getAttribute('type') || '').toLowerCase())
  const otherControl = (box, name) => Array.from(box.querySelectorAll('input, select, textarea')).some((c) =>
    realControl(c) && !(c.type === 'radio' && (c.name || c.id) === name))
  const optionLabel = (el) => {
    let text = el.labels && el.labels.length ? el.labels[0].innerText : ''
    const parent = el.parentElement
    if (!clean(text) && parent && parent.querySelectorAll('input[type="radio"]').length === 1) text = parent.innerText
    const next = el.nextElementSibling
    if (!clean(text) && next && !next.querySelector('input')) text = next.innerText
    return clean(text || el.value, 120)
  }
  // Toglie l'ultima occorrenza di `part` come parola intera ("No" non tocca "Notice").
  const without = (text, part) => {
    if (!part) return text
    for (let at = text.lastIndexOf(part); at >= 0; at = at ? text.lastIndexOf(part, at - 1) : -1) {
      const before = at === 0 || /\s/.test(text[at - 1])
      const after = at + part.length === text.length || /\s/.test(text[at + part.length])
      if (before && after) return clean(text.slice(0, at) + ' ' + text.slice(at + part.length))
    }
    return text
  }
  // Sprint 95: domanda obbligatoria segnata solo da un elemento a parte
  // (es. Phenom: <span class="required">*</span> nell'etichetta, con
  // l'aria-label del gruppo senza asterisco).
  const REQUIRED_MARK = '.required, .mandatory, .asterisk, [class*="required" i], abbr[title*="required" i], abbr[title*="obbligatori" i]'
  const groupRequired = (el, name, radios) => {
    let wrapper = el.parentElement
    while (wrapper && wrapper !== document.body && !radios.every((r) => wrapper.contains(r))) wrapper = wrapper.parentElement
    let box = wrapper
    for (let depth = 0; box && box !== document.body && depth < 4; depth++) {
      const marks = Array.from(box.querySelectorAll(REQUIRED_MARK)).filter((m) => !radios.some((r) => m === r || m.contains(r)) && !m.matches('input, select, textarea'))
      if (marks.some((m) => /\*|required|obbligatori|erforderlich|obligatoire/i.test(m.innerText || m.getAttribute('title') || '') || !clean(m.innerText))) return true
      const parent = box.parentElement
      if (!parent || parent === document.body || parent.tagName === 'FORM' || otherControl(parent, name)) break
      box = parent
    }
    return false
  }
  const groupLabel = (el, name, radios, options) => {
    const group = el.closest('[role="radiogroup"], [role="group"]')
    if (group) {
      const named = clean(group.getAttribute('aria-label') || (group.getAttribute('aria-labelledby') || '').split(/\s+/).map(textOf).join(' '), 200)
      if (named) return named
    }
    const fieldset = el.closest('fieldset')
    const legend = fieldset && fieldset.querySelector('legend')
    if (legend && clean(legend.innerText) && !otherControl(fieldset, name)) return clean(legend.innerText, 200)
    let wrapper = el.parentElement
    while (wrapper && wrapper !== document.body && !radios.every((r) => wrapper.contains(r))) wrapper = wrapper.parentElement
    const strip = (text) => options.reduce((rest, option) => without(rest, option), text)
    if (wrapper && wrapper !== document.body) {
      let question = strip(clean(wrapper.innerText))
      let box = wrapper
      for (let depth = 0; !question && depth < 4; depth++) {
        const parent = box.parentElement
        if (!parent || parent === document.body || parent.tagName === 'FORM' || otherControl(parent, name)) break
        box = parent
        question = without(clean(box.innerText), clean(wrapper.innerText))
      }
      if (question) return clean(question, 200)
    }
    const box = el.closest('.field, .form-group, .application-question, li, div')
    return clean(box ? box.innerText : labelOf(el), 200)
  }
  const isRequired = (el, label) => el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$|\*\s|\(required\)|\(obbligatori/i.test(label)
  const counts = {}
  const keyFor = (base) => {
    counts[base] = (counts[base] || 0) + 1
    return counts[base] > 1 ? `${base}#${counts[base]}` : base
  }

  const fields = []
  const radioGroups = {}
  const controls = document.querySelectorAll('input, textarea, select, [role="combobox"], [contenteditable="true"]')
  for (const el of controls) {
    if (fields.length >= MAX_FIELDS) break
    const type = (el.getAttribute('type') || el.tagName).toLowerCase()
    if (['hidden', 'password', 'submit', 'button', 'reset', 'image', 'search'].includes(type)) continue
    if (type !== 'file' && !isVisible(el)) continue
    if (el.disabled || el.readOnly) continue
    if (type === 'radio') {
      const name = el.name || el.id
      let group = radioGroups[name]
      if (!group) {
        const radios = Array.from(document.querySelectorAll('input[type="radio"]')).filter((r) => (r.name || r.id) === name && isVisible(r))
        const options = radios.slice(0, 50).map(optionLabel)
        const label = groupLabel(el, name, radios.length ? radios : [el], options)
        const required = isRequired(el, label) || radios.some((r) => r.required) || Boolean(el.closest('[aria-required="true"]')) ||
          groupRequired(el, name, radios.length ? radios : [el])
        group = { id: tag(el), key: keyFor(`radio:${name || label}`), kind: 'radio', name, label, required, options: [], value: '' }
        radioGroups[name] = group
        fields.push(group)
      }
      // Sprint 95: il testo dell'opzione resta sul pulsante, così il browser
      // sceglie la stessa opzione che ha visto l'agente.
      const option = optionLabel(el)
      el.dataset.aaOption = option
      if (group.options.length < 50) group.options.push(option)
      if (el.checked) group.value = option
      continue
    }
    const label = labelOf(el)
    const field = { id: tag(el), label, required: isRequired(el, label) }
    if (el.tagName === 'SELECT') {
      field.kind = 'select'
      field.options = Array.from(el.options).slice(0, 80).map((option) => clean(option.text, 120)).filter(Boolean)
      // Sprint 94: elenchi lunghi (paesi, prefissi) troncati: l'agente può
      // scegliere anche un'opzione non elencata, la cerca il browser.
      field.truncated = el.options.length > 80
      // L'opzione segnaposto ("Select…", valore vuoto) non è una risposta.
      const selected = el.selectedIndex >= 0 ? el.options[el.selectedIndex] : null
      field.value = selected && selected.value !== '' ? clean(selected.text, 120) : ''
      field.multiple = el.multiple
    } else if (type === 'checkbox') {
      field.kind = 'checkbox'
      field.value = el.checked ? 'checked' : ''
    } else if (type === 'file') {
      field.kind = 'file'
      field.value = el.files && el.files.length ? el.files[0].name : ''
      // Sprint 95: campo file nascosto (spesso dietro un'area "trascina qui",
      // o in un passo del modulo non ancora aperto).
      if (!isVisible(el)) field.hidden = true
    } else if (el.getAttribute('role') === 'combobox' && el.tagName !== 'INPUT') {
      continue
    } else {
      field.kind = el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') === 'list' ? 'combobox' : el.tagName === 'TEXTAREA' || el.isContentEditable ? 'textarea' : 'text'
      field.type = type === 'textarea' || type === 'div' ? 'text' : type
      field.value = clean(el.isContentEditable ? el.innerText : el.value, 300)
      if (el.maxLength > 0) field.max_length = el.maxLength
    }
    field.key = keyFor(`${field.kind}:${el.name || el.id || label}`)
    fields.push(field)
  }

  const buttons = []
  for (const el of document.querySelectorAll('button, input[type="submit"], input[type="button"], a[href], [role="button"]')) {
    if (buttons.length >= MAX_BUTTONS) break
    if (!isVisible(el) || el.disabled) continue
    const label = clean(el.innerText || el.value || el.getAttribute('aria-label') || '', 120)
    if (!label) continue
    const isLink = el.tagName === 'A'
    const form = el.closest('form')
    const inForm = Boolean(form && form.querySelector('input:not([type="hidden"]), textarea, select'))
    const typeSubmit = el.tagName !== 'A' && ((el.getAttribute('type') || (el.tagName === 'BUTTON' ? 'submit' : '')).toLowerCase() === 'submit')
    // Pulsante d'invio: nel modulo, con un testo da invio e non da "Avanti".
    const submitLike = !isLink && (inForm || typeSubmit) && SUBMIT_RE.test(label) && !NEXT_RE.test(label)
    // Sprint 95: "entry_like" anche fuori dal modulo (es. "Apply for this
    // role" che apre il modulo a passi): non è mai il pulsante d'invio.
    buttons.push({ id: tag(el), key: keyFor(`button:${label}`), label, kind: isLink ? 'link' : 'button', submit_like: submitLike, entry_like: ENTRY_RE.test(label) })
  }

  const errors = []
  for (const el of document.querySelectorAll('[role="alert"], .error, .errors, .field-error, .invalid-feedback, [aria-invalid="true"]')) {
    if (errors.length >= 10) break
    if (!isVisible(el)) continue
    const text = el.getAttribute('aria-invalid') === 'true' ? labelOf(el) : clean(el.innerText, 200)
    if (text) errors.push(text)
  }
  const visiblePassword = Array.from(document.querySelectorAll('input[type="password"]')).some(isVisible)
  const captchaFrames = Array.from(document.querySelectorAll('iframe')).filter((frame) => /recaptcha|hcaptcha|turnstile|challenges\.cloudflare/i.test(frame.src || ''))
  const visibleCaptcha = captchaFrames.some((frame) => isVisible(frame) && frame.getBoundingClientRect().height > 60)
  const invisibleCaptcha = Boolean(document.querySelector('.grecaptcha-badge')) || captchaFrames.length > 0
  const headings = Array.from(document.querySelectorAll('h1, h2')).filter(isVisible).slice(0, 6).map((h) => clean(h.innerText, 150))
  return {
    url: location.href,
    title: clean(document.title, 150),
    headings,
    fields,
    buttons,
    errors,
    has_password: visiblePassword,
    captcha: visibleCaptcha ? 'visible' : invisibleCaptcha ? 'invisible' : '',
    text: clean(document.body ? document.body.innerText : '', 2500),
  }
}
