import { createHash } from 'node:crypto'
import { copyFile, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises'
import { basename, join } from 'node:path'
import { build } from 'esbuild'
import sharp from 'sharp'

const root = import.meta.dirname
const out = join(root, 'dist')
const assets = join(root, '..', 'assets')
const text = path => readFile(join(root, path), 'utf8')
const hash = data => createHash('sha256').update(data).digest('hex')

await rm(out, { recursive: true, force: true })
await mkdir(join(out, 'support'), { recursive: true })

// Bundle runtime dependencies locally, including the WebAssembly for Argon2id.
const { outputFiles } = await build({
  absWorkingDir: root,
  entryPoints: ['src/app.js', 'src/style.css'],
  outdir: out,
  entryNames: '[name]-[hash]',
  bundle: true,
  platform: 'browser',
  format: 'esm',
  target: 'es2020',
  minify: true,
  legalComments: 'inline',
  write: false,
})
let html = await text('public/index.html')
for (const file of outputFiles) {
  const name = basename(file.path)
  const original = name.endsWith('.css') ? './style.css' : './app.js'
  if (!html.includes(original)) throw new Error('No HTML entry for ' + name)
  html = html.replace(original, './' + name)
  await writeFile(file.path, file.contents)
}
await writeFile(join(out, 'index.html'), html)

// Explicit public files only. Never include the project tree or local test data.
for (const name of ['manifest.webmanifest', 'mark.svg', 'shield.svg']) {
  await copyFile(join(root, 'public', name), join(out, name))
}
for (const name of ['alipay.jpg', 'wechat-contact.jpg', 'wechat-pay.jpg']) {
  await copyFile(join(assets, 'support', name), join(out, 'support', name))
}
await sharp(join(assets, 'icon.png')).resize(192, 192).png().toFile(join(out, 'brand.png'))

const mark = await text('public/mark.svg')
// Apple and Android apply their own masks. Keep the gradient opaque to the edges.
const square = mark.replace(/\srx="[^"]+"/, '')
for (const [name, size, svg] of [
  ['icon-192', 192, mark], ['icon-512', 512, mark],
  ['icon-maskable', 512, square], ['apple-touch-icon', 180, square],
]) {
  const image = sharp(Buffer.from(svg), { density: 1152 }).resize(size, size)
  if (svg === square) image.flatten({ background: '#007567' })
  await image.png().toFile(join(out, name + '.png'))
}

const { dependencies } = JSON.parse(await text('package.json'))
const licenses = ['2FA Authenticator\n\n' + await text('../LICENSE')]
for (const name of Object.keys(dependencies).sort()) {
  const { version } = JSON.parse(await text('node_modules/' + name + '/package.json'))
  licenses.push(name + ' ' + version + '\n\n' + await text('node_modules/' + name + '/LICENSE'))
}
await writeFile(join(out, 'licenses.txt'), licenses.join('\n\n'))

// Publish a deterministic, content-addressed snapshot. Include the worker itself
// in the version so a worker-only change cannot reuse the serving cache on install.
const files = {}
const entries = await readdir(out, { withFileTypes: true, recursive: true })
for (const entry of entries.filter(e => e.isFile()).sort((a, b) => a.name.localeCompare(b.name))) {
  const path = join(entry.parentPath, entry.name)
  const name = path.slice(out.length + 1).replaceAll('\\', '/')
  files[name] = hash(await readFile(path))
}
const template = await text('src/sw.js')
const list = JSON.stringify(files)
const version = hash(template + list)
const worker = template.replace('__ASSET_DIGESTS__', list).replace('__CACHE_VERSION__', version)
await writeFile(join(out, 'sw.js'), worker)
console.log('Built ' + Object.keys(files).length + ' offline files (' + version.slice(0, 12) + ')')
