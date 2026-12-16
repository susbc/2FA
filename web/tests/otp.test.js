import assert from 'node:assert/strict'
import test from 'node:test'
import { accountKey, generateCode, normalizeAccount, parseURI } from '../src/otp.js'

const secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'

test('RFC 4226 HOTP counters 0–9 and full-width counters', async () => {
  const codes = ['755224', '287082', '359152', '969429', '338314', '254676', '287922', '162583', '399871', '520489']
  const hotp = { secret, otp_type: 'hotp' }
  for (const [counter, expected] of codes.entries()) {
    assert.equal(await generateCode({ ...hotp, counter }, 999), expected)
  }
  assert.equal(await generateCode({ ...hotp, counter: (2 ** 32) + 3 }), '523864')
  assert.equal(await generateCode({ ...hotp, counter: Number.MAX_SAFE_INTEGER }), '891307')
})

test('RFC 6238 TOTP examples for SHA-1, SHA-256 and SHA-512', async () => {
  const keys = { SHA1: secret, SHA256: secret + 'GEZDGNBVGY3TQOJQGEZA====', SHA512: secret.repeat(3) + 'GEZDGNA=' }
  for (const [seconds, ...expected] of [
    [59, '94287082', '46119246', '90693936'],
    [1111111109, '07081804', '68084774', '25091201'],
    [1111111111, '14050471', '67062674', '99943326'],
    [1234567890, '89005924', '91819424', '93441116'],
    [2000000000, '69279037', '90698825', '38618901'],
    [20000000000, '65353130', '77737706', '47863826'],
  ]) {
    const codes = await Promise.all(Object.entries(keys).map(([algorithm, key]) =>
      generateCode({ secret: key, digits: 8, algorithm }, seconds * 1000)))
    assert.deepEqual(codes, expected)
  }
})

test('TOTP uses the same Unix time step on both sides of a long period boundary', async () => {
  const account = { secret, period: 300, counter: 12, digits: 7 }
  assert.equal(await generateCode(account, 299999), '4755224')
  assert.equal(await generateCode(account, 300000), '4287082')
  await assert.rejects(generateCode(account, -1))
})

test('account normalization preserves metadata but strips credentials outside OTP', () => {
  const raw = { id: 'mine', name: 'Test', issuer: 'GitHub', notes: 'Note', icon: 'image', group: 'Work',
    is_github: true, secret: ' gE zdgnbvgy3tqojqgh======\n', github_token: 'discard' }
  const account = normalizeAccount(raw)
  assert.deepEqual(account, {
    id: 'mine', issuer: 'GitHub', name: 'Test', secret: 'GEZDGNBVGY3TQOJQGE', otp_type: 'totp',
    algorithm: 'SHA1', digits: 6, period: 30, counter: 0, group: 'Work', is_github: true,
    icon: 'image', notes: 'Note',
  })
  assert.notEqual(raw.secret, account.secret)
  const generated = normalizeAccount({ secret })
  assert.match(generated.id, /^[0-9a-f-]{36}$/)
  assert.equal(generated.group, 'Default')
  assert.equal(generated.notes, null)
  assert.equal(generated.is_github, false)
})

test('invalid secrets and non-integer or lossy JSON values fail without echoing inputs', () => {
  for (const patch of [
    { secret: '' }, { secret: true }, { secret: 'GEZDGNBVGY3TQOI=' }, { secret: secret + 'A' },
    { secret: secret + '=' }, { secret: secret + 'AA=' }, { secret: 'Ａ' + secret },
    { secret: secret + '!?' }, { digits: 5 }, { digits: '6' }, { period: 0 }, { period: 1.5 },
    { counter: -1 }, { counter: 2 ** 53 }, { counter: false }, { period: 2 ** 53 }, { id: 2 },
    { notes: {} }, { group: null }, { is_github: 1 }, { algorithm: 'toString' }, { otp_type: 'time' },
  ]) assert.throws(() => normalizeAccount({ secret, ...patch }), err => !err.message.includes(secret))
})

test('URI parser handles native, encoded and literal separators, and empty issuers', () => {
  for (const [label, query, issuer, name] of [
    ['Service:alice', '', 'Service', 'alice'],
    ['Service%3Aalice', '', 'Service', 'alice'],
    ['Service%3aalice', '&issuer=Service', 'Service', 'alice'],
    ['Example%3Aco:alice', '', 'Example:co', 'alice'],
    ['Example%3Aco%3Aalice', '&issuer=Example%3Aco', 'Example:co', 'alice'],
    ['test%3Auser', '&issuer=', '', 'test:user'],
    ['/old/path', '&issuer=', '', '/old/path'],
    ['tenant%253Auser', '&issuer=', '', 'tenant%3Auser'],
    ['%E7%94%B2%3A%2F%2B', '', '甲', '/+'],
    ['..', '', '', '..'], ['', '&issuer=Service', 'Service', ''],
  ]) {
    const item = parseURI('otpauth://totp/' + label + '?secret=' + secret + query)
    assert.deepEqual([item.issuer, item.name], [issuer, name])
  }
  const item = parseURI('otpauth://hotp/GitHub:user?secret=' + secret + '&algorithm=sha256&digits=7&counter=42')
  assert.deepEqual([item.is_github, item.otp_type, item.algorithm, item.digits, item.counter], [true, 'hotp', 'SHA256', 7, 42])
})

test('bad URIs do not silently change the OTP parameters', () => {
  for (const prefix of ['https://totp/u', 'otpauth://totp/', 'otpauth://x/u', 'otpauth://totp/abc%ZZ']) {
    assert.throws(() => parseURI(prefix + '?secret=' + secret))
  }
  for (const query of ['digits=', 'digits=6.0', 'period=1e3', 'counter=-1', 'counter=9007199254740993', 'algorithm=md5']) {
    assert.throws(() => parseURI('otpauth://totp/u?secret=' + secret + '&' + query))
  }
})

test('metadata grouping ignores HOTP position and keeps secrets out of the key', () => {
  const hotp = normalizeAccount({ issuer: 'Straße ', name: 'Σ', secret, otp_type: 'hotp' })
  const key = accountKey(hotp)
  assert.ok(!key.includes(secret))
  assert.equal(key, accountKey({ ...hotp, issuer: 'STRASSE', name: 'ς', group: 'X', period: 60, counter: 99 }))
  const totp = { ...hotp, otp_type: 'totp' }
  for (const patch of [{ period: 60 }, { digits: 8 }, { algorithm: 'SHA512' }, { otp_type: 'hotp' }]) {
    assert.notEqual(accountKey(totp), accountKey({ ...totp, ...patch }))
  }
})
