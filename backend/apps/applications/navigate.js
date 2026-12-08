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
    iframes,
  }
}
