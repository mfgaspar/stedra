import type { Platform } from '@/platform'
import type { ServerConn, TokenSet } from '@/platform/bridge'
import { beginWebSignIn, desktopSignIn, refreshSignIn, REFRESH_LEEWAY_MS } from './auth'
import { ApiClient, ApiError, NETWORK_ERROR } from './client'
import { isRefusedGrant, parseJwt } from './oidc'
import { randomString } from './pkce'
import type { ServerInfo } from './types'

/**
 * Whether a server needs (and has) a sign-in. `reconnecting`: signed in, but the last renewal
 * couldn't reach the sign-in service (it is retried); queries keep running.
 */
export type SessionState = 'not_needed' | 'signed_in' | 'reconnecting' | 'signed_out'

/** Waits between renewal attempts while the sign-in service is unreachable or failing. */
export const REFRESH_RETRY_MS = [2_000, 5_000, 15_000, 30_000, 60_000]

/** Who a sign-in is (the id token's subject), to tell a new person from a renewal. */
function identity(t: TokenSet | null | undefined): string | null {
  if (!t) return null
  const claims = parseJwt(t.idToken)
  return claims?.sub ?? claims?.email ?? ''
}

export interface ServersState {
  /** False until the list and sign-ins were loaded from the platform. */
  ready: boolean
  servers: ServerConn[]
  activeId: string | null
  tokens: Record<string, TokenSet | null>
  /** Servers whose last renewal failed for a reason other than a refusal (retrying). */
  reconnecting: Record<string, boolean>
}

/**
 * Normalise what a person typed into a base URL: add a scheme (http for loopback hosts,
 * https otherwise), drop the query, hash and trailing slashes.
 */
export function normalizeServerUrl(input: string): string {
  const raw = input.trim()
  if (!raw) throw new Error('Enter the server URL')
  const withScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(raw)
    ? raw
    : `${/^(localhost|127\.|\[::1\])/i.test(raw) ? 'http' : 'https'}://${raw}`
  let url: URL
  try {
    url = new URL(withScheme)
  } catch {
    throw new Error(`"${raw}" isn't a URL`)
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') throw new Error('Use an http:// or https:// URL')
  return `${url.protocol}//${url.host}${url.pathname.replace(/\/+$/, '')}`
}

/** GET /server (no sign-in needed): what a client needs to connect. */
export async function fetchServerInfo(url: string, doFetch: typeof fetch = fetch): Promise<ServerInfo> {
  const client = new ApiClient({ baseUrl: url, fetch: doFetch })
  try {
    const info = await client.get<ServerInfo>('/server')
    if (!info || typeof info !== 'object' || !('auth' in info)) throw new Error('not a Stedra server')
    return info
  } catch (err) {
    if (err instanceof ApiError && err.status === NETWORK_ERROR) {
      throw new ApiError(NETWORK_ERROR, `Can't reach ${url}. Check the URL and that the server is running.`)
    }
    if (err instanceof ApiError) throw new ApiError(err.status, `${url} answered ${err.status}: ${err.detail}`)
    throw new Error(`${url} doesn't look like a Stedra server`)
  }
}

export interface ServerStoreOptions {
  platform: Platform
  fetch?: typeof fetch
  /** Added on first start when the list is empty (web: VITE_STEDRA_SERVER). */
  defaultServerUrl?: string
  /** Where the browser should come back after a web sign-in. */
  currentLocation?: () => string
}

/**
 * The servers the app knows, which one is active, and each one's sign-in. Plain object
 * with subscribe/getState so React reads it with useSyncExternalStore and the API client
 * can reach tokens and refresh outside React.
 */
export class ServerStore {
  private state: ServersState = { ready: false, servers: [], activeId: null, tokens: {}, reconnecting: {} }
  private readonly listeners = new Set<() => void>()
  private readonly identityListeners = new Set<(serverId: string) => void>()
  private readonly retries = new Map<string, number>()
  private readonly clients = new Map<string, ApiClient>()
  private readonly refreshing = new Map<string, Promise<boolean>>()
  private readonly timers = new Map<string, ReturnType<typeof setTimeout>>()
  private initPromise: Promise<void> | null = null
  readonly platform: Platform
  private readonly opts: ServerStoreOptions

  constructor(opts: ServerStoreOptions) {
    this.opts = opts
    this.platform = opts.platform
  }

  getState = (): ServersState => this.state

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  /**
   * Called when the person on a server changes (sign-out, or a sign-in as someone new), before
   * the new state is published: drop what was cached for the old person.
   */
  onIdentityChange = (listener: (serverId: string) => void): (() => void) => {
    this.identityListeners.add(listener)
    return () => this.identityListeners.delete(listener)
  }

  private identityChanged(id: string) {
    this.identityListeners.forEach((l) => l(id))
  }

  private setReconnecting(id: string, on: boolean) {
    if (!!this.state.reconnecting[id] === on) return
    const reconnecting = { ...this.state.reconnecting }
    if (on) reconnecting[id] = true
    else delete reconnecting[id]
    this.set({ reconnecting })
  }

  private set(patch: Partial<ServersState>) {
    this.state = { ...this.state, ...patch }
    this.listeners.forEach((l) => l())
  }

  get(id: string | null | undefined): ServerConn | undefined {
    return id ? this.state.servers.find((s) => s.id === id) : undefined
  }

  get active(): ServerConn | undefined {
    return this.get(this.state.activeId)
  }

  /** Load the list, sign-ins and active server; add the default server to an empty list. */
  init(): Promise<void> {
    this.initPromise ??= (async () => {
      let servers: ServerConn[] = []
      try {
        servers = await this.platform.loadServers()
      } catch {
        servers = []
      }
      const tokens: Record<string, TokenSet | null> = {}
      for (const s of servers) {
        if (!s.auth.enabled) continue
        try {
          tokens[s.id] = await this.platform.loadTokens(s.id)
        } catch {
          tokens[s.id] = null
        }
      }
      const saved = this.platform.loadActiveServerId()
      const activeId = servers.some((s) => s.id === saved) ? saved : (servers[0]?.id ?? null)
      this.set({ servers, tokens, activeId })
      for (const [id, t] of Object.entries(tokens)) if (t) this.schedule(id, t)
      if (servers.length === 0 && this.opts.defaultServerUrl) {
        try {
          await this.add(this.opts.defaultServerUrl)
        } catch {
          /* unreachable: the connect screen shows the empty list and the form */
        }
      }
      this.set({ ready: true })
      // Pick up name/version/auth changes in the background.
      for (const s of servers) void this.refreshInfo(s.id).catch(() => {})
    })()
    return this.initPromise
  }

  private async persist(servers: ServerConn[]) {
    this.set({ servers })
    try {
      await this.platform.saveServers(servers)
    } catch {
      /* keep the in-memory list */
    }
  }

  /** Add a server by URL (GET /server must answer). An existing URL is returned as it is. */
  async add(input: string): Promise<ServerConn> {
    const url = normalizeServerUrl(input)
    const existing = this.state.servers.find((s) => s.url === url)
    if (existing) {
      if (!this.state.activeId) this.setActive(existing.id)
      return existing
    }
    const info = await fetchServerInfo(url, this.opts.fetch)
    const conn: ServerConn = {
      id: `srv_${randomString(6)}`,
      url,
      name: info.name || new URL(url).host,
      version: info.version,
      auth: { ...info.auth },
    }
    await this.persist([...this.state.servers, conn])
    if (!this.state.activeId) this.setActive(conn.id)
    return conn
  }

  /** Re-read GET /server for one connection (keeps a rename). */
  async refreshInfo(id: string): Promise<void> {
    const s = this.get(id)
    if (!s) return
    const info = await fetchServerInfo(s.url, this.opts.fetch)
    const current = this.get(id)
    if (!current) return
    const changed =
      current.version !== info.version ||
      current.auth.enabled !== info.auth.enabled ||
      current.auth.issuer !== info.auth.issuer ||
      current.auth.client_id !== info.auth.client_id
    if (changed) {
      await this.persist(
        this.state.servers.map((x) => (x.id === id ? { ...x, version: info.version, auth: { ...info.auth } } : x)),
      )
    }
  }

  async rename(id: string, name: string) {
    const trimmed = name.trim()
    if (!trimmed) throw new Error('A server needs a name')
    await this.persist(this.state.servers.map((s) => (s.id === id ? { ...s, name: trimmed } : s)))
  }

  async remove(id: string) {
    this.clearTimer(id)
    this.retries.delete(id)
    this.identityChanged(id)
    this.clients.delete(id)
    try {
      await this.platform.clearTokens(id)
    } catch {
      /* ignore */
    }
    const servers = this.state.servers.filter((s) => s.id !== id)
    const tokens = { ...this.state.tokens }
    delete tokens[id]
    this.set({ tokens })
    await this.persist(servers)
    if (this.state.activeId === id) this.setActive(servers[0]?.id ?? null)
  }

  setActive(id: string | null) {
    this.set({ activeId: id })
    this.platform.saveActiveServerId(id)
  }

  session(id: string | null | undefined): SessionState {
    const s = this.get(id)
    if (!s || !s.auth.enabled) return 'not_needed'
    if (!this.state.tokens[s.id]) return 'signed_out'
    return this.state.reconnecting[s.id] ? 'reconnecting' : 'signed_in'
  }

  /** Desktop: sign in now. Web: go to Dex (the page unloads; /callback finishes). */
  async signIn(id: string, returnTo?: string): Promise<void> {
    const s = this.get(id)
    if (!s) throw new Error('Unknown server')
    if (!s.auth.enabled) return
    if (this.platform.desktopAuth) {
      await this.setTokens(id, await desktopSignIn(s, this.platform))
      return
    }
    await beginWebSignIn(s, returnTo ?? this.opts.currentLocation?.() ?? '/')
  }

  async setTokens(id: string, tokens: TokenSet) {
    // A renewal keeps the cache; a sign-in (perhaps as someone else) starts afresh.
    if (identity(this.state.tokens[id]) !== identity(tokens)) {
      this.identityChanged(id)
      this.refreshing.delete(id)
    }
    this.set({ tokens: { ...this.state.tokens, [id]: tokens } })
    try {
      await this.platform.saveTokens(id, tokens)
    } catch {
      /* in memory only */
    }
    this.schedule(id, tokens)
  }

  async signOut(id: string) {
    this.clearTimer(id)
    this.refreshing.delete(id)
    this.retries.delete(id)
    this.identityChanged(id)
    const reconnecting = { ...this.state.reconnecting }
    delete reconnecting[id]
    this.set({ tokens: { ...this.state.tokens, [id]: null }, reconnecting })
    try {
      await this.platform.clearTokens(id)
    } catch {
      /* ignore */
    }
  }

  /** The bearer for a server: refreshed first when it is about to expire. */
  async getToken(id: string): Promise<string | null> {
    const s = this.get(id)
    if (!s?.auth.enabled) return null
    const t = this.state.tokens[id]
    if (!t) return null
    // While reconnecting the retry timer renews it (and a 401 tries again at once).
    if (t.expiresAt - Date.now() < REFRESH_LEEWAY_MS && t.refreshToken && !this.state.reconnecting[id]) {
      await this.refresh(id)
      return this.state.tokens[id]?.idToken ?? null
    }
    return t.idToken
  }

  /**
   * Renew a sign-in (deduplicated). False when it couldn't be renewed: signed out only when the
   * token endpoint refused the refresh token (invalid_grant, 400 / 401) or there is none. When
   * the sign-in service is unreachable or failing (network, 5xx), the tokens stay, the session
   * shows `reconnecting`, and it tries again with backoff (and on the next 401).
   */
  refresh(id: string): Promise<boolean> {
    const running = this.refreshing.get(id)
    if (running) return running
    const job = (async () => {
      const s = this.get(id)
      const t = this.state.tokens[id]
      if (!s?.auth.enabled) return false
      if (!t?.refreshToken) {
        await this.signOut(id)
        return false
      }
      try {
        const next = await refreshSignIn(s, t, this.platform)
        // signed out (or in again) meanwhile: this renewal belongs to the session that ended
        if (this.state.tokens[id] !== t) return false
        this.retries.delete(id)
        this.setReconnecting(id, false)
        await this.setTokens(id, next)
        return true
      } catch (err) {
        if (this.state.tokens[id] !== t) return false
        if (isRefusedGrant(err)) {
          await this.signOut(id)
          return false
        }
        this.retryLater(id)
        return false
      }
    })()
    this.refreshing.set(id, job)
    void job.finally(() => {
      if (this.refreshing.get(id) === job) this.refreshing.delete(id)
    })
    return job
  }

  private retryLater(id: string) {
    const attempt = this.retries.get(id) ?? 0
    this.retries.set(id, attempt + 1)
    this.setReconnecting(id, true)
    this.clearTimer(id)
    this.timers.set(
      id,
      setTimeout(() => void this.refresh(id), REFRESH_RETRY_MS[Math.min(attempt, REFRESH_RETRY_MS.length - 1)]),
    )
  }

  private clearTimer(id: string) {
    const timer = this.timers.get(id)
    if (timer) clearTimeout(timer)
    this.timers.delete(id)
  }

  private schedule(id: string, tokens: TokenSet) {
    this.clearTimer(id)
    if (!tokens.refreshToken) return
    // setTimeout caps at ~24.8 days; tokens live minutes to hours.
    const delay = Math.min(Math.max(tokens.expiresAt - Date.now() - REFRESH_LEEWAY_MS, 0), 2 ** 31 - 1)
    this.timers.set(
      id,
      setTimeout(() => void this.refresh(id), delay),
    )
  }

  /** The API client for one server (one per server, reused). */
  client(id: string): ApiClient {
    let c = this.clients.get(id)
    const s = this.get(id)
    if (!s) throw new Error('Unknown server')
    if (!c || c.baseUrl !== s.url) {
      c = new ApiClient({
        baseUrl: s.url,
        fetch: this.opts.fetch,
        getToken: () => this.getToken(id),
        onUnauthorized: async () => (this.get(id)?.auth.enabled ? this.refresh(id) : false),
      })
      this.clients.set(id, c)
    }
    return c
  }

  dispose() {
    for (const id of [...this.timers.keys()]) this.clearTimer(id)
  }
}
