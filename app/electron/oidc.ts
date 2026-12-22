/*
 * Desktop sign-in: the OAuth 2.0 loopback flow for native apps (RFC 8252) with PKCE, run in the
 * main process. The system browser goes to Dex; Dex redirects to
 * http://127.0.0.1:53682/callback where a one-shot server takes the code; the code is
 * exchanged with Node's fetch (no CORS). Tokens come back in the renderer's TokenSet shape,
 * built by the same helpers the web flow uses (src/api/oidc.ts).
 *
 * The port is fixed: Dex matches redirect URIs exactly (it has no any-port loopback rule), and
 * the stedra-desktop client registers http://127.0.0.1:53682/callback (and the localhost
 * spelling) in deploy/docker-compose/dex.yml and the Kubernetes and Helm Dex configs.
 *
 * No Electron imports: the browser opener is passed in, so this is unit-testable.
 */
import http from 'node:http'
import type { DesktopRefreshOptions, DesktopSignInOptions, TokenSet } from '../src/platform/bridge'
import { authorizeUrl, discover, exchangeCode, refreshTokens } from '../src/api/oidc'
import { createPkce } from '../src/api/pkce'

export const SIGN_IN_TIMEOUT_MS = 5 * 60_000
export const CALLBACK_PATH = '/callback'
/** The callback port every Dex config registers for stedra-desktop. */
export const CALLBACK_PORT = 53682
export const REDIRECT_URI = `http://127.0.0.1:${CALLBACK_PORT}${CALLBACK_PATH}`
export const PORT_BUSY_MESSAGE = `Another sign-in is in progress or port ${CALLBACK_PORT} is in use. Finish or close it, then sign in again.`

export type CallbackOutcome =
  | { kind: 'code'; code: string }
  | { kind: 'error'; message: string }
  /** Not the callback (favicon, a stray request): answer 404 and keep waiting. */
  | { kind: 'ignore' }

/** Read Dex's redirect: the right path, the expected state, then a code or an error. */
export function parseCallback(requestUrl: string, expectedState: string): CallbackOutcome {
  let url: URL
  try {
    url = new URL(requestUrl, 'http://127.0.0.1')
  } catch {
    return { kind: 'ignore' }
  }
  if (url.pathname !== CALLBACK_PATH) return { kind: 'ignore' }
  const p = url.searchParams
  if (p.get('state') !== expectedState) {
    return { kind: 'error', message: 'The sign-in answer did not match this sign-in (state mismatch). Sign in again.' }
  }
  const error = p.get('error')
  if (error) return { kind: 'error', message: p.get('error_description') || `Sign-in was refused (${error})` }
  const code = p.get('code')
  if (!code) return { kind: 'error', message: 'The sign-in answer is missing its code.' }
  return { kind: 'code', code }
}

const escapeHtml = (s: string) =>
  s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!)

/** The small page the browser shows after the redirect. */
export function callbackPage(ok: boolean, message?: string): string {
  const title = ok ? 'Signed in' : 'Sign-in failed'
  const body = ok
    ? 'You can close this tab and go back to Stedra.'
    : `${escapeHtml(message ?? 'Something went wrong.')} Go back to Stedra and try again.`
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title} · Stedra</title>
<style>
:root{--paper:#f7f6f1;--card:#fff;--ink:#0e0e14;--muted:#0e0e149e;--line:rgba(14,14,20,.12);--critical:#c63224}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--paper);color:var(--ink);font:16px/1.5 Archivo,system-ui,sans-serif;padding:16px}
main{background:var(--card);border:1px solid var(--line);border-radius:.75rem;padding:32px;max-width:440px;width:100%}
.mark{font:500 12px/1 "JetBrains Mono",ui-monospace,monospace;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 16px}
h1{font-size:22px;margin:0 0 8px;font-weight:600}p{margin:0;color:var(--muted)}h1.err{color:var(--critical)}
</style></head><body><main><p class="mark">Stedra</p><h1${ok ? '' : ' class="err"'}>${title}${ok ? ' — you can close this tab' : ''}</h1><p>${body}</p></main></body></html>`
}

export interface LoopbackServer {
  redirectUri: string
  /** Resolves with the code; rejects on an error answer, timeout or close(). */
  code: Promise<string>
  close(): void
  /** Resolves once the listener is gone and the port is free again. */
  closed: Promise<void>
}

/**
 * One-shot callback server on 127.0.0.1:53682 (`port` is for tests). Rejects with
 * PORT_BUSY_MESSAGE when the port is taken, by another sign-in or another program.
 */
export async function startLoopback(
  state: string,
  timeoutMs = SIGN_IN_TIMEOUT_MS,
  port = CALLBACK_PORT,
): Promise<LoopbackServer> {
  let settle!: { resolve: (code: string) => void; reject: (e: Error) => void }
  const code = new Promise<string>((resolve, reject) => {
    settle = { resolve, reject }
  })
  // Closing before anyone awaits (e.g. the browser failed to open) mustn't be "unhandled".
  code.catch(() => {})
  let done = false
  const server = http.createServer((req, res) => {
    const outcome = done ? ({ kind: 'ignore' } as const) : parseCallback(req.url ?? '/', state)
    if (outcome.kind === 'ignore') {
      res.writeHead(404, { 'Content-Type': 'text/plain' }).end('Not found')
      return
    }
    const ok = outcome.kind === 'code'
    res
      .writeHead(ok ? 200 : 400, {
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': 'no-store',
        Connection: 'close',
      })
      .end(callbackPage(ok, ok ? undefined : outcome.message))
    finish(ok ? null : new Error(outcome.message), ok ? outcome.code : undefined)
  })
  const closed = new Promise<void>((resolve) => server.once('close', () => resolve()))
  function finish(err: Error | null, value?: string) {
    if (done) return
    done = true
    clearTimeout(timer)
    server.close()
    server.closeAllConnections?.()
    if (err) settle.reject(err)
    else settle.resolve(value!)
  }
  await new Promise<void>((resolve, reject) => {
    server.once('error', (e: NodeJS.ErrnoException) =>
      reject(e.code === 'EADDRINUSE' ? new Error(PORT_BUSY_MESSAGE) : e),
    )
    server.listen(port, '127.0.0.1', () => resolve())
  })
  // Only after listen: a busy port mustn't leave a timer behind. finish() can't run before this.
  const timer = setTimeout(() => finish(new Error('Sign-in timed out. Sign in again.')), timeoutMs)
  return {
    redirectUri: `http://127.0.0.1:${port}${CALLBACK_PATH}`,
    code,
    close: () => finish(new Error('Sign-in was cancelled.')),
    closed,
  }
}

export interface FlowDeps {
  openExternal: (url: string) => Promise<void>
  fetch?: typeof fetch
  timeoutMs?: number
}

let active: LoopbackServer | null = null

/**
 * Run the whole sign-in. Starting a new one cancels any sign-in still waiting and waits for
 * its listener to free the port.
 */
export async function signIn(opts: DesktopSignInOptions, deps: FlowDeps): Promise<TokenSet> {
  const doFetch = deps.fetch ?? fetch
  const config = await discover(opts.issuer, doFetch)
  const pkce = await createPkce()
  if (active) {
    const previous = active
    active = null
    previous.close()
    await previous.closed
  }
  const loop = await startLoopback(pkce.state, deps.timeoutMs)
  active = loop
  try {
    await deps.openExternal(
      authorizeUrl(config, {
        clientId: opts.clientId,
        redirectUri: loop.redirectUri,
        challenge: pkce.challenge,
        state: pkce.state,
        scopes: opts.scopes,
      }),
    )
    const code = await loop.code
    return await exchangeCode(
      config,
      { code, verifier: pkce.verifier, clientId: opts.clientId, redirectUri: loop.redirectUri },
      doFetch,
    )
  } finally {
    loop.close()
    if (active === loop) active = null
  }
}

export async function refresh(opts: DesktopRefreshOptions, deps: Pick<FlowDeps, 'fetch'> = {}): Promise<TokenSet> {
  const doFetch = deps.fetch ?? fetch
  const config = await discover(opts.issuer, doFetch)
  return refreshTokens(config, { refreshToken: opts.refreshToken, clientId: opts.clientId }, doFetch)
}
