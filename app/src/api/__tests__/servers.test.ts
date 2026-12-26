import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { memoryPlatform } from '@/test/memoryPlatform'
import { ApiError } from '../client'
import { clearDiscoveryCache } from '../oidc'
import { normalizeServerUrl, REFRESH_RETRY_MS, ServerStore } from '../servers'

const noError = (): never => {
  throw new Error('expected the request to fail')
}

describe('normalizeServerUrl', () => {
  it('adds a scheme and drops trailing slashes, query and hash', () => {
    expect(normalizeServerUrl(' 127.0.0.1:8765/ ')).toBe('http://127.0.0.1:8765')
    expect(normalizeServerUrl('localhost:8765')).toBe('http://localhost:8765')
    expect(normalizeServerUrl('stedra.example.com/api/?x=1#y')).toBe('https://stedra.example.com/api')
    expect(normalizeServerUrl('HTTP://Example.com')).toBe('http://example.com')
  })

  it('refuses what is not a URL', () => {
    expect(() => normalizeServerUrl('')).toThrow('Enter the server URL')
    expect(() => normalizeServerUrl('ftp://x')).toThrow('http')
  })
})

describe('ServerStore', () => {
  it('adds a server by URL from GET /server, persists it and makes it active', async () => {
    const platform = memoryPlatform()
    const store = new ServerStore({ platform })
    await store.init()
    const conn = await store.add('127.0.0.1:8765/')
    expect(conn).toMatchObject({ url: DEMO_URL, name: 'Stedra demo', version: fixtures.server.version })
    expect(conn.auth).toEqual({ enabled: false, issuer: null, client_id: null })
    expect(platform.saved.servers).toEqual([conn])
    expect(platform.saved.activeId).toBe(conn.id)
    expect(store.session(conn.id)).toBe('not_needed')

    // The same URL again is the same connection.
    await expect(store.add(DEMO_URL)).resolves.toEqual(conn)
    expect(platform.saved.servers).toHaveLength(1)

    // A new store over the same platform finds it again.
    const again = new ServerStore({ platform })
    await again.init()
    expect(again.getState()).toMatchObject({ ready: true, servers: [conn], activeId: conn.id })
  })

  it('says when a server is unreachable, and adds nothing', async () => {
    server.use(http.get('http://down.test/server', () => HttpResponse.error()))
    const platform = memoryPlatform()
    const store = new ServerStore({ platform })
    await store.init()
    const err = await store.add('http://down.test').then(noError, (e: unknown) => e as ApiError)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.detail).toMatch(/Can't reach http:\/\/down\.test/)
    expect(platform.saved.servers).toEqual([])
  })

  it('identifies an incompatible endpoint as not being a Stedra server', async () => {
    server.use(http.get(`${DEMO_URL}/server`, () => HttpResponse.json({ name: 'other' })))
    const store = new ServerStore({ platform: memoryPlatform() })
    await store.init()

    await expect(store.add(DEMO_URL)).rejects.toThrow(`${DEMO_URL} doesn't look like a Stedra server`)
  })

  it('adds the default server to an empty list', async () => {
    const store = new ServerStore({ platform: memoryPlatform(), defaultServerUrl: DEMO_URL })
    await store.init()
    expect(store.getState().servers.map((s) => s.url)).toEqual([DEMO_URL])
    expect(store.active?.url).toBe(DEMO_URL)
  })

  it('renames and removes; removing the active one picks another', async () => {
    server.use(
      http.get('http://other.test/server', () =>
        HttpResponse.json({ name: 'other', version: '1', auth: { enabled: true, issuer: 'https://dex.test', client_id: 'stedra-desktop' } }),
      ),
    )
    const platform = memoryPlatform()
    const store = new ServerStore({ platform })
    await store.init()
    const a = await store.add(DEMO_URL)
    const b = await store.add('http://other.test')
    expect(store.session(b.id)).toBe('signed_out')
    await store.rename(a.id, 'Demo')
    expect(platform.saved.servers[0].name).toBe('Demo')
    await store.remove(a.id)
    expect(store.getState().activeId).toBe(b.id)
    expect(platform.saved.servers.map((s) => s.id)).toEqual([b.id])
  })

  it('a failed refresh signs the server out', async () => {
    const conn = {
      id: 'srv_x',
      url: 'http://auth.test',
      name: 'auth',
      version: '1',
      auth: { enabled: true, issuer: 'https://dex.test', client_id: 'stedra-desktop' },
    }
    server.use(http.get('http://auth.test/server', () => HttpResponse.json({ name: 'auth', version: '1', auth: conn.auth })))
    const platform = memoryPlatform({
      servers: [conn],
      tokens: { srv_x: { idToken: 'a.b.c', refreshToken: null, expiresAt: Date.now() + 3_600_000 } },
    })
    const store = new ServerStore({ platform })
    await store.init()
    expect(store.session('srv_x')).toBe('signed_in')
    await expect(store.getToken('srv_x')).resolves.toBe('a.b.c')
    await expect(store.refresh('srv_x')).resolves.toBe(false)
    expect(store.session('srv_x')).toBe('signed_out')
    expect(platform.saved.tokens.srv_x).toBeUndefined()
    store.dispose()
  })

  describe('refresh failures', () => {
    const conn = {
      id: 'srv_r',
      url: 'http://auth.test',
      name: 'auth',
      version: '1',
      auth: { enabled: true, issuer: 'https://dex.test', client_id: 'stedra-desktop' },
    }
    const jwt = (sub: string, tag = '') =>
      `h.${btoa(JSON.stringify({ sub, exp: Math.floor(Date.now() / 1000) + 3600, tag })).replace(/=+$/, '')}.s`
    const old = { idToken: jwt('ana', 'old'), refreshToken: 'r1', expiresAt: Date.now() + 3_600_000 }

    /** Dex at https://dex.test whose token endpoint answers with `token()` in turn. */
    function dex(...answers: (() => Response)[]) {
      let calls = 0
      server.use(
        http.get('http://auth.test/server', () => HttpResponse.json({ name: 'auth', version: '1', auth: conn.auth })),
        http.get('https://dex.test/.well-known/openid-configuration', () =>
          HttpResponse.json({ issuer: 'https://dex.test', authorization_endpoint: 'https://dex.test/auth', token_endpoint: 'https://dex.test/token' }),
        ),
        http.post('https://dex.test/token', () => answers[Math.min(calls++, answers.length - 1)]()),
      )
      return () => calls
    }

    async function signedIn() {
      const platform = memoryPlatform({ servers: [conn], tokens: { srv_r: old } })
      const store = new ServerStore({ platform })
      await store.init()
      return { store, platform }
    }

    afterEach(() => {
      clearDiscoveryCache()
      vi.useRealTimers()
    })

    it('signs out when Dex refuses the refresh token (invalid_grant)', async () => {
      dex(() => HttpResponse.json({ error: 'invalid_grant', error_description: 'Refresh token is invalid' }, { status: 400 }))
      const { store, platform } = await signedIn()
      await expect(store.refresh('srv_r')).resolves.toBe(false)
      expect(store.session('srv_r')).toBe('signed_out')
      expect(platform.saved.tokens.srv_r).toBeUndefined()
      store.dispose()
    })

    it('does not restore a session that was signed out during its renewal', async () => {
      let answer = () => {}
      const asked = new Promise<void>((resolve) => {
        dex()
        server.use(
          http.post('https://dex.test/token', () => {
            resolve()
            return new Promise<Response>((send) => {
              answer = () => send(HttpResponse.json({ id_token: jwt('ana', 'new'), refresh_token: 'r2', expires_in: 3600 }))
            })
          }),
        )
      })
      const { store, platform } = await signedIn()
      const renewal = store.refresh('srv_r')
      await asked
      await store.signOut('srv_r')
      answer()
      await expect(renewal).resolves.toBe(false)
      expect(store.session('srv_r')).toBe('signed_out')
      expect(platform.saved.tokens.srv_r).toBeUndefined()
      store.dispose()
    })

    it('signs out on a 401 from the token endpoint', async () => {
      dex(() => HttpResponse.json({ error: 'invalid_client' }, { status: 401 }))
      const { store } = await signedIn()
      await expect(store.refresh('srv_r')).resolves.toBe(false)
      expect(store.session('srv_r')).toBe('signed_out')
      store.dispose()
    })

    it('keeps the sign-in through network errors and 5xx, retrying with backoff', async () => {
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
      const fresh = jwt('ana', 'new')
      const calls = dex(
        () => HttpResponse.error(),
        () => HttpResponse.json({ error: 'server_error' }, { status: 503 }),
        () => HttpResponse.json({ id_token: fresh, refresh_token: 'r2', expires_in: 3600 }),
      )
      const { store, platform } = await signedIn()
      const removed: string[] = []
      store.onIdentityChange((id) => removed.push(id))

      await expect(store.refresh('srv_r')).resolves.toBe(false)
      expect(store.session('srv_r')).toBe('reconnecting')
      expect(platform.saved.tokens.srv_r).toEqual(old)
      await expect(store.getToken('srv_r')).resolves.toBe(old.idToken)

      // The next 401 tries again at once: Dex answers 503, still kept.
      await expect(store.refresh('srv_r')).resolves.toBe(false)
      expect(calls()).toBe(2)
      expect(store.session('srv_r')).toBe('reconnecting')

      // The backoff timer renews it.
      await vi.advanceTimersByTimeAsync(REFRESH_RETRY_MS[1])
      await vi.waitFor(() => expect(store.session('srv_r')).toBe('signed_in'))
      expect(calls()).toBe(3)
      expect(platform.saved.tokens.srv_r).toMatchObject({ idToken: fresh, refreshToken: 'r2' })
      // The same person renewed: the cache stays.
      expect(removed).toEqual([])
      store.dispose()
    })

    it('tells a sign-in as someone else and a sign-out to the identity listeners', async () => {
      dex(() => HttpResponse.json({}))
      const { store } = await signedIn()
      const removed: string[] = []
      store.onIdentityChange((id) => removed.push(id))
      await store.setTokens('srv_r', { ...old, idToken: jwt('ana', 'renewed') })
      expect(removed).toEqual([])
      await store.setTokens('srv_r', { ...old, idToken: jwt('bea') })
      expect(removed).toEqual(['srv_r'])
      await store.signOut('srv_r')
      expect(removed).toEqual(['srv_r', 'srv_r'])
      store.dispose()
    })
  })
})
