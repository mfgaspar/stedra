// @vitest-environment node
import net from 'node:net'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearDiscoveryCache } from '../../src/api/oidc'
import {
  CALLBACK_PORT,
  PORT_BUSY_MESSAGE,
  callbackPage,
  parseCallback,
  refresh,
  signIn,
  startLoopback,
} from '../oidc'

const ISSUER = 'http://dex.test/dex'
const discovery = {
  issuer: ISSUER,
  authorization_endpoint: `${ISSUER}/auth`,
  token_endpoint: `${ISSUER}/token`,
}

/** A JWT with the given claims (unsigned: the app never verifies, the server does). */
function jwt(claims: object): string {
  const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString('base64url')
  return `${b64({ alg: 'none' })}.${b64(claims)}.sig`
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** Fetch for Dex: discovery and the token endpoint; records token-call bodies. */
function dexFetch(tokenBody: unknown, tokenStatus = 200) {
  const calls: URLSearchParams[] = []
  const fn = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
    const url = String(input)
    if (url === `${ISSUER}/.well-known/openid-configuration`) return json(discovery)
    if (url === discovery.token_endpoint) {
      calls.push(new URLSearchParams(String(init?.body)))
      return json(tokenBody, tokenStatus)
    }
    return new Response('nope', { status: 404 })
  })
  return { fetch: fn as unknown as typeof fetch, calls }
}

/** Plays the browser: follows the authorize URL straight back to the loopback callback. */
function browser(answer: (params: URLSearchParams) => Record<string, string>) {
  const seen: { authorize?: URL; page?: { status: number; body: string } } = {}
  const openExternal = vi.fn(async (url: string) => {
    const authorize = new URL(url)
    seen.authorize = authorize
    const redirect = new URL(authorize.searchParams.get('redirect_uri')!)
    for (const [k, v] of Object.entries(answer(authorize.searchParams))) redirect.searchParams.set(k, v)
    // Real HTTP to the loopback server, in the background like a browser would.
    void fetch(redirect).then(async (res) => {
      seen.page = { status: res.status, body: await res.text() }
    })
  })
  return { openExternal, seen }
}

/** Is something listening on the callback port? (A bare TCP connect, so no pooled socket.) */
function listening(): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = net.connect(CALLBACK_PORT, '127.0.0.1')
    socket.once('connect', () => {
      socket.destroy()
      resolve(true)
    })
    socket.once('error', () => resolve(false))
  })
}

afterEach(() => clearDiscoveryCache())

describe('parseCallback', () => {
  it('takes the code when the state matches', () => {
    expect(parseCallback('/callback?code=abc&state=s1', 's1')).toEqual({ kind: 'code', code: 'abc' })
  })
  it('refuses a mismatched or missing state', () => {
    expect(parseCallback('/callback?code=abc&state=evil', 's1').kind).toBe('error')
    expect(parseCallback('/callback?code=abc', 's1').kind).toBe('error')
  })
  it('reports an error answer', () => {
    expect(parseCallback('/callback?error=access_denied&error_description=Nope&state=s1', 's1')).toEqual({
      kind: 'error',
      message: 'Nope',
    })
  })
  it('ignores other paths', () => {
    expect(parseCallback('/favicon.ico', 's1')).toEqual({ kind: 'ignore' })
  })
  it('escapes messages in the error page', () => {
    expect(callbackPage(false, '<script>x</script>')).not.toContain('<script>x')
  })
})

describe('signIn (loopback PKCE)', () => {
  it('opens the browser with PKCE, takes the callback, exchanges the code', async () => {
    const exp = Math.floor(Date.now() / 1000) + 3600
    const idToken = jwt({ sub: 'u1', exp })
    const dex = dexFetch({ id_token: idToken, refresh_token: 'r1', expires_in: 3600 })
    const b = browser((p) => ({ code: 'the-code', state: p.get('state')! }))

    const tokens = await signIn(
      { issuer: ISSUER, clientId: 'stedra-desktop', scopes: ['openid', 'offline_access'] },
      { openExternal: b.openExternal, fetch: dex.fetch },
    )

    // Same shape as the web flow (toTokenSet): expiresAt from the id token's exp.
    expect(tokens).toEqual({ idToken, refreshToken: 'r1', expiresAt: exp * 1000 })
    const a = b.seen.authorize!
    expect(a.origin + a.pathname).toBe(discovery.authorization_endpoint)
    expect(a.searchParams.get('client_id')).toBe('stedra-desktop')
    expect(a.searchParams.get('scope')).toBe('openid offline_access')
    expect(a.searchParams.get('code_challenge_method')).toBe('S256')
    // The fixed callback the Dex configs register (Dex matches redirect URIs exactly).
    expect(a.searchParams.get('redirect_uri')).toBe('http://127.0.0.1:53682/callback')
    const form = dex.calls[0]
    expect(form.get('grant_type')).toBe('authorization_code')
    expect(form.get('code')).toBe('the-code')
    expect(form.get('redirect_uri')).toBe(a.searchParams.get('redirect_uri'))
    // The verifier hashes to the challenge sent to the browser.
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(form.get('code_verifier')!))
    expect(Buffer.from(digest).toString('base64url')).toBe(a.searchParams.get('code_challenge'))
    await vi.waitFor(() => expect(b.seen.page?.status).toBe(200))
    expect(b.seen.page?.body).toContain('Signed in')
  })

  it('rejects on a state mismatch and shows the error page', async () => {
    const dex = dexFetch({ id_token: jwt({}) })
    const b = browser(() => ({ code: 'c', state: 'forged' }))
    await expect(
      signIn({ issuer: ISSUER, clientId: 'c', scopes: ['openid'] }, { openExternal: b.openExternal, fetch: dex.fetch }),
    ).rejects.toThrow(/state mismatch/)
    expect(dex.calls).toHaveLength(0)
    await vi.waitFor(() => expect(b.seen.page?.status).toBe(400))
  })

  it('surfaces the token endpoint error', async () => {
    const dex = dexFetch({ error: 'invalid_grant', error_description: 'Code expired' }, 400)
    const b = browser((p) => ({ code: 'c', state: p.get('state')! }))
    await expect(
      signIn({ issuer: ISSUER, clientId: 'c', scopes: ['openid'] }, { openExternal: b.openExternal, fetch: dex.fetch }),
    ).rejects.toThrow('Code expired')
  })

  it('cancels a sign-in still waiting, and the new one gets the port', async () => {
    const dex = dexFetch({ id_token: jwt({ exp: 2_000_000_000 }) })
    const first = signIn(
      { issuer: ISSUER, clientId: 'c', scopes: ['openid'] },
      { openExternal: async () => {}, fetch: dex.fetch },
    )
    const rejected = expect(first).rejects.toThrow(/cancelled/)
    await vi.waitFor(() => expect(listening()).resolves.toBe(true)) // the first one listens
    const b = browser((p) => ({ code: 'c2', state: p.get('state')! }))
    const second = signIn({ issuer: ISSUER, clientId: 'c', scopes: ['openid'] }, { openExternal: b.openExternal, fetch: dex.fetch })
    await rejected
    await expect(second).resolves.toMatchObject({ expiresAt: 2_000_000_000_000 })
  })

  it('says so when the callback port is busy', async () => {
    const blocker = net.createServer()
    await new Promise<void>((resolve) => blocker.listen(CALLBACK_PORT, '127.0.0.1', resolve))
    try {
      const dex = dexFetch({})
      const openExternal = vi.fn(async () => {})
      await expect(
        signIn({ issuer: ISSUER, clientId: 'c', scopes: ['openid'] }, { openExternal, fetch: dex.fetch }),
      ).rejects.toThrow(PORT_BUSY_MESSAGE)
      expect(openExternal).not.toHaveBeenCalled()
    } finally {
      await new Promise((r) => blocker.close(r))
    }
  })

  it('times out when the browser never comes back', async () => {
    const dex = dexFetch({})
    await expect(
      signIn(
        { issuer: ISSUER, clientId: 'c', scopes: ['openid'] },
        { openExternal: async () => {}, fetch: dex.fetch, timeoutMs: 50 },
      ),
    ).rejects.toThrow(/timed out/)
  })
})

describe('startLoopback', () => {
  it('404s stray requests and keeps waiting, then closes after the callback', async () => {
    const loop = await startLoopback('s1', 5000)
    expect(loop.redirectUri).toBe(`http://127.0.0.1:${CALLBACK_PORT}/callback`)
    const base = loop.redirectUri.replace('/callback', '')
    expect((await fetch(`${base}/favicon.ico`)).status).toBe(404)
    expect((await fetch(`${loop.redirectUri}?code=k&state=s1`)).status).toBe(200)
    await expect(loop.code).resolves.toBe('k')
    await expect(fetch(`${loop.redirectUri}?code=k2&state=s1`)).rejects.toThrow()
    await loop.closed
  })
})

describe('refresh', () => {
  it('keeps the old refresh token when Dex sends none', async () => {
    const idToken = jwt({ exp: 2_000_000_000 })
    const dex = dexFetch({ id_token: idToken })
    const tokens = await refresh({ issuer: ISSUER, clientId: 'stedra-desktop', refreshToken: 'old' }, { fetch: dex.fetch })
    expect(tokens).toEqual({ idToken, refreshToken: 'old', expiresAt: 2_000_000_000_000 })
    expect(dex.calls[0].get('grant_type')).toBe('refresh_token')
    expect(dex.calls[0].get('client_id')).toBe('stedra-desktop')
  })
})
