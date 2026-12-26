// @vitest-environment node
import { mkdtempSync, readdirSync, readFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { DesktopStore, loadWindowBounds, saveWindowBounds, type Cipher } from '../store'

/** Stands in for safeStorage: reversible, and visibly not clear text. */
const fakeCipher = (available = true): Cipher => ({
  isEncryptionAvailable: () => available,
  encryptString: (s) => Buffer.from(`enc:${Buffer.from(s).toString('hex')}`),
  decryptString: (b) => Buffer.from(b.toString().slice(4), 'hex').toString(),
})

const tmp = () => mkdtempSync(path.join(os.tmpdir(), 'stedra-store-'))
const tokens = { idToken: 'id.token.x', refreshToken: 'r', expiresAt: 123 }

describe('DesktopStore', () => {
  it('round-trips the server list', async () => {
    const store = new DesktopStore(tmp(), fakeCipher())
    expect(await store.getServers()).toEqual([])
    const list = [
      { id: 'a', url: 'http://x', name: 'X', version: '1', auth: { enabled: false, issuer: null, client_id: null } },
    ]
    await store.setServers(list)
    expect(await store.getServers()).toEqual(list)
  })

  it('serialises concurrent server list writes: the last call wins, no temp file left', async () => {
    const dir = tmp()
    const store = new DesktopStore(dir, fakeCipher())
    const list = (n: number) =>
      Array.from({ length: n }, (_, i) => ({
        id: `s${i}`,
        url: `http://x${i}`,
        name: `X${i}`,
        version: '1',
        auth: { enabled: false, issuer: null, client_id: null },
      }))
    await Promise.all([1, 2, 3, 4, 5, 6, 7, 8].map((n) => store.setServers(list(n))))
    expect(await store.getServers()).toEqual(list(8))
    expect(readdirSync(dir).filter((f) => f.endsWith('.tmp'))).toEqual([])
  })

  it('keeps tokens encrypted on disk, per server', async () => {
    const dir = tmp()
    const store = new DesktopStore(dir, fakeCipher())
    await Promise.all([store.setTokens('a', tokens), store.setTokens('b', { ...tokens, idToken: 'other' })])
    const raw = readFileSync(path.join(dir, 'tokens.json'), 'utf8')
    expect(raw).not.toContain('id.token.x')
    expect(Object.keys(JSON.parse(raw))).toEqual(['a', 'b'])
    expect(await new DesktopStore(dir, fakeCipher()).getTokens('a')).toEqual(tokens)
    await store.clearTokens('a')
    expect(await store.getTokens('a')).toBeNull()
    expect((await store.getTokens('b'))?.idToken).toBe('other')
  })

  it('keeps tokens in memory only when encryption is unavailable', async () => {
    const dir = tmp()
    const warn = vi.fn()
    const store = new DesktopStore(dir, fakeCipher(false), warn)
    await store.setTokens('a', tokens)
    expect(await store.getTokens('a')).toEqual(tokens)
    expect(warn).toHaveBeenCalledTimes(1)
    expect(() => readFileSync(path.join(dir, 'tokens.json'))).toThrow()
    expect(await new DesktopStore(dir, fakeCipher(false), warn).getTokens('a')).toBeNull()
  })
})

describe('a Linux desktop without a keyring', () => {
  const basicText = (): Cipher => ({ ...fakeCipher(), getSelectedStorageBackend: () => 'basic_text' })

  it('keeps tokens in memory only and removes those saved with the fixed password', async () => {
    const dir = tmp()
    const file = path.join(dir, 'tokens.json')
    await new DesktopStore(dir, fakeCipher()).setTokens('a', tokens)
    const store = new DesktopStore(dir, basicText(), vi.fn())
    await store.setTokens('b', tokens)
    expect(await store.getTokens('b')).toEqual(tokens)
    await vi.waitFor(() => expect(() => readFileSync(file)).toThrow())
  })
})

describe('window bounds', () => {
  it('round-trips and ignores junk', async () => {
    const dir = tmp()
    expect(await loadWindowBounds(dir)).toBeNull()
    await saveWindowBounds(dir, { x: 10, y: 20, width: 1200, height: 800, maximized: false })
    expect(await loadWindowBounds(dir)).toEqual({ x: 10, y: 20, width: 1200, height: 800, maximized: false })
  })
})
