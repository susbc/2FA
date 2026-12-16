const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
const hashes = { SHA1: 'SHA-1', SHA256: 'SHA-256', SHA512: 'SHA-512' }

function decodeSecret(value) {
  const invalid = () => new Error('密钥必须是有效的 Base32 字符串')
  if (typeof value !== 'string' || /[^\x00-\x7f]/.test(value)) throw invalid()
  const input = value.replace(/[\s\x1c-\x1f]/g, '').toUpperCase()
  if (!input) throw new Error('请输入密钥')
  if (!/^[A-Z2-7]+={0,6}$/.test(input)) throw invalid()

  const raw = input.replace(/=+$/, '')
  if (![0, 2, 4, 5, 7].includes(raw.length % 8) ||
      (raw.length !== input.length && input.length % 8 !== 0)) throw invalid()
  const bytes = new Uint8Array(Math.floor(raw.length * 5 / 8))
  if (bytes.length < 10) throw new Error('密钥至少需要 80 位（16 个 Base32 字符）')

  let bits = 0, buffer = 0, index = 0
  for (const char of raw) {
    buffer = (buffer << 5) | alphabet.indexOf(char)
    bits += 5
    if (bits >= 8) {
      bits -= 8
      bytes[index++] = buffer >>> bits
    }
  }
  // Match Python's decode/re-encode: unused bits in the final symbol are zero.
  const secret = bits ? raw.slice(0, -1) + alphabet[buffer & (31 << bits) & 31] : raw
  return { bytes, secret }
}

function otpParams(input) {
  const { otp_type = 'totp', algorithm = 'SHA1', digits = 6, period = 30, counter = 0 } = input
  if (otp_type !== 'totp' && otp_type !== 'hotp') throw new Error('仅支持 TOTP 和 HOTP')
  if (typeof algorithm !== 'string' || !Object.hasOwn(hashes, algorithm)) {
    throw new Error('仅支持 SHA1、SHA256 和 SHA512')
  }
  if (![6, 7, 8].includes(digits)) throw new Error('验证码只能是 6、7 或 8 位')
  if (!Number.isSafeInteger(period) || period < 1) throw new Error('周期必须是有效的正整数')
  if (!Number.isSafeInteger(counter) || counter < 0) throw new Error('计数器必须是有效的非负整数')
  return { otp_type, algorithm, digits, period, counter }
}

export function normalizeAccount(input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw new Error('账户格式有误')
  const { id, issuer = '', name = '', group = 'Default', icon = null, notes = null, is_github = false } = input
  if ((id !== undefined && typeof id !== 'string') ||
      [issuer, name, group].some(value => typeof value !== 'string') ||
      [notes, icon].some(value => value !== null && typeof value !== 'string') ||
      typeof is_github !== 'boolean') throw new Error('账户字段格式有误')
  const { secret } = decodeSecret(input.secret)
  return { id: id || crypto.randomUUID(), issuer, name, secret, ...otpParams(input), icon, group, is_github, notes }
}

function parseLabel(raw, issuer) {
  if (!raw && issuer === null) throw new Error('缺少账户标签')
  const label = decodeURIComponent(raw)
  if (issuer && label.startsWith(issuer + ':')) return [issuer, label.slice(issuer.length + 1)]
  // Native exports encode each half separately. Other apps encode the colon too.
  const colon = raw.indexOf(':')
  if (colon >= 0) return [issuer ?? decodeURIComponent(raw.slice(0, colon)), decodeURIComponent(raw.slice(colon + 1))]
  const encodedColon = label.indexOf(':')
  if (issuer === null && encodedColon >= 0) return [label.slice(0, encodedColon), label.slice(encodedColon + 1)]
  return [issuer ?? '', label]
}

export function parseURI(text) {
  // Avoid URL path normalization, which changes account names like "." and "..".
  const match = typeof text === 'string' && /^otpauth:\/\/([^/?#]+)\/([^?#]*)(?:\?([^#]*))?(?:#.*)?$/.exec(text.trim())
  if (!match) throw new Error('请输入有效的 otpauth:// 链接')
  const params = new URLSearchParams(match[3])
  let issuer, name
  try {
    ;[issuer, name] = parseLabel(match[2], params.get('issuer'))
  } catch (error) {
    if (error instanceof URIError) throw new Error('账户标签编码有误')
    throw error
  }
  const integer = key => {
    if (!params.has(key)) return undefined
    const value = params.get(key).trim()
    if (!/^[+-]?\d+$/.test(value)) throw new Error('位数、周期和计数器必须是整数')
    return Number(value)
  }
  return normalizeAccount({
    issuer, name, secret: params.get('secret'), otp_type: match[1].toLowerCase(),
    algorithm: (params.get('algorithm') ?? 'SHA1').toUpperCase(),
    digits: integer('digits'), period: integer('period'), counter: integer('counter'),
    is_github: /^(github|github\.com)$/i.test(issuer) || /github/i.test(name),
  })
}

// Fold each character separately to normalize ß/SS and both Greek sigma forms.
function fold(value) {
  return Array.from(value.trim(), c => c === 'ı' ? c : c.toLowerCase().toUpperCase().toLowerCase()).join('')
}

// The vault compares normalized secrets separately inside each metadata group.
export function accountKey({ issuer, name, otp_type, algorithm, digits, period }) {
  return JSON.stringify([fold(issuer), fold(name), otp_type, algorithm, digits, otp_type === 'totp' ? period : null])
}

export async function generateCode(account, timeMs = Date.now()) {
  const { otp_type, algorithm, digits, period, counter } = otpParams(account)
  if (otp_type === 'totp' && (!Number.isSafeInteger(timeMs) || timeMs < 0)) throw new Error('时间戳无效')
  if (!globalThis.crypto?.subtle) throw new Error('请使用 HTTPS 或本机地址打开验证器')
  const movingFactor = otp_type === 'hotp' ? BigInt(counter) : BigInt(timeMs) / 1000n / BigInt(period)
  const message = new DataView(new ArrayBuffer(8))
  message.setBigUint64(0, movingFactor)
  const { bytes } = decodeSecret(account.secret)
  const key = await crypto.subtle.importKey('raw', bytes, { name: 'HMAC', hash: hashes[algorithm] }, false, ['sign'])
  const mac = new DataView(await crypto.subtle.sign('HMAC', key, message))
  const offset = mac.getUint8(mac.byteLength - 1) & 15
  const binary = mac.getUint32(offset) & 0x7fffffff
  return String(binary % (10 ** digits)).padStart(digits, '0')
}
