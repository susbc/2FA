import { once } from 'node:events'
import { readFile, readdir } from 'node:fs/promises'
import { createServer } from 'node:http'
import { extname, join, relative, sep } from 'node:path'
import { expect, test } from '@playwright/test'

test.use({ serviceWorkers: 'allow' })

const types = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css',
  '.webmanifest': 'application/manifest+json', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.txt': 'text/plain',
}

// Serve an isolated copy per test. Chromium fetches the worker outside page.route().
async function serveRelease() {
  const dist = join(import.meta.dirname, '..', 'dist')
  const assets = new Map()
  for (const entry of await readdir(dist, { recursive: true, withFileTypes: true })) {
    if (!entry.isFile()) continue
    const path = join(entry.parentPath, entry.name)
    assets.set('/2FA/' + relative(dist, path).split(sep).join('/'), await readFile(path))
  }
  const server = createServer((request, response) => {
    const path = request.url.split('?')[0]
    const file = path === '/2FA/' ? '/2FA/index.html' : path
    if (!assets.has(file)) return response.writeHead(404).end()
    response.writeHead(200, {
      'Content-Type': types[extname(file)] || 'application/octet-stream',
      'Cache-Control': 'no-store',
    })
    response.end(assets.get(file))
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  return {
    url: 'http://127.0.0.1:' + server.address().port + '/2FA/',
    publish() {
      // Only the cache version changes. All asset digests remain valid.
      const worker = assets.get('/2FA/sw.js').toString()
      const next = worker.replace(/^(const cacheName = .+)$/m, "$1 + '-next'")
      expect(next).not.toBe(worker)
      assets.set('/2FA/sw.js', next)
    },
    close() {
      server.close()
      server.closeAllConnections()
    },
  }
}

test('离线缓存可启动，更新等待用户确认，锁定刷新后保留账户及 HOTP 计数', async ({ page, context }) => {
  const release = await serveRelease()
  try {
    await page.goto(release.url)
    await expect(page.locator('#network')).toHaveText('离线就绪')
    await page.waitForFunction(() => navigator.serviceWorker.controller?.state === 'activated')
    const cacheNames = () => page.evaluate(() => caches.keys())
    const initial = await cacheNames()
    expect(initial).toHaveLength(1)

    await context.setOffline(true)
    const response = await page.reload()
    expect(response.fromServiceWorker()).toBe(true)
    await expect(page.locator('#network')).toHaveText('离线就绪')
    const password = '本地测试密码 2026'
    const master = page.locator('#login [name=password]')
    const submit = page.locator('#login [type=submit]')
    await master.fill(password)
    await page.locator('#login [name=repeat]').fill(password)
    await submit.click()
    await page.locator('#add').click()
    await page.locator('#paste').click()
    await page.locator('[name=uri]').fill(
      'otpauth://hotp/Example:demo?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&counter=0')
    await page.getByRole('button', { name: '读取账户' }).click()
    await page.getByRole('button', { name: '保存账户' }).click()
    const code = page.locator('#accounts .copy strong')
    await expect(code).toHaveText('755 224')
    await expect(page.locator('#update')).toBeHidden()

    // The real online event triggers the application's update check.
    release.publish()
    await context.setOffline(false)
    await expect(page.getByText('发现新版本')).toBeVisible()
    expect(await page.evaluate(async () => (await navigator.serviceWorker.ready).waiting?.state))
      .toBe('installed')
    await page.getByRole('button', { name: '下一组' }).click()
    await expect(code).toHaveText('287 082')

    // The lock screen also appears before navigation. Wait for an actual reload.
    await Promise.all([
      page.waitForEvent('load'),
      page.getByRole('button', { name: '锁定并更新' }).click(),
    ])
    await expect(page.getByRole('heading', { name: '解锁保险库' })).toBeVisible()
    await expect(page.locator('#update')).toBeHidden()
    await expect(code).toHaveCount(0)
    await expect.poll(cacheNames).toEqual([initial[0] + '-next'])
    await master.fill(password)
    await submit.click()
    await expect(page.locator('#accounts .identity p')).toHaveText('demo')
    await expect(code).toHaveText('287 082')
  } finally {
    release.close()
  }
})
