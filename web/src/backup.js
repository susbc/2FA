import { exportBackup, importBackup, MAX_BACKUP_BYTES } from './vault.js'
import { uniqueAccounts } from './accounts.js'
import { $, modal, passwordFields, readPassword, submit, on, text } from './ui.js'

export function backupDialog(accounts, commit) {
  modal('备份与恢复', `
    <p>备份包含所有账户的密钥和 HOTP 计数，可与原生应用互相导入。请把备份文件和密码分开保管。</p>
    <button id="export" class="primary wide"><i data-i="Download"></i>导出加密备份</button>
    <button id="import" class="outline wide"><i data-i="Upload"></i>导入加密备份</button>`)
  $('#export').disabled = !accounts.length
  if (!accounts.length) text('#dialog-body p', '目前没有可导出的账户。可以导入原生版或网页版的加密备份。')
  on('#export', () => exportDialog(accounts))
  on('#import', () => restoreDialog(accounts, commit))
}

function exportDialog(accounts) {
  const body = modal('导出加密备份', `
    <form>
      <p>为备份设置独立密码。丢失后无法恢复，请妥善保存。</p>
      <div class="pass"></div>
      <p class="error" role="alert"></p>
      <button class="primary wide" type="submit">生成加密文件</button>
    </form>`)
  passwordFields($('.pass', body), '备份密码', true)
  submit($('form', body), async form => {
    const bytes = await exportBackup(accounts, readPassword(form))
    if (!form.isConnected) return
    const url = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' }))
    modal('加密备份已生成', `
      <p>请下载文件，并确认在设备之外保留副本。iPhone 可在「文件」的下载项中查看。</p>
      <a id="download" download="two_fa_backup.bin" class="primary wide"><i data-i="Download"></i>下载加密备份</a>
    `, () => URL.revokeObjectURL(url))
    $('#download').href = url
  })
}

// A new vault and its initial import commit in one transaction. For an existing
// vault, preserve local counters and never silently overwrite duplicate accounts.
export function restoreDialog(existing, commit) {
  const body = modal('导入加密备份', `
    <form>
      <label>加密备份文件（.bin）<input name="backup" type="file" required></label>
      <div class="pass"></div>
      <p class="error" role="alert"></p>
      <button class="primary wide" type="submit">解密并预览</button>
    </form>`)
  passwordFields($('.pass', body), '备份密码', false, 'off')
  submit($('form', body), async form => {
    const file = form.elements.backup.files[0]
    if (!file || file.size > MAX_BACKUP_BYTES) throw new Error('请选择不超过 16 MiB 的加密备份。')
    const bytes = new Uint8Array(await file.arrayBuffer())
    if (!form.isConnected) return
    const imported = await importBackup(bytes, readPassword(form))
    if (!form.isConnected) return
    const additions = uniqueAccounts(existing ?? [], imported)
    const preview = modal('确认恢复', `<form>
      <p id="import-summary"></p><ul class="preview"></ul>
      <div id="new-master"></div>
      <p class="error" role="alert"></p>
      <button class="primary wide" type="submit">确认导入</button></form>`)
    text('#import-summary', '将新增 ' + additions.length + ' 个账户，跳过 ' + (imported.length - additions.length) + ' 个重复项。')
    for (const account of additions.slice(0, 20)) {
      const li = document.createElement('li')
      li.textContent = [account.issuer, account.name].filter(Boolean).join(' · ') || '未命名账户'
      $('.preview', preview).append(li)
    }
    if (additions.length > 20) $('.preview', preview).append('仅显示前 20 项')
    if (!additions.length) {
      $('button[type=submit]', preview).disabled = true
      return
    }
    if (!existing) {
      passwordFields($('#new-master'), '本机主密码', true)
      text('button[type=submit]', '创建保险库并恢复', preview)
    }
    submit($('form', preview), form => commit(additions, existing ? null : readPassword(form)))
  })
}
