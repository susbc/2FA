import { $, on, modal, text } from './ui.js'

const standalone = () => navigator.standalone || matchMedia('(display-mode: standalone)').matches
let prompt, registration, accepting = false

function installHelp() {
  const apple = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
  const instructions = {
    apple: '<h3>iPhone · Safari</h3><p>点工具栏的「共享」→「添加到主屏幕」。如有「作为网页 App 打开」，请开启后点「添加」。</p>',
    other: '<h3>Android 和电脑</h3><p>在 Chrome 或 Edge 的菜单中选择「安装应用」或「添加到主屏幕」，也可点地址栏的安装图标。</p>',
  }
  modal('安装应用', (apple ? instructions.apple + instructions.other : instructions.other + instructions.apple) +
    '<p class="note">安装后，先联网从图标打开，等待「离线就绪」再创建保险库。iPhone 上原浏览器的账户不会自动复制，请先导出加密备份。</p>')
}

window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault()
  prompt = event
})
window.addEventListener('appinstalled', () => {
  $('#install').hidden = true
  prompt = undefined
})
$('#install').hidden = standalone()
on('#install', async () => {
  if (!prompt) return installHelp()
  const invitation = prompt
  prompt = undefined
  try {
    await invitation.prompt()
    await invitation.userChoice
  } catch { installHelp() }
})

on('#help', () => {
  modal('使用帮助', `
  <h3>添加与使用验证码</h3>
  <p>在网站的两步验证设置中找到验证器二维码。解锁后点「添加账户」扫码、选择图片或输入密钥。点击验证码复制，HOTP 仅在点「下一组」时推进。</p>
  <h3>备份与迁移</h3>
  <p>在「备份与恢复」中导出加密的 .bin 文件。换设备或从浏览器改用主屏幕应用时，请在新环境导入。网页版和 Android、iOS 原生版可互相导入。</p>
  <p class="note">账户仅保存在当前浏览器中。清除数据或浏览器回收存储空间都可能导致账户丢失。请另存备份、备份密码和各网站恢复码。</p>
  <button id="instructions" class="outline wide">查看安装步骤</button>
  `)
  on('#instructions', installHelp)
})

on('#about', () => {
  modal('关于与支持', `
    <div class="brand"><img src="./brand.png" alt="溯算编程" width="86" height="86">
    <div><h3>2FA Authenticator</h3><p>溯算编程 · PWA</p>
    <a href="mailto:sscode@yeah.net">sscode@yeah.net</a></div></div>
    <p>反馈问题请勿发送主密码、密钥、验证码或账户二维码。</p>
    <div class="tabs"><button id="contact">联系作者</button><button id="wechat">微信赞助</button><button id="alipay">支付宝赞助</button></div>
    <img class="support" alt="" id="support-image"><p class="hint" id="support-title"></p>
    <a class="link" href="./licenses.txt" target="_blank" rel="noopener">开源许可</a>
  `)
  const tabs = [
    ['contact', 'wechat-contact', '添加作者微信'],
    ['wechat', 'wechat-pay', '微信支付 · 自愿赞助'],
    ['alipay', 'alipay', '支付宝 · 自愿赞助'],
  ]
  for (const [id, file, label] of tabs) on('#' + id, () => {
    for (const [key] of tabs) $('#' + key).setAttribute('aria-pressed', String(key === id))
    const image = $('#support-image')
    image.src = './support/' + file + '.jpg'
    image.alt = label
    text('#support-title', label)
  })
  $('#contact').click()
})

function showWaiting() {
  if (registration?.waiting && navigator.serviceWorker.controller) $('#update').hidden = false
}

export function checkUpdate() {
  if (!registration || !navigator.onLine) return
  showWaiting()
  registration.update().catch(() => {}) // Offline use must not depend on the update server.
}

export async function offlineSupport(lock) {
  const status = $('#network')
  const unavailable = () => {
    status.textContent = '离线未就绪'
    status.className = 'warning'
  }
  if (!('serviceWorker' in navigator)) return unavailable()
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (accepting) location.reload()
  })
  on('#later', () => { $('#update').hidden = true })
  on('#reload', () => {
    lock()
    accepting = true
    if (registration?.waiting) registration.waiting.postMessage({ type: 'SKIP_WAITING' })
    else location.reload()
  })
  try {
    registration = await navigator.serviceWorker.register('./sw.js', { updateViaCache: 'none' })
    function watch() {
      const worker = registration.installing
      worker?.addEventListener('statechange', () => {
        if (worker.state === 'installed') showWaiting()
        if (worker.state === 'redundant' && !registration.active) unavailable()
      })
      showWaiting()
    }
    registration.addEventListener('updatefound', watch)
    watch()
    window.addEventListener('online', checkUpdate)
    await navigator.serviceWorker.ready
    status.textContent = '离线就绪'
    status.className = 'ready'
  } catch { unavailable() }
}
