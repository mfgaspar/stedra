/*
 * What the desktop app keeps on disk, in Electron's userData folder:
 *   servers.json       the server list (no secrets)
 *   tokens.json        { [serverId]: base64(safeStorage ciphertext of the TokenSet JSON) }
 *   window-state.json  the window's last bounds
 * When the OS can't keep a secret (safeStorage unavailable, or Linux without a keyring, where
 * Electron falls back to a fixed password), sign-ins
 * stay in memory only: never written in clear text.
 *
 * Electron's safeStorage is passed in, so this module has no Electron imports.
 */
import { promises as fs } from 'node:fs'
import path from 'node:path'
import type { ServerConn, TokenSet } from '../src/platform/bridge'

export interface Cipher {
  isEncryptionAvailable(): boolean
  /** Linux only: where the key is kept. `basic_text` is a fixed password, not a secret store. */
  getSelectedStorageBackend?(): string
  encryptString(plain: string): Buffer
  decryptString(encrypted: Buffer): string
}

async function readJson<T>(file: string): Promise<T | null> {
  try {
    return JSON.parse(await fs.readFile(file, 'utf8')) as T
  } catch {
    return null
  }
}

let tmpCounter = 0

/**
 * Write via a temp file + rename so a crash never leaves half a file. Each write has its own
 * temp name (pid + counter + random), so two writes never share one.
 */
async function writeJson(file: string, value: unknown): Promise<void> {
  await fs.mkdir(path.dirname(file), { recursive: true })
  const tmp = `${file}.${process.pid}.${++tmpCounter}.${Math.random().toString(36).slice(2, 8)}.tmp`
  await fs.writeFile(tmp, JSON.stringify(value, null, 2), { encoding: 'utf8', mode: 0o600 })
  await fs.rename(tmp, file)
}

export class DesktopStore {
  private readonly serversFile: string
  private readonly tokensFile: string
  private readonly memoryTokens = new Map<string, TokenSet>()
  private warned = false
  /** Serialise every write (servers.json, and tokens.json's read-modify-write): last call wins. */
  private queue: Promise<unknown> = Promise.resolve()

  constructor(
    dir: string,
    private readonly cipher: Cipher,
    private readonly warn: (msg: string) => void = console.warn,
  ) {
    this.serversFile = path.join(dir, 'servers.json')
    this.tokensFile = path.join(dir, 'tokens.json')
  }

  async getServers(): Promise<ServerConn[]> {
    const list = await readJson<ServerConn[]>(this.serversFile)
    return Array.isArray(list) ? list : []
  }

  setServers(list: ServerConn[]): Promise<void> {
    return this.enqueue(() => writeJson(this.serversFile, list))
  }

  private enqueue(job: () => Promise<void>): Promise<void> {
    const next = this.queue.then(job)
    this.queue = next.catch(() => {})
    return next
  }

  private encrypted(): boolean {
    const basicText = this.cipher.getSelectedStorageBackend?.() === 'basic_text'
    const ok = this.cipher.isEncryptionAvailable() && !basicText
    if (!ok && !this.warned) {
      this.warned = true
      // what an earlier version saved this way is readable by anyone with the file
      if (basicText) void this.enqueue(() => fs.rm(this.tokensFile, { force: true })).catch(() => {})
      this.warn('safeStorage encryption is unavailable: sign-ins are kept in memory only and end when the app quits.')
    }
    return ok
  }

  async getTokens(serverId: string): Promise<TokenSet | null> {
    if (!this.encrypted()) return this.memoryTokens.get(serverId) ?? null
    const all = (await readJson<Record<string, string>>(this.tokensFile)) ?? {}
    const blob = all[serverId]
    if (typeof blob !== 'string') return null
    try {
      return JSON.parse(this.cipher.decryptString(Buffer.from(blob, 'base64'))) as TokenSet
    } catch {
      return null
    }
  }

  setTokens(serverId: string, tokens: TokenSet): Promise<void> {
    if (!this.encrypted()) {
      this.memoryTokens.set(serverId, tokens)
      return Promise.resolve()
    }
    return this.updateTokens((all) => {
      all[serverId] = this.cipher.encryptString(JSON.stringify(tokens)).toString('base64')
    })
  }

  clearTokens(serverId: string): Promise<void> {
    this.memoryTokens.delete(serverId)
    if (!this.encrypted()) return Promise.resolve()
    return this.updateTokens((all) => {
      delete all[serverId]
    })
  }

  private updateTokens(change: (all: Record<string, string>) => void): Promise<void> {
    return this.enqueue(async () => {
      const all = (await readJson<Record<string, string>>(this.tokensFile)) ?? {}
      change(all)
      await writeJson(this.tokensFile, all)
    })
  }
}

export interface WindowBounds {
  x?: number
  y?: number
  width: number
  height: number
  maximized?: boolean
}

export async function loadWindowBounds(dir: string): Promise<WindowBounds | null> {
  const b = await readJson<WindowBounds>(path.join(dir, 'window-state.json'))
  if (!b || typeof b.width !== 'number' || typeof b.height !== 'number') return null
  return b
}

export function saveWindowBounds(dir: string, bounds: WindowBounds): Promise<void> {
  return writeJson(path.join(dir, 'window-state.json'), bounds)
}
