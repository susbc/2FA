import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const password = '仅测试 - 本机 master'
const secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
const backupPass = '测试 backup 🔒'
const file = bytes => ({ name: 'two_fa_backup.bin', mimeType: 'application/octet-stream', buffer: bytes })

async function login(page, creating = false, value = password) {
  const gate = page.locator('#login')
  await gate.locator('[name=password]').fill(value)
  if (creating) await gate.locator('[name=repeat]').fill(value)
  await gate.locator('[type=submit]').click()
}

async function addHOTP(page) {
  await page.locator('#add').click()
  await page.locator('#manual').click()
  const form = page.locator('dialog form')
  await form.locator('[name=issuer]').fill('Work')
  await form.locator('[name=name]').fill('test@example.invalid')
  await form.locator('[name=secret]').fill(secret)
  await form.locator('[name=group]').fill('演示')
  await form.locator('summary').click()
  await form.locator('[name=otp_type]').selectOption('hotp')
  await form.locator('[type=submit]').click()
  await expect(page.locator('.copy strong')).toHaveText('755 224')
}

test('安装资源在项目作用域，断网重开及锁定后从密文恢复', async ({ page, context }) => {
  const requests = []
  page.on('request', request => requests.push(request))
  await page.goto('./')
  await expect(page.locator('#network')).toHaveText('离线就绪')
  const manifest = await page.evaluate(async () => {
    const url = document.querySelector('[rel=manifest]').href
    const app = await (await fetch(url)).json()
    return [new URL(app.start_url, url).pathname, new URL(app.scope, url).pathname, app.display]
  })
  expect(manifest).toEqual(['/2FA/', '/2FA/', 'standalone'])
  await login(page, true)
  await addHOTP(page)
  await page.locator('.advance').click()
  await expect(page.locator('.copy strong')).toHaveText('287 082')
  await page.locator('#search').fill('another')
  await expect(page.locator('.account')).toHaveCount(0)
  await page.locator('#search').fill('example')
  await expect(page.locator('.account')).toHaveCount(1)
  await page.locator('#lock').click()
  await expect(page.locator('body')).not.toContainText('test@example.invalid')
  await expect(page.locator('#search')).toHaveValue('')
  await expect(page.locator('#accounts')).toBeEmpty()
  await context.setOffline(true)
  await page.reload()
  await login(page, false, 'error')
  await expect(page.locator('#login .error')).toContainText('主密码错误')
  await login(page)
  await expect(page.locator('.copy strong')).toHaveText('287 082')
  for (const request of requests) {
    if (request.url().startsWith('blob:')) continue
    expect(request.method()).toBe('GET')
    expect(request.url().startsWith(new URL('./', page.url()).href)).toBe(true)
    expect(request.url()).not.toContain(secret)
    expect(new URL(request.url()).search).toBe('')
  }
})

test('导出后在独立浏览器恢复，错误密码不写库，重复导入保留新计数', async ({ page, browser, baseURL }) => {
  await page.goto('./')
  await login(page, true)
  await addHOTP(page)
  await page.locator('#backup').click()
  await page.locator('#export').click()
  await page.locator('dialog [name=password]').fill(backupPass)
  await page.locator('dialog [name=repeat]').fill(backupPass)
  await page.locator('dialog [type=submit]').click()
  const download = page.waitForEvent('download')
  await page.locator('#download').click()
  const data = await readFile(await (await download).path())
  expect(data.includes(secret)).toBe(false)

  const fresh = await browser.newContext({ baseURL })
  try {
    const target = await fresh.newPage()
    await target.goto('./')
    await target.locator('#restore').click()
    const restore = async pass => {
      await target.locator('[name=backup]').setInputFiles(file(data))
      await target.locator('dialog [name=password]').fill(pass)
      await target.locator('dialog [type=submit]').click()
    }
    await restore('wrong')
    await expect(target.locator('dialog .error')).toContainText('备份密码错误')
    await restore(backupPass)
    await expect(target.locator('#import-summary')).toContainText('新增 1')
    await target.locator('dialog [name=password]').fill(password)
    await target.locator('dialog [name=repeat]').fill(password)
    await target.locator('dialog [type=submit]').click()
    await expect(target.locator('.copy strong')).toHaveText('755 224')
    await target.locator('.advance').click()
    await expect(target.locator('.copy strong')).toHaveText('287 082')
    await target.locator('#backup').click()
    await target.locator('#import').click()
    await restore(backupPass)
    await expect(target.locator('#import-summary')).toContainText('跳过 1')
    await expect(target.locator('dialog [type=submit]')).toBeDisabled()
    await target.locator('#close').click()
    await expect(target.locator('.copy strong')).toHaveText('287 082')
  } finally { await fresh.close() }
})

test('读取原生版加密备份，编辑和删除需明确提交', async ({ page }) => {
  await page.goto('./')
  await login(page, true)
  const data = await readFile(new URL('../tests/native-backup.txt', import.meta.url), 'utf8')
  await page.locator('#backup').click()
  await page.locator('#import').click()
  await page.locator('[name=backup]').setInputFiles(file(Buffer.from(data, 'base64')))
  await page.locator('dialog [name=password]').fill('备份密码🔑')
  await page.locator('dialog [type=submit]').click()
  await expect(page.locator('#import-summary')).toContainText('新增 2')
  await expect(page.locator('#accounts')).toBeEmpty()
  await page.locator('dialog [type=submit]').click()
  await expect(page.locator('.account')).toHaveCount(2)
  await page.locator('#group').selectOption('工作')
  await page.locator('.manage').click()
  await expect(page.locator('#parameters')).toContainText('计数 23')
  await page.locator('dialog [name=name]').fill('new-name')
  await page.locator('dialog [type=submit]').click()
  await expect(page.locator('.identity p')).toHaveText('new-name')
  await page.locator('.manage').click()
  await page.locator('#delete').click()
  await page.locator('#close').click()
  await expect(page.locator('.identity p')).toHaveText('new-name')
  await page.locator('.manage').click()
  await page.locator('#delete').click()
  await page.getByRole('button', { name: '确认删除' }).click()
  await expect(page.locator('#total')).toHaveText('1')
  await expect(page.locator('.identity h3')).toHaveText('GitHub')
})

test('闲置超时自动锁定并清除未提交的密钥', async ({ page }) => {
  await page.clock.install()
  await page.goto('./')
  await login(page, true)
  await page.locator('#add').click()
  await page.locator('#manual').click()
  await page.locator('[name=secret]').fill(secret)
  await page.clock.fastForward(301000)
  await expect(page.locator('#gate-title')).toHaveText('解锁保险库')
  await expect(page.locator('dialog')).toBeHidden()
  await expect(page.locator('[name=secret]')).toHaveCount(0)
})

test('过期标签页不能回退另一标签页的 HOTP 计数', async ({ page, context }) => {
  await page.goto('./')
  await login(page, true)
  await addHOTP(page)
  const other = await context.newPage()
  await other.goto('./')
  await login(other)
  await expect(other.locator('.copy strong')).toHaveText('755 224')
  await other.locator('.advance').click()
  await expect(other.locator('.copy strong')).toHaveText('287 082')
  await other.close()
  await page.locator('.advance').click()
  await expect(page.locator('#login .error')).toContainText('其他页面更新')
  await login(page)
  await expect(page.locator('.copy strong')).toHaveText('287 082')
})
