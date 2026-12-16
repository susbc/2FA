// Only the encrypted local vault is persisted. Native .bin files use a separate
// random salt, password and format shared with src/core/vault.py.
import { argon2id } from 'hash-wasm';
import { normalizeAccount } from './otp.js';

const encode = new TextEncoder();
const decode = new TextDecoder('utf-8', { fatal: true });
const DEFAULTS = Object.freeze({ time_cost: 3, memory_cost: 65536, parallelism: 4, hash_len: 32 });
export const MAX_BACKUP_BYTES = 16 * 1024 * 1024;

const messages = {
  PASSWORD: '主密码至少需要 8 个字符，不能全为空白。',
  BACKUP_PASSWORD: '请输入备份密码。',
  INVALID_BACKUP: '备份密码错误或文件损坏，请检查后重试。',
  BACKUP_SIZE: '备份文件不能超过 16 MiB。',
  INVALID_VAULT: '主密码错误或本地保险库损坏。',
  INVALID_ACCOUNT: '账户数据无效，未保存任何更改。',
  CONFLICT: '保险库已在其他页面更新，请重新解锁后再试。',
  LOCKED: '保险库已锁定，请重新解锁。',
  STORAGE: '无法读写本地保险库，请检查浏览器的存储权限和可用空间。',
  CRYPTO: '此浏览器无法执行加密，请使用支持 Web Crypto 的浏览器和 HTTPS。',
};

function failure(code) {
  return Object.assign(new Error(messages[code]), { code });
}

function random(length) {
  return crypto.getRandomValues(new Uint8Array(length));
}

function concat(...parts) {
  const bytes = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
  let offset = 0;
  for (const part of parts) {
    bytes.set(part, offset);
    offset += part.length;
  }
  return bytes;
}

async function derive(password, salt, params = DEFAULTS) {
  const input = encode.encode(password);
  try {
    return await argon2id({
      password: input, salt, iterations: params.time_cost, memorySize: params.memory_cost,
      parallelism: params.parallelism, hashLength: params.hash_len, outputType: 'binary',
    });
  } catch {
    throw failure('CRYPTO');
  } finally {
    input.fill(0);
  }
}

function snapshot(items, fromBackup = false) {
  if (!Array.isArray(items)) throw failure('INVALID_ACCOUNT');
  const ids = new Set();
  return Object.freeze(Array.from(items, item => {
    const copy = { ...item };
    delete copy.github_token;
    if (fromBackup) delete copy.id;
    const account = normalizeAccount(copy);
    if (ids.has(account.id)) throw failure('INVALID_ACCOUNT');
    ids.add(account.id);
    return Object.freeze(account);
  }));
}

// A read/write transaction only starts after asynchronous encryption finishes.
// Compare the previous encrypted bytes (including the random IV) and write in
// one IndexedDB transaction. A successful put alone does not imply a commit.
function accessVault(expected, next, signal) {
  return new Promise((resolve, reject) => {
    let failed = false;
    function fail(code) {
      failed = true;
      reject(failure(code));
    }
    let request;
    try {
      request = indexedDB.open('two-fa-vault', 1);
    } catch {
      return fail('STORAGE');
    }
    request.onupgradeneeded = () => request.result.createObjectStore('vault');
    request.onerror = request.onblocked = () => fail('STORAGE');
    request.onsuccess = () => {
      const db = request.result;
      try {
        if (failed) return;
        if (signal?.aborted) return fail('LOCKED');
        const tx = db.transaction('vault', next ? 'readwrite' : 'readonly');
        const store = tx.objectStore('vault');
        const read = store.get('current');
        let reason = 'STORAGE';
        const cancel = () => {
          reason = 'LOCKED';
          try { tx.abort(); } catch { /* A completed transaction cannot be aborted. */ }
        };
        signal?.addEventListener('abort', cancel);
        tx.onabort = () => {
          signal?.removeEventListener('abort', cancel);
          fail(reason);
        };
        tx.oncomplete = () => {
          signal?.removeEventListener('abort', cancel);
          resolve(read.result);
        };
        if (next) read.onsuccess = () => {
          const old = read.result;
          const matches = expected === undefined
            ? old === undefined
            : old instanceof Uint8Array && old.length === expected.length &&
              old.every((byte, index) => byte === expected[index]);
          if (!matches) {
            reason = 'CONFLICT';
            tx.abort();
            return;
          }
          try { store.put(next, 'current'); } catch { tx.abort(); }
        };
      } catch {
        fail('STORAGE');
      } finally {
        db.close();
      }
    };
  });
}

export async function hasVault() {
  return (await accessVault()) !== undefined;
}

// Local record v1: version byte | 16-byte salt | 12-byte IV | ciphertext + GCM tag.
// Version 1 fixes the Argon2 parameters above. Never trust costs from local storage.
async function localKey(password, salt) {
  const raw = await derive(password, salt);
  try {
    return await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt']);
  } finally {
    raw.fill(0);
  }
}

async function seal(key, header, accounts) {
  const iv = random(12);
  const plain = encode.encode(JSON.stringify(accounts));
  try {
    const data = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: header }, key, plain);
    return concat(header, iv, new Uint8Array(data));
  } finally {
    plain.fill(0);
  }
}

function unlocked(key, record, accounts) {
  const lifetime = new AbortController();
  let saving = false;
  return {
    get accounts() { return accounts; },
    async save(items) {
      if (!key) throw failure('LOCKED');
      if (saving) throw failure('CONFLICT');
      saving = true;
      try {
        const updated = snapshot(items);
        const next = await seal(key, record.subarray(0, 17), updated);
        if (!key) throw failure('LOCKED');
        await accessVault(record, next, lifetime.signal);
        if (!key) throw failure('LOCKED');
        record = next;
        accounts = updated;
      } finally {
        saving = false;
      }
    },
    lock() {
      key = null;
      record = null;
      accounts = Object.freeze([]);
      lifetime.abort();
    },
  };
}

export async function createVault(password, initialAccounts = []) {
  if (typeof password !== 'string' || !password.trim() || [...password].length < 8) {
    throw failure('PASSWORD');
  }
  if (!globalThis.crypto?.subtle) throw failure('CRYPTO');
  const accounts = snapshot(initialAccounts);
  const salt = random(16);
  const key = await localKey(password, salt);
  const record = await seal(key, concat(Uint8Array.of(1), salt), accounts);
  await accessVault(undefined, record);
  return unlocked(key, record, accounts);
}

export async function unlockVault(password) {
  if (!globalThis.crypto?.subtle) throw failure('CRYPTO');
  const record = await accessVault();
  if (typeof password !== 'string' || !password || !(record instanceof Uint8Array) ||
      record.length < 45 || record[0] !== 1) throw failure('INVALID_VAULT');
  const key = await localKey(password, record.subarray(1, 17));
  let plain;
  try {
    plain = new Uint8Array(await crypto.subtle.decrypt({
      name: 'AES-GCM', iv: record.subarray(17, 29), additionalData: record.subarray(0, 17),
    }, key, record.subarray(29)));
    return unlocked(key, record, snapshot(JSON.parse(decode.decode(plain))));
  } catch {
    throw failure('INVALID_VAULT');
  } finally {
    plain?.fill(0);
  }
}

function base64(bytes) {
  let text = '';
  for (let i = 0; i < bytes.length; i += 8192) {
    text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  }
  return btoa(text);
}

function unbase64(text) {
  const binary = atob(text);
  if (btoa(binary) !== text) throw failure('INVALID_BACKUP');
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

// Same cost limits as KeyDerivationParams.from_dict. The header is outside
// the authenticated Fernet token, so validate it before allocating KDF memory.
function backupSalt(params) {
  const { salt, time_cost: t, memory_cost: m, parallelism: p, hash_len: length } = params;
  if (typeof salt !== 'string' || salt.length > 88 || length !== 32 ||
      ![t, m, p].every(Number.isInteger) || p < 1 || p > 8 ||
      t < 1 || t > 6 || m < 8 * p || m > 65536) throw failure('INVALID_BACKUP');
  const bytes = unbase64(salt);
  if (bytes.length < 8 || bytes.length > 64) throw failure('INVALID_BACKUP');
  return bytes;
}

async function fernetKeys(password, salt, params, writing) {
  const raw = await derive(password, salt, params);
  try {
    const signing = await crypto.subtle.importKey(
      'raw', raw.subarray(0, 16), { name: 'HMAC', hash: 'SHA-256' }, false, [writing ? 'sign' : 'verify'],
    );
    const cipher = await crypto.subtle.importKey(
      'raw', raw.subarray(16), 'AES-CBC', false, [writing ? 'encrypt' : 'decrypt'],
    );
    return { signing, cipher };
  } finally {
    raw.fill(0);
  }
}

export async function exportBackup(accounts, password) {
  if (typeof password !== 'string' || !password) throw failure('BACKUP_PASSWORD');
  if (!globalThis.crypto?.subtle) throw failure('CRYPTO');
  const data = snapshot(accounts).map(({ id, github_token, ...account }) => account);
  const salt = random(16);
  const params = { salt: base64(salt), ...DEFAULTS };
  const header = encode.encode(JSON.stringify(params));
  const prefix = new Uint8Array(4);
  new DataView(prefix.buffer).setUint32(0, header.length);
  const { signing, cipher } = await fernetKeys(password, salt, params, true);
  const iv = random(16);
  const timestamp = new Uint8Array(8);
  new DataView(timestamp.buffer).setBigUint64(0, BigInt(Math.floor(Date.now() / 1000)));
  const plain = encode.encode(JSON.stringify(data));
  try {
    const encrypted = await crypto.subtle.encrypt({ name: 'AES-CBC', iv }, cipher, plain);
    const message = concat(Uint8Array.of(0x80), timestamp, iv, new Uint8Array(encrypted));
    const mac = new Uint8Array(await crypto.subtle.sign('HMAC', signing, message));
    const token = base64(concat(message, mac)).replaceAll('+', '-').replaceAll('/', '_');
    if (4 + header.length + token.length > MAX_BACKUP_BYTES) throw failure('BACKUP_SIZE');
    return concat(prefix, header, encode.encode(token));
  } finally {
    plain.fill(0);
  }
}

export async function importBackup(bytes, password) {
  if (typeof password !== 'string' || !password) throw failure('BACKUP_PASSWORD');
  if (!globalThis.crypto?.subtle) throw failure('CRYPTO');
  if (!(bytes instanceof Uint8Array || bytes instanceof ArrayBuffer)) throw failure('INVALID_BACKUP');
  if (bytes.byteLength > MAX_BACKUP_BYTES) throw failure('BACKUP_SIZE');
  let plain;
  try {
    const file = new Uint8Array(bytes);
    const size = new DataView(file.buffer).getUint32(0);
    if (!size || size > 4096 || file.length < 4 + size + 100) throw failure('INVALID_BACKUP');
    const params = JSON.parse(decode.decode(file.subarray(4, 4 + size)));
    const salt = backupSalt(params);
    const text = decode.decode(file.subarray(4 + size));
    if (text.includes('+') || text.includes('/')) throw failure('INVALID_BACKUP');
    const token = unbase64(text.replaceAll('-', '+').replaceAll('_', '/'));
    if (token[0] !== 0x80 || token.length < 73 || (token.length - 57) % 16) {
      throw failure('INVALID_BACKUP');
    }
    const { signing, cipher } = await fernetKeys(password, salt, params, false);
    const message = token.subarray(0, -32);
    const valid = await crypto.subtle.verify('HMAC', signing, token.subarray(-32), message);
    if (!valid) throw failure('INVALID_BACKUP');
    plain = new Uint8Array(await crypto.subtle.decrypt(
      { name: 'AES-CBC', iv: message.subarray(9, 25) }, cipher, message.subarray(25),
    ));
    return snapshot(JSON.parse(decode.decode(plain)), true);
  } catch (error) {
    if (error?.code === 'CRYPTO') throw error;
    throw failure('INVALID_BACKUP');
  } finally {
    plain?.fill(0);
  }
}
