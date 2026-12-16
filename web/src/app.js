import { hasVault, unlockVault, createVault } from './vault.js'
import { generateCode } from './otp.js'
import { uniqueAccounts, addDialog, editDialog } from './accounts.js'
import { restoreDialog, backupDialog } from './backup.js'
import { checkUpdate, offlineSupport } from './platform.js'
import { $, on, text, notify, closeDialog, modal, passwordFields, readPassword, submit, friendly } from './ui.js'

const idleLimit = 5 * 60 * 1000
let vault = null
let lifetime = 0
let lastActivity = 0
let refreshTimer
let attempts = 0
let retryAt = 0
let cards = []

function gate(created) {
  $('#starting').hidden = true
  $('#login').hidden = false
  $('#restore-section').hidden = created
  $('#forgot').hidden = !created
  text('#gate-title', created ? '解锁保险库' : '创建保险库')
  text('#intro', created ? '输入主密码，查看本机的验证码。' : '设置主密码，保护这台设备上的验证账户。')
  text('#submit-text', created ? '解锁' : '创建保险库')
  text('#login .error', '')
  passwordFields($('#passwords'), '主密码', !created, created ? 'current-password' : 'new-password')
  submit($('#login'), async form => {
    const password = readPassword(form)
    const stamp = lifetime
    if (Date.now() < retryAt) throw new Error('尝试次数过多，请在 30 秒后重试。')
    try {
      const handle = await (created ? unlockVault(password) : createVault(password))
      if (stamp !== lifetime) return handle.lock()
      enter(handle)
    } catch (error) {
      if (stamp !== lifetime) return
      if (error.code === 'CONFLICT') gate(true)
      if (error.code === 'INVALID_VAULT') {
        form.elements.password.value = ''
        if (++attempts >= 5) {
          retryAt = Date.now() + 30000
          attempts = 0
          throw new Error('尝试次数过多，请在 30 秒后重试。')
        }
      }
      throw error
    }
  })
}

function enter(handle) {
  lifetime++
  attempts = retryAt = 0
  closeDialog()
  vault = handle
  lastActivity = Date.now()
  $('#passwords').replaceChildren()
  $('#gate').hidden = true
  $('#lock').hidden = $('#vault').hidden = false
  render()
  refreshTimer = setInterval(tick, 500)
  checkUpdate()
}

function lock() {
  lifetime++
  closeDialog()
  notify('')
  if (!vault) {
    $('#login').reset()
    return
  }
  clearInterval(refreshTimer)
  vault.lock()
  vault = null
  cards = []
  $('#accounts').replaceChildren()
  $('#search').value = ''
  $('#group').replaceChildren(new Option('全部分组', ''))
  text('#total', '')
  $('#lock').hidden = $('#vault').hidden = true
  gate(true)
  $('#gate').hidden = false
}

function active() {
  if (vault && (Date.now() - lastActivity >= idleLimit || Date.now() < lastActivity)) lock()
  return vault !== null
}
for (const type of ['pointerdown', 'keydown', 'input', 'wheel', 'touchmove']) {
  document.addEventListener(type, () => {
    if (active()) lastActivity = Date.now()
  }, { capture: true, passive: true })
}
window.addEventListener('pagehide', lock)
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && active()) tick()
})
on('#lock', lock)
on('#forgot', () => modal('忘记主密码？', `
  <p>主密码无法重置。可在另一设备或浏览器中，从加密备份恢复账户。不要清除当前浏览器的数据。</p>
  <p>没有备份时，请使用各网站的恢复码或联系对应网站找回账户。</p>`))
on('#restore', () => restoreDialog(null, async (accounts, password) => {
  const stamp = lifetime
  const form = $('#dialog-body form')
  try {
    const handle = await createVault(password, accounts)
    if (stamp !== lifetime || !form.isConnected) {
      handle.lock()
      if (!vault) gate(true)
      return
    }
    enter(handle)
    notify('已从备份恢复账户')
  } catch (error) {
    if (error.code === 'CONFLICT' && !vault) gate(true)
    throw error
  }
}))

async function commit(items, message) {
  if (!active()) return
  const target = vault
  try {
    await target.save(items)
  } catch (error) {
    if (vault !== target) return
    if (error.code === 'CONFLICT') {
      lock()
      text('#login .error', error.message)
      return
    }
    throw error
  }
  if (vault !== target || !active()) return
  closeDialog()
  render()
  notify(message)
}

function add() {
  if (!active()) return
  addDialog(account => {
    if (!uniqueAccounts(vault.accounts, [account]).length) throw new Error('该账户已存在。')
    $('#search').value = $('#group').value = ''
    return commit([...vault.accounts, account], '已添加账户')
  })
}
on('#add', add)
on('#first', add)
on('#backup', () => {
  if (active()) backupDialog(vault.accounts, additions => {
    $('#search').value = $('#group').value = ''
    return commit([...vault.accounts, ...additions], '已导入 ' + additions.length + ' 个账户')
  })
})

function render() {
  const accounts = vault.accounts
  text('#total', accounts.length)
  const groups = new Set(accounts.map(account => account.group))
  const select = $('#group')
  const selected = select.value
  select.replaceChildren(new Option('全部分组', ''))
  for (const group of groups) {
    if (group) select.add(new Option(group === 'Default' ? '默认分组' : group, group))
  }
  if (groups.has(selected)) select.value = selected
  $('.filters').hidden = $('#timer-hint').hidden = !accounts.length
  $('#empty').hidden = Boolean(accounts.length)
  filter()
}

function filter() {
  if (!active()) return
  const group = $('#group').value
  const query = $('#search').value.trim().toLowerCase()
  const matches = vault.accounts.filter(account =>
    (!group || account.group === group) &&
    (account.name + ' ' + account.issuer).toLowerCase().includes(query)
  )
  cards = matches.map(makeCard)
  const list = $('#accounts')
  list.replaceChildren(...cards.map(card => card.node))
  if (!matches.length && vault.accounts.length) {
    const p = document.createElement('p')
    p.className = 'hint'
    p.textContent = '没有匹配的账户，请更换关键词或分组。'
    list.append(p)
  }
  tick()
}
$('#search').oninput = filter
$('#group').onchange = filter

function makeCard(account) {
  const node = $('#card').content.firstElementChild.cloneNode(true)
  const name = account.issuer || account.name || '未命名账户'
  text('.identity h3', name, node)
  text('.identity p', account.issuer && account.name ? account.name : account.otp_type.toUpperCase(), node)
  text('.initial', Array.from(name)[0].toUpperCase(), node)
  const tone = Array.from(name).reduce((value, letter) => value * 31 + letter.codePointAt(0) | 0, 0)
  $('.initial', node).classList.add('tone' + (tone & 3))
  const hotp = account.otp_type === 'hotp'
  $('.advance', node).hidden = !hotp
  $('.countdown', node).hidden = hotp
  const card = { node, account, step: null, code: '' }
  on('.copy', async () => {
    if (!active() || !node.isConnected || !card.code) return
    if (!hotp && card.step !== Math.floor(Date.now() / (1000 * account.period))) {
      tick()
      return notify('验证码已刷新，请重新复制')
    }
    try {
      await navigator.clipboard.writeText(card.code)
      if (node.isConnected) notify('验证码已复制')
    } catch {
      if (node.isConnected) notify('无法访问剪贴板，请手动输入验证码')
    }
  }, node)
  on('.advance', async event => {
    if (!active() || !node.isConnected) return
    const button = event.currentTarget
    button.disabled = true
    try {
      await commit(vault.accounts.map(item => item.id === account.id
        ? { ...item, counter: item.counter + 1 } : item), '已生成下一组验证码')
    } catch (error) { notify(friendly(error)) } finally { button.disabled = false }
  }, node)
  on('.manage', () => {
    if (!active() || !node.isConnected) return
    const others = vault.accounts.filter(item => item.id !== account.id)
    editDialog(account, updated => {
      if (!uniqueAccounts(others, [updated]).length) throw new Error('相同账户已存在。')
      return commit(vault.accounts.map(item => item.id === updated.id ? updated : item), '已保存修改')
    }, () => commit(others, '已删除账户'))
  }, node)
  return card
}

function tick() {
  if (!active() || document.hidden) return
  const now = Date.now()
  const seconds = Math.floor(now / 1000)
  for (const card of cards) {
    const { account, node } = card
    const timed = account.otp_type === 'totp'
    const step = timed ? Math.floor(seconds / account.period) : account.counter
    if (timed) {
      const remaining = account.period - seconds % account.period
      text('.countdown span', remaining > 999 ? '…' : remaining, node)
      $('.time', node).setAttribute('stroke-dasharray', remaining * 100 / account.period + ' 100')
      $('.countdown', node).classList.toggle('urgent', remaining <= 5)
    }
    if (card.step === step) continue
    card.step = step
    card.code = ''
    generateCode(account, now).then(code => {
      if (node.isConnected && card.step === step) {
        card.code = code
        const split = Math.floor(code.length / 2)
        text('.copy strong', code.slice(0, split) + ' ' + code.slice(split), node)
      }
    }).catch(() => text('.copy strong', '暂不可用', node))
  }
}

async function init() {
  try {
    if (self !== top) throw new Error('请直接打开验证器网页。')
    if (!crypto.subtle || !crypto.randomUUID || !window.WebAssembly) {
      throw new Error('请通过 HTTPS 使用支持 Web Crypto 和 WebAssembly 的新版浏览器。')
    }
    gate(await hasVault())
    offlineSupport(lock)
  } catch (error) {
    text('#starting', friendly(error))
    text('#network', '未就绪')
  }
}
init()
