/**
 * At-rest protection for a browser-held session (delegate) private key.
 *
 * Copy this into an app-owned `web3/sessions` module. It uses only WebCrypto
 * and IndexedDB; it does not import Viem, Wagmi, or React. It needs
 * TypeScript 5.7+ (`Uint8Array<ArrayBuffer>`) and the DOM lib.
 *
 * Layers, outermost first:
 *   1. AES-256-GCM under a NON-EXTRACTABLE device key kept in IndexedDB. The
 *      sealed record is useless when copied off the device or out of a backup.
 *   2. Optional AES-256-GCM under a key derived from a user passphrase/PIN
 *      (PBKDF2-SHA-256). The key is unusable at rest without the user present.
 * Both layers authenticate a binding (app, chain, verifying contract, owner,
 * delegate), so a record cannot be replayed under another account or session.
 *
 * What this does NOT do: stop script running in your origin. XSS, a
 * compromised dependency, or a malicious extension can call `use()` exactly
 * as your code does, and can unwrap layer 1 and brute-force a short PIN
 * offline. The onchain session scope (expiry, per-token limits, fee cap,
 * allowed actions, no arbitrary recipients) is the security boundary; this
 * file only raises the cost of theft from storage.
 *
 * The sealed record is safe to keep in localStorage. The plaintext secret must
 * never be logged, persisted, sent to a server, or held in React state.
 */

export type SessionKeyBinding = {
  /** Stable app/product namespace, e.g. 'acme-sessions'. */
  app: string
  chainId: number
  /** The contract that verifies session signatures. */
  verifyingContract: string
  owner: string
  delegate: string
}

/** JSON-safe ciphertext record. Contains no plaintext key material. */
export type SealedSecret = {
  v: 1
  binding: SessionKeyBinding
  /** Outer (device-key) layer. */
  iv: string
  ciphertext: string
  /** Present when a passphrase layer was applied. */
  passphrase?: { salt: string; iv: string; iterations: number }
}

export type VaultErrorCode =
  /** No SubtleCrypto / IndexedDB. Do not fall back to plaintext storage. */
  | 'unsupported'
  /** The sealed record belongs to another app, chain, contract, owner, or delegate. */
  | 'binding-mismatch'
  /** Site data was cleared or this is another device: the session cannot be used here. */
  | 'device-key-missing'
  | 'passphrase-required'
  | 'wrong-passphrase'
  /** Tampered or corrupted record. */
  | 'unreadable'

export class VaultError extends Error {
  readonly code: VaultErrorCode

  constructor(code: VaultErrorCode) {
    super(`Session vault error: ${code}`)
    this.name = 'VaultError'
    this.code = code
  }
}

/** Where the non-extractable device key lives. IndexedDB can store a CryptoKey; localStorage cannot. */
export interface DeviceKeyStore {
  get(id: string): Promise<CryptoKey | undefined>
  put(id: string, key: CryptoKey): Promise<void>
  delete(id: string): Promise<void>
}

/** OWASP's PBKDF2-HMAC-SHA256 floor at the time of writing. Raise it over time; it is stored per record. */
const DEFAULT_PBKDF2_ITERATIONS = 600_000

function subtle(): SubtleCrypto {
  const api = globalThis.crypto?.subtle
  if (!api) {
    throw new VaultError('unsupported')
  }
  return api
}

function randomBytes(length: number): Uint8Array<ArrayBuffer> {
  return globalThis.crypto.getRandomValues(new Uint8Array(length))
}

function toBase64(bytes: Uint8Array): string {
  let binary = ''
  for (const byte of bytes) {
    binary += String.fromCharCode(byte)
  }
  return btoa(binary)
}

function fromBase64(value: string): Uint8Array<ArrayBuffer> {
  const binary = atob(value)
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index)
  }
  return bytes
}

function normalize(binding: SessionKeyBinding): SessionKeyBinding {
  return {
    app: binding.app,
    chainId: binding.chainId,
    verifyingContract: binding.verifyingContract.toLowerCase(),
    owner: binding.owner.toLowerCase(),
    delegate: binding.delegate.toLowerCase(),
  }
}

function additionalData(binding: SessionKeyBinding): Uint8Array<ArrayBuffer> {
  const b = normalize(binding)
  return new TextEncoder().encode(
    `session-delegate-key/v1|${b.app}|${b.chainId}|${b.verifyingContract}|${b.owner}|${b.delegate}`,
  )
}

function sameBinding(a: SessionKeyBinding, b: SessionKeyBinding): boolean {
  const x = normalize(a)
  const y = normalize(b)
  return (
    x.app === y.app &&
    x.chainId === y.chainId &&
    x.verifyingContract === y.verifyingContract &&
    x.owner === y.owner &&
    x.delegate === y.delegate
  )
}

function deviceKeyId(binding: SessionKeyBinding): string {
  return `${binding.app}|${binding.owner.toLowerCase()}`
}

async function derivePassphraseKey(passphrase: string, salt: Uint8Array<ArrayBuffer>, iterations: number): Promise<CryptoKey> {
  const material = await subtle().importKey('raw', new TextEncoder().encode(passphrase), 'PBKDF2', false, ['deriveKey'])
  return subtle().deriveKey(
    { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
    material,
    { name: 'AES-GCM', length: 256 },
    false,
    ['encrypt', 'decrypt'],
  )
}

export type SessionVault = {
  /**
   * Encrypts `secret` for storage. Seal BEFORE asking the owner to grant the
   * session, so a granted session can never exist without a usable key.
   * The caller still owns `secret` and must zero it.
   */
  seal(input: { binding: SessionKeyBinding; secret: Uint8Array<ArrayBuffer>; passphrase?: string }): Promise<SealedSecret>
  /**
   * Decrypts for the duration of `fn` only, then zeroes the plaintext. Do the
   * signing inside `fn`; never return or store the bytes it receives.
   */
  use<T>(
    sealed: SealedSecret,
    input: { binding: SessionKeyBinding; passphrase?: string },
    fn: (secret: Uint8Array<ArrayBuffer>) => Promise<T>,
  ): Promise<T>
  /** Deletes the device key for an owner, making every sealed record for that owner undecryptable. */
  destroyDeviceKey(binding: Pick<SessionKeyBinding, 'app' | 'owner'>): Promise<void>
}

export function createSessionVault(options: { deviceKeys: DeviceKeyStore; pbkdf2Iterations?: number }): SessionVault {
  const iterations = options.pbkdf2Iterations ?? DEFAULT_PBKDF2_ITERATIONS

  async function getOrCreateDeviceKey(id: string): Promise<CryptoKey> {
    const existing = await options.deviceKeys.get(id)
    if (existing) {
      return existing
    }
    // extractable: false — script can use this key but can never read or export it.
    const created = await subtle().generateKey({ name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt'])
    await options.deviceKeys.put(id, created)
    return created
  }

  return {
    async seal({ binding, secret, passphrase }) {
      const aad = additionalData(binding)
      let inner: Uint8Array<ArrayBuffer> = secret
      let passphraseLayer: SealedSecret['passphrase']

      if (passphrase !== undefined) {
        const salt = randomBytes(16)
        const iv = randomBytes(12)
        const key = await derivePassphraseKey(passphrase, salt, iterations)
        inner = new Uint8Array(await subtle().encrypt({ name: 'AES-GCM', iv, additionalData: aad }, key, secret))
        passphraseLayer = { salt: toBase64(salt), iv: toBase64(iv), iterations }
      }

      const deviceKey = await getOrCreateDeviceKey(deviceKeyId(binding))
      const iv = randomBytes(12)
      const ciphertext = new Uint8Array(await subtle().encrypt({ name: 'AES-GCM', iv, additionalData: aad }, deviceKey, inner))

      return {
        v: 1,
        binding: normalize(binding),
        iv: toBase64(iv),
        ciphertext: toBase64(ciphertext),
        ...(passphraseLayer ? { passphrase: passphraseLayer } : {}),
      }
    },

    async use(sealed, { binding, passphrase }, fn) {
      if (sealed.v !== 1 || !sameBinding(sealed.binding, binding)) {
        throw new VaultError('binding-mismatch')
      }
      if (sealed.passphrase && passphrase === undefined) {
        throw new VaultError('passphrase-required')
      }

      const deviceKey = await options.deviceKeys.get(deviceKeyId(binding))
      if (!deviceKey) {
        throw new VaultError('device-key-missing')
      }

      const aad = additionalData(binding)
      let inner: Uint8Array<ArrayBuffer>
      try {
        inner = new Uint8Array(
          await subtle().decrypt({ name: 'AES-GCM', iv: fromBase64(sealed.iv), additionalData: aad }, deviceKey, fromBase64(sealed.ciphertext)),
        )
      } catch {
        throw new VaultError('unreadable')
      }

      let secret = inner
      if (sealed.passphrase && passphrase !== undefined) {
        const key = await derivePassphraseKey(passphrase, fromBase64(sealed.passphrase.salt), sealed.passphrase.iterations)
        try {
          secret = new Uint8Array(
            await subtle().decrypt({ name: 'AES-GCM', iv: fromBase64(sealed.passphrase.iv), additionalData: aad }, key, inner),
          )
        } catch {
          // GCM authentication failed: the passphrase is wrong (or the inner record is corrupt).
          throw new VaultError('wrong-passphrase')
        }
      }

      try {
        return await fn(secret)
      } finally {
        secret.fill(0)
        inner.fill(0)
      }
    },

    async destroyDeviceKey(binding) {
      await options.deviceKeys.delete(`${binding.app}|${binding.owner.toLowerCase()}`)
    },
  }
}

/** Production device-key store. One database per app origin; records are keyed by app + owner. */
export function indexedDbDeviceKeyStore(databaseName = 'session-vault', storeName = 'device-keys'): DeviceKeyStore {
  function open(): Promise<IDBDatabase> {
    return new Promise((resolve, reject) => {
      if (typeof indexedDB === 'undefined') {
        reject(new VaultError('unsupported'))
        return
      }
      const request = indexedDB.open(databaseName, 1)
      request.onupgradeneeded = () => {
        if (!request.result.objectStoreNames.contains(storeName)) {
          request.result.createObjectStore(storeName)
        }
      }
      request.onsuccess = () => resolve(request.result)
      request.onerror = () => reject(new VaultError('unsupported'))
    })
  }

  async function run<T>(mode: IDBTransactionMode, operation: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
    const database = await open()
    try {
      return await new Promise<T>((resolve, reject) => {
        const request = operation(database.transaction(storeName, mode).objectStore(storeName))
        request.onsuccess = () => resolve(request.result)
        request.onerror = () => reject(new VaultError('unsupported'))
      })
    } finally {
      database.close()
    }
  }

  return {
    async get(id) {
      const value = await run<unknown>('readonly', (store) => store.get(id))
      return value instanceof CryptoKey ? value : undefined
    },
    async put(id, key) {
      await run('readwrite', (store) => store.put(key, id))
    },
    async delete(id) {
      await run('readwrite', (store) => store.delete(id))
    },
  }
}

/** In-memory device-key store for unit tests and for "this tab only" sessions. */
export function memoryDeviceKeyStore(): DeviceKeyStore {
  const keys = new Map<string, CryptoKey>()
  return {
    async get(id) {
      return keys.get(id)
    },
    async put(id, key) {
      keys.set(id, key)
    },
    async delete(id) {
      keys.delete(id)
    },
  }
}
