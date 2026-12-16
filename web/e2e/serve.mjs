// Test under the same project path as GitHub Pages, never expose the repository.
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { extname } from 'node:path'
const types = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css',
  '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg',
  '.webmanifest': 'application/manifest+json',
}
createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname
  try {
    if (!/^\/2FA\/(support\/)?[\w.-]*$/.test(path)) throw new Error()
    const name = path.slice(5) || 'index.html'
    const data = await readFile('dist/' + name)
    res.writeHead(200, { 'Content-Type': types[extname(name)] || 'text/plain', 'Cache-Control': 'no-cache' }).end(data)
  } catch { res.writeHead(404).end() }
}).listen(4173, '127.0.0.1')
