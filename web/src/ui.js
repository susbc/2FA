import {
  createElement, ArrowRight, ArrowUpRight, Download, LockKeyhole, FileKey, Archive, Plus,
  Search, ScanLine, CircleHelp, X, Ellipsis, Copy, ChevronRight, Eye, EyeOff, KeyRound,
  ImagePlus, Camera, Trash2, Upload, ShieldCheck, Pencil, RefreshCw, ExternalLink
} from 'lucide'

const icons = { ArrowRight, ArrowUpRight, Download, LockKeyhole, FileKey, Archive, Plus,
  Search, ScanLine, CircleHelp, X, Ellipsis, Copy, ChevronRight, Eye, EyeOff, KeyRound,
  ImagePlus, Camera, Trash2, Upload, ShieldCheck, Pencil, RefreshCw, ExternalLink }

export const $ = (selector, root = document) => root.querySelector(selector)
export const text = (selector, value, root) => { $(selector, root).textContent = value }
export const on = (selector, handler, root) => { $(selector, root).onclick = handler }
export const icon = name => createElement(icons[name], { 'aria-hidden': 'true' })
export function decorate(root) {
  for (const el of root.querySelectorAll('[data-i]')) el.replaceWith(icon(el.dataset.i))
}
decorate(document)
decorate($('#card').content)

let toastTimer
export function notify(message) {
  clearTimeout(toastTimer)
  const toast = $('#toast')
  toast.textContent = message
  toast.hidden = !message
  if (message) toastTimer = setTimeout(() => notify(''), 3000)
}

const dialog = $('#dialog')
const body = $('#dialog-body')
let dispose = () => {}

export function closeDialog() {
  if (dialog.open) dialog.close()
  dispose()
  dispose = () => {}
  body.replaceChildren()
}
on('#close', closeDialog)
dialog.oncancel = e => { e.preventDefault(); closeDialog() }

// Only static, developer-authored markup is passed here. All account data uses
// textContent / value, including untrusted labels from QR codes and backups.
export function modal(title, markup, cleanup = () => {}) {
  closeDialog()
  dispose = cleanup
  text('#dialog-title', title)
  body.innerHTML = markup
  decorate(body)
  dialog.showModal()
  dialog.scrollTop = 0
  return body
}

export function passwordFields(container, label, confirm, autocomplete = 'new-password') {
  const field = (title, name, hint) => `
    <label>${title}<span class="field"><i data-i="LockKeyhole"></i>
    <input name="${name}" required type="password" placeholder="${hint}" autocomplete="${autocomplete}">
    <button class="icon eye" type="button" aria-label="显示${title}"><i data-i="Eye"></i></button>
    </span></label>`
  container.innerHTML = field(label, 'password', confirm ? '至少 8 个字符' : '请输入' + label)
    + (confirm ? field('确认' + label, 'repeat', '请再次输入' + label) : '')
  decorate(container)
  for (const button of container.querySelectorAll('.eye')) {
    const input = button.previousElementSibling
    const title = button.getAttribute('aria-label').slice(2)
    button.onclick = () => {
      const visible = input.type === 'password'
      input.type = visible ? 'text' : 'password'
      button.setAttribute('aria-label', (visible ? '隐藏' : '显示') + title)
      button.replaceChildren(icon(visible ? 'EyeOff' : 'Eye'))
    }
  }
}

export function readPassword(form) {
  const { password, repeat } = form.elements
  if (repeat && (Array.from(password.value).length < 8 || !password.value.trim())) {
    throw new Error('密码至少需要 8 个字符，且不能全为空白。')
  }
  if (repeat && password.value !== repeat.value) throw new Error('两次输入的密码不一致。')
  return password.value
}

export function friendly(error) {
  if (error?.name === 'QuotaExceededError') return '存储空间不足，请先备份账户。'
  if (typeof error?.code === 'string' || /^[\u4e00-\u9fff]/.test(error?.message)) return error.message
  return '操作未完成，请检查输入和浏览器权限后重试。'
}

export function submit(form, run) {
  form.onsubmit = async e => {
    e.preventDefault()
    const button = $('button[type=submit]', form)
    if (button.disabled) return
    text('.error', '', form)
    button.disabled = true
    form.setAttribute('aria-busy', 'true')
    try {
      await run(form)
    } catch (error) {
      if (form.isConnected) text('.error', friendly(error), form)
    } finally {
      button.disabled = false
      form.removeAttribute('aria-busy')
    }
  }
}
