// Sprint 92: elenco compatto di link, pulsanti e caselle (anche di ricerca)
// visibili, per l'agente che cerca l'annuncio sul sito carriere. Ogni
// elemento riceve `data-al-id` per ritrovarlo. Password, file, email e
// telefono non sono mai elencati: durante la ricerca non si compila nulla.
() => {
  const MAX = 90
  const clean = (value, max = 90) => (value || '').replace(/\s+/g, ' ').trim().slice(0, max)
  const visible = (el) => {
    const style = window.getComputedStyle(el)
    if (style.visibility === 'hidden' || style.display === 'none') return false
    const rect = el.getBoundingClientRect()
    return rect.width > 0 && rect.height > 0
  }
  window.__alSeq = window.__alSeq || 0
  const items = []
  for (const el of document.querySelectorAll('a[href], button, [role="button"], [role="tab"], [role="option"], input, select')) {
    if (items.length >= MAX) break
    if (!visible(el) || el.disabled) continue
    const tag = el.tagName.toLowerCase()
    const type = (el.getAttribute('type') || '').toLowerCase()
    if (['password', 'file', 'email', 'tel', 'hidden', 'checkbox', 'radio'].includes(type)) continue
    const text = clean(el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('title') || '')
    if (!text && tag !== 'input' && tag !== 'select') continue
    if (!el.dataset.alId) el.dataset.alId = `n${++window.__alSeq}`
    let options = []
    if (tag === 'select') options = Array.from(el.options).slice(0, 30).map((option) => clean(option.text, 50)).filter(Boolean)
    items.push({
      id: el.dataset.alId,
      tag,
      type,
      text,
      href: tag === 'a' ? clean(el.href, 300) : '',
      options,
      new_tab: tag === 'a' && el.getAttribute('target') === '_blank',
    })
  }
  const fields = Array.from(document.querySelectorAll('input, textarea, select'))
    .filter((el) => visible(el) && !['hidden', 'submit', 'button', 'search', 'checkbox', 'radio'].includes((el.type || '').toLowerCase()))
  // Sprint 95: pagina di ricerca delle offerte (parole chiave e filtri con
  // "Search", nessun campo da candidato): non è un modulo di candidatura.
  const describe = (el) => [el.name, el.id, el.placeholder, el.getAttribute('aria-label'), el.labels && el.labels[0] ? el.labels[0].innerText : ''].join(' ')
  const searchField = Array.from(document.querySelectorAll('input')).some(
    (el) => visible(el) && ((el.type || '').toLowerCase() === 'search' || /search|keyword|suchbegriff|stichwort|recherche|mots?[- ]?cl|parole chiave/i.test(describe(el))),
  )
  const applicantField = fields.some(
    (el) => ['email', 'tel', 'file'].includes((el.type || '').toLowerCase()) || /first.?name|last.?name|given.?name|family.?name|vorname|nachname|pr[ée]nom|e-?mail|phone|telefon|cognome/i.test(describe(el)),
  )
  const searchButton = Array.from(document.querySelectorAll('button, input[type="submit"], [role="button"]')).some(
    (el) => visible(el) && /^(search|search jobs|find jobs|suchen|jobs suchen|stellen suchen|rechercher|cerca|cerca offerte)$/i.test(clean(el.innerText || el.value || '', 40)),
  )
  // Sprint 93: versioni linguistiche dichiarate (hreflang) e selettore di
  // lingua (link "Deutsch", "Français", "FR"…): i percorsi possono essere
  // tradotti, quindi non si indovinano.
  const LANG_NAMES = { deutsch: 'de', de: 'de', 'français': 'fr', francais: 'fr', fr: 'fr', italiano: 'it', it: 'it', english: 'en', en: 'en' }
  const alternates = []
  for (const el of document.querySelectorAll('link[rel="alternate"][hreflang], a[hreflang], a[lang][href], a[href]')) {
    if (alternates.length >= 12) break
    const href = el.href || ''
    if (!/^https?:/.test(href)) continue
    let code = el.getAttribute('hreflang') || (el.tagName === 'A' ? el.getAttribute('lang') : '') || ''
    if (!code && el.tagName === 'A') code = LANG_NAMES[clean(el.innerText, 20).toLowerCase()] || ''
    if (code && code.toLowerCase() !== 'x-default') alternates.push({ lang: code.slice(0, 10), href: href.slice(0, 300) })
  }
  const iframes = Array.from(document.querySelectorAll('iframe')).map((frame) => frame.src || '').filter(Boolean).slice(0, 10)
  const captchaFrames = Array.from(document.querySelectorAll('iframe')).filter((frame) => /recaptcha|hcaptcha|turnstile|challenges\.cloudflare/i.test(frame.src || ''))
  // Solo una verifica da risolvere conta: il badge del reCAPTCHA invisibile no.
  const visibleCaptcha = captchaFrames.some(
    (frame) => visible(frame) && !/size=invisible/.test(frame.src || '') && frame.getBoundingClientRect().height >= 70 && frame.getBoundingClientRect().width >= 250,
  )
  return {
    url: location.href,
    title: clean(document.title, 150),
    lang: (document.documentElement.getAttribute('lang') || '').slice(0, 10),
    text: clean(document.body ? document.body.innerText : '', 3000),
    items,
    fields: fields.length,
    files: document.querySelectorAll('input[type="file"]').length,
    password: Array.from(document.querySelectorAll('input[type="password"]')).some(visible),
    captcha: visibleCaptcha,
    search_page: searchField && searchButton && !applicantField,
    iframes,
    alternates,
  }
}
