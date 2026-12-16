import { $, on, text, modal, submit, friendly, decorate } from './ui.js'
import { normalizeAccount, parseURI, accountKey } from './otp.js'
import { scanImage, startCamera } from './qr.js'

export function uniqueAccounts(existing, incoming) {
  const seen = new Map()
  const add = account => {
    const key = accountKey(account)
    if (!seen.has(key)) seen.set(key, new Set())
    const secrets = seen.get(key)
    if (secrets.has(account.secret)) return false
    secrets.add(account.secret)
    return true
  }
  existing.forEach(add)
  return incoming.filter(add)
}

const tabs = `
  <div class="tabs">
    <button id="scan">扫码</button>
    <button id="manual">手动输入</button>
    <button id="paste">粘贴链接</button>
  </div>`

const labels = `
  <label>服务名称<input name="issuer" placeholder="例如 GitHub" autocomplete="off"></label>
  <label>账户名<input name="name" placeholder="邮箱或用户名" autocomplete="off"></label>
  <label>分组（选填）<input name="group" placeholder="默认分组" autocomplete="off"></label>`
const errorLine = '<p class="error" role="alert"></p>'

function fillLabels(form, account) {
  for (const key of ['issuer', 'name', 'group']) form.elements[key].value = account[key]
  if (account.group === 'Default') form.elements.group.value = ''
}

function readLabels(form) {
  const { issuer, name, group } = form.elements
  if (!issuer.value.trim() && !name.value.trim()) throw new Error('请填写服务名称或账户名。')
  return { issuer: issuer.value.trim(), name: name.value.trim(), group: group.value.trim() || 'Default' }
}

export function addDialog(add, mode = 'scan', scanned = null) {
  let stopCamera
  const root = modal('添加账户', tabs + '<div id="entry"></div>', () => stopCamera?.())
  for (const key of ['scan', 'manual', 'paste']) {
    const tab = $('#' + key, root)
    tab.setAttribute('aria-pressed', String(key === mode))
    tab.onclick = () => addDialog(add, key)
  }
  const entry = $('#entry', root)
  if (mode === 'scan') {
    entry.innerHTML = `
      <div class="scan-area"><video hidden autoplay playsinline muted></video>
      <div id="scan-guide"><i data-i="ScanLine"></i><p>扫描服务提供的两步验证二维码</p></div></div>
      ${errorLine}
      <button class="primary wide" id="camera"><i data-i="Camera"></i>打开相机</button>
      <label class="outline wide choose"><i data-i="ImagePlus"></i>选择二维码图片<input id="picture" type="file" accept="image/*"></label>`
    stopCamera = scanPanel(entry, add)
  } else if (mode === 'paste') {
    entry.innerHTML = `<form>
      <label>验证链接<textarea name="uri" placeholder="otpauth://" required spellcheck="false" autocapitalize="off" autocomplete="off"></textarea></label>
      ${errorLine}<button type="submit" class="primary wide">读取账户</button></form>`
    submit($('form', entry), form => addDialog(add, 'manual', parseURI(form.elements.uri.value)))
  } else {
    entry.innerHTML = `
      <form>${labels}
      <label>密钥<input type="password" name="secret" autocomplete="off" autocapitalize="off" spellcheck="false" required placeholder="Base32 密钥"></label>
      <details><summary>高级设置</summary>
        <div class="split">
          <label>类型<select name="otp_type"><option value="totp">TOTP</option><option value="hotp">HOTP</option></select></label>
          <label>算法<select name="algorithm"><option>SHA1</option><option>SHA256</option><option>SHA512</option></select></label>
          <label>位数<select name="digits"><option>6</option><option>7</option><option>8</option></select></label>
          <label>周期（秒）<input name="period" type="number" inputmode="numeric" min="1" value="30" required></label>
          <label>计数器<input name="counter" type="number" inputmode="numeric" min="0" value="0" required></label>
        </div>
      </details>
      ${errorLine}<button type="submit" class="primary wide">保存账户</button></form>`
    const form = $('form', entry)
    const fields = form.elements
    if (scanned) {
      fillLabels(form, scanned)
      for (const key of ['secret', 'otp_type', 'algorithm', 'digits', 'counter', 'period']) {
        fields[key].value = scanned[key]
      }
      $('details', form).open = scanned.otp_type === 'hotp'
    }
    fields.otp_type.onchange = () => {
      for (const field of [fields.period, fields.counter]) {
        field.disabled = (field.name === 'period') === (fields.otp_type.value === 'hotp')
        field.parentElement.hidden = field.disabled
      }
    }
    fields.otp_type.onchange()
    submit(form, async () => {
      const data = readLabels(form)
      await add(normalizeAccount({
        ...data, secret: fields.secret.value, otp_type: fields.otp_type.value,
        algorithm: fields.algorithm.value, digits: Number(fields.digits.value),
        counter: fields.counter.disabled ? 0 : Number(fields.counter.value),
        period: fields.period.disabled ? 30 : Number(fields.period.value),
        is_github: /^(github|github\.com)$/i.test(data.issuer),
      }))
    })
  }
  decorate(entry)
}

function scanPanel(panel, add) {
  const camera = $('#camera', panel)
  const video = $('video', panel)
  const picture = $('#picture', panel)
  let stop, attempt = 0
  const finish = () => {
    attempt++
    stop?.()
    video.hidden = true
    $('#scan-guide', panel).hidden = false
    camera.disabled = false
  }
  const failure = error => {
    finish()
    text('.error', friendly(error), panel)
  }
  const decoded = value => {
    if (!panel.isConnected) return
    try { addDialog(add, 'manual', parseURI(value)) } catch (error) { failure(error) }
  }
  camera.onclick = async () => {
    const id = ++attempt
    camera.disabled = true
    video.hidden = false
    $('#scan-guide', panel).hidden = true
    text('.error', '', panel)
    try {
      const halt = await startCamera(video, decoded, failure)
      if (id !== attempt || !panel.isConnected) return halt()
      stop = halt
    } catch (error) { if (id === attempt) failure(error) }
  }
  picture.onchange = async () => {
    const [file] = picture.files
    if (!file) return
    picture.value = ''
    finish()
    const id = attempt
    try {
      const result = await scanImage(file)
      if (id === attempt) decoded(result)
    } catch (error) { if (id === attempt) failure(error) }
  }
  const hide = () => { if (document.hidden) finish() }
  document.addEventListener('visibilitychange', hide)
  return () => {
    finish()
    document.removeEventListener('visibilitychange', hide)
  }
}

export function editDialog(account, save, remove) {
  const root = modal('管理账户', `<form>${labels}
    <p id="parameters" class="hint"></p>${errorLine}
    <button type="submit" class="primary wide">保存修改</button>
    <button type="button" class="link danger wide" id="delete"><i data-i="Trash2"></i>删除账户</button>
  </form>`)
  const form = $('form', root)
  fillLabels(form, account)
  const type = account.otp_type === 'hotp' ? 'HOTP · 计数 ' + account.counter : 'TOTP · ' + account.period + ' 秒'
  text('#parameters', type + ' · ' + account.algorithm + ' · ' + account.digits + ' 位')
  submit(form, () => save({ ...account, ...readLabels(form) }))
  on('#delete', () => {
    const confirmation = modal('确认删除账户？', `<form>
      <p class="identity confirm-name"></p>
      <p>删除后无法通过此设备生成该账户的验证码。请先确认有可用的备份或其他登录方式。</p>
      ${errorLine}<button type="submit" class="primary danger wide">确认删除</button>
    </form>`)
    text('.confirm-name', [account.issuer, account.name].filter(Boolean).join(' · '))
    submit($('form', confirmation), remove)
  })
}
