import { expect, test } from '@playwright/test'
import QRCode from 'qrcode'

const password = '示例密码 2026'
const secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'

async function openAddDialog(page) {
  await page.goto('./')
  await page.locator('#login [name=password]').fill(password)
  await page.locator('#login [name=repeat]').fill(password)
  await page.locator('#login [type=submit]').click()
  await page.locator('#add').click()
  return page.getByRole('dialog')
}

test('导入真实二维码 PNG，标签作为文本展示，重新解锁后仍能生成正确验证码', async ({ page }) => {
  const dialog = await openAddDialog(page)
  const label = '<b id="qr-label">小明</b>'
  const uri = 'otpauth://hotp/Example:' + encodeURIComponent(label) + '?secret=' + secret + '&counter=0'
  const buffer = await QRCode.toBuffer(uri, { type: 'png', scale: 6 })
  await dialog.locator('#picture').setInputFiles({ name: 'account.png', mimeType: 'image/png', buffer })

  await expect(dialog.locator('[name=name]')).toHaveValue(label)
  await expect(dialog.locator('[name=otp_type]')).toHaveValue('hotp')
  await dialog.getByRole('button', { name: '保存账户' }).click()
  const accounts = page.locator('#accounts')
  await expect(accounts.locator('article.account')).toHaveCount(1)
  await expect(accounts.locator('.identity h3')).toHaveText('Example')
  await expect(accounts.locator('.identity p')).toHaveText(label)
  await expect(page.locator('#qr-label')).toHaveCount(0)
  await expect(accounts).not.toContainText(secret)
  await expect(accounts.locator('.copy strong')).toHaveText(/755\s*224/)

  await page.locator('#lock').click()
  await page.locator('#login [name=password]').fill(password)
  await page.locator('#login [type=submit]').click()
  await expect(accounts).toContainText(label)
  await expect(page.locator('#qr-label')).toHaveCount(0)
  await expect(accounts.locator('.copy strong')).toHaveText(/755\s*224/)
})

test('拒绝相机权限后显示中文说明，仍可选择图片', async ({ page }) => {
  await page.addInitScript(() => {
    // Never request access to the host machine's camera.
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: async () => { throw new DOMException('Denied', 'NotAllowedError') } },
    })
  })
  const dialog = await openAddDialog(page)
  const camera = dialog.getByRole('button', { name: '打开相机' })
  await camera.click()
  await expect(dialog.getByRole('alert')).toContainText('相机权限被拒绝')
  await expect(camera).toBeEnabled()
  await expect(dialog.locator('video')).toBeHidden()
  const buffer = await QRCode.toBuffer('otpauth://totp/Example:alice?secret=' + secret)
  await dialog.locator('#picture').setInputFiles({ name: 'fallback.png', mimeType: 'image/png', buffer })
  await expect(dialog.locator('[name=name]')).toHaveValue('alice')
  await expect(page.locator('#accounts article')).toHaveCount(0)
})

test('粘贴链接时先检查错误，再保留编码标签和高级参数', async ({ page }) => {
  const dialog = await openAddDialog(page)
  await dialog.getByRole('button', { name: '粘贴链接' }).click()
  const field = dialog.locator('textarea[name=uri]')
  const read = dialog.getByRole('button', { name: '读取账户' })
  const prefix = 'otpauth://totp/Work%3Aalice%3Adev?issuer=Work&secret=' + secret
  await field.fill(prefix + '&period=0')
  await read.click()
  await expect(dialog.getByRole('alert')).toContainText('周期')
  await expect(dialog.getByRole('alert')).not.toContainText(secret)
  await field.fill(prefix + '&period=300&digits=8&algorithm=SHA256')
  await read.click()
  await expect(dialog.locator('[name=name]')).toHaveValue('alice:dev')
  await expect(dialog.locator('[name=period]')).toHaveValue('300')
  await expect(dialog.locator('[name=algorithm]')).toHaveValue('SHA256')
  await dialog.getByRole('button', { name: '保存账户' }).click()
  await expect(page.locator('#accounts .copy strong')).toHaveText(/\d{4}\s*\d{4}/)
})
