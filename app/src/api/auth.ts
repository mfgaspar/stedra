import type { Platform } from '@/platform'
import type { ServerConn, TokenSet } from '@/platform/bridge'
import { session } from '@/platform/storage'
import { authorizeUrl, discover, exchangeCode, OIDC_SCOPES, refreshTokens } from './oidc'
import { createPkce } from './pkce'

/** The web app's Dex client (a public client with web.allowedOrigins for the token call). */
export const WEB_CLIENT_ID: string = import.meta.env.VITE_OIDC_CLIENT_ID ?? 'stedra-web'

/** Renew this long before the id token expires. */
export const REFRESH_LEEWAY_MS = 60_000

/** Desktop signs in with the client id the server names; the web build with stedra-web. */
export function clientIdFor(server: ServerConn, platform: Platform): string {
  if (platform.kind === 'desktop') return server.auth.client_id ?? 'stedra-desktop'
  return WEB_CLIENT_ID
}

export function redirectUri(): string {
  return `${window.location.origin}/callback`
}

interface PendingSignIn {
  state: string
  verifier: string
  serverId: string
  issuer: string
  clientId: string
  redirectUri: string
  returnTo: string
}

const pendingKey = (state: string) => `stedra.oidc.${state}`

/**
 * Web: remember the PKCE verifier and where the person was, then go to Dex. The browser
 * comes back to /callback, where completeWebSignIn finishes.
 */
export async function beginWebSignIn(
  server: ServerConn,
  returnTo: string,
  go: (url: string) => void = (url) => window.location.assign(url),
): Promise<void> {
  if (!server.auth.enabled || !server.auth.issuer) throw new Error(`${server.name} doesn't use sign-in`)
  const config = await discover(server.auth.issuer)
  const pkce = await createPkce()
  const pending: PendingSignIn = {
    state: pkce.state,
    verifier: pkce.verifier,
    serverId: server.id,
    issuer: server.auth.issuer,
    clientId: WEB_CLIENT_ID,
    redirectUri: redirectUri(),
    returnTo,
  }
  session.setJson(pendingKey(pkce.state), pending)
  go(
    authorizeUrl(config, {
      clientId: pending.clientId,
      redirectUri: pending.redirectUri,
      challenge: pkce.challenge,
      state: pkce.state,
      scopes: OIDC_SCOPES,
    }),
  )
}

export interface CompletedSignIn {
  serverId: string
  tokens: TokenSet
  returnTo: string
}

/** Web: finish at /callback with Dex's `code` and `state`. */
export async function completeWebSignIn(params: URLSearchParams): Promise<CompletedSignIn> {
  const error = params.get('error')
  if (error) throw new Error(params.get('error_description') || `Sign-in was refused (${error})`)
  const state = params.get('state')
  const code = params.get('code')
  if (!state || !code) throw new Error('The sign-in answer is missing its code or state.')
  const pending = session.getJson<PendingSignIn>(pendingKey(state))
  if (!pending) throw new Error('This sign-in has expired or was started in another tab. Sign in again.')
  session.remove(pendingKey(state))
  const config = await discover(pending.issuer)
  const tokens = await exchangeCode(config, {
    code,
    verifier: pending.verifier,
    clientId: pending.clientId,
    redirectUri: pending.redirectUri,
  })
  return { serverId: pending.serverId, tokens, returnTo: pending.returnTo || '/' }
}

/** Desktop: the main process runs the loopback flow and hands back the tokens. */
export async function desktopSignIn(server: ServerConn, platform: Platform): Promise<TokenSet> {
  if (!platform.desktopAuth) throw new Error('Desktop sign-in is not available here')
  if (!server.auth.issuer) throw new Error(`${server.name} doesn't use sign-in`)
  return platform.desktopAuth.signIn({
    issuer: server.auth.issuer,
    clientId: clientIdFor(server, platform),
    scopes: OIDC_SCOPES,
  })
}

/** Renew a sign-in with its refresh token (Dex token endpoint, or the main process). */
export async function refreshSignIn(server: ServerConn, tokens: TokenSet, platform: Platform): Promise<TokenSet> {
  if (!tokens.refreshToken) throw new Error('No refresh token')
  if (!server.auth.issuer) throw new Error(`${server.name} doesn't use sign-in`)
  const clientId = clientIdFor(server, platform)
  if (platform.desktopAuth) {
    return platform.desktopAuth.refresh({ issuer: server.auth.issuer, clientId, refreshToken: tokens.refreshToken })
  }
  const config = await discover(server.auth.issuer)
  return refreshTokens(config, { refreshToken: tokens.refreshToken, clientId })
}
