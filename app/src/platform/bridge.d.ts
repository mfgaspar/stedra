/*
 * The desktop bridge (`window.composeDesktop`), exposed by app/electron/preload.ts (Task 9).
 * The renderer only ever reaches it through src/platform.
 */

/** A server the app connects to, as stored by the platform. */
export interface ServerConn {
  /** Local id (stable across renames and URL edits). */
  id: string
  /** Base URL, normalised: scheme + host + optional path, no trailing slash. */
  url: string
  /** Display name: the server's own name unless the person renamed it. */
  name: string
  version: string
  auth: {
    enabled: boolean
    issuer: string | null
    client_id: string | null
  }
}

/** One server's sign-in. The id token is the bearer. */
export interface TokenSet {
  idToken: string
  refreshToken?: string | null
  /** When the id token expires, ms since the epoch. */
  expiresAt: number
}

export interface DesktopSignInOptions {
  issuer: string
  clientId: string
  scopes: string[]
}

export interface DesktopRefreshOptions {
  issuer: string
  clientId: string
  refreshToken: string
}

export interface DesktopNotification {
  title: string
  body: string
}

export interface StedraDesktopBridge {
  platform: 'darwin' | 'win32' | 'linux'
  servers: {
    get(): Promise<ServerConn[]>
    set(list: ServerConn[]): Promise<void>
  }
  tokens: {
    get(serverId: string): Promise<TokenSet | null>
    set(serverId: string, tokens: TokenSet): Promise<void>
    clear(serverId: string): Promise<void>
  }
  auth: {
    /** Loopback PKCE flow in the main process (system browser); resolves with the tokens. */
    signIn(opts: DesktopSignInOptions): Promise<TokenSet>
    refresh(opts: DesktopRefreshOptions): Promise<TokenSet>
  }
  notifications: {
    show(notification: DesktopNotification): Promise<boolean>
  }
  openExternal(url: string): Promise<void>
}

declare global {
  interface Window {
    composeDesktop?: StedraDesktopBridge
  }
}
