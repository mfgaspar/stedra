import type {
  StedraDesktopBridge,
  DesktopNotification,
  DesktopRefreshOptions,
  DesktopSignInOptions,
  ServerConn,
  TokenSet,
} from './bridge'
import { desktopPlatform } from './desktop'
import { webPlatform } from './web'

export type { ServerConn, TokenSet } from './bridge'

/**
 * Where the app keeps its server list and sign-ins, and how it signs in. The desktop build
 * goes through the Electron bridge (encrypted token store, loopback sign-in in the main
 * process); the web build uses browser storage and a redirect sign-in (src/api/auth.ts).
 */
export interface Platform {
  kind: 'web' | 'desktop'
  /** darwin / win32 / linux on desktop; null on the web. */
  os: StedraDesktopBridge['platform'] | null
  loadServers(): Promise<ServerConn[]>
  saveServers(list: ServerConn[]): Promise<void>
  loadTokens(serverId: string): Promise<TokenSet | null>
  saveTokens(serverId: string, tokens: TokenSet): Promise<void>
  clearTokens(serverId: string): Promise<void>
  /** The active server id: a per-device convenience, kept in localStorage on both. */
  loadActiveServerId(): string | null
  saveActiveServerId(id: string | null): void
  openExternal(url: string): Promise<void>
  /** Desktop-only OS notification support; null on the web. */
  desktopNotifications: null | {
    show(notification: DesktopNotification): Promise<boolean>
  }
  /** Desktop only: sign in / refresh in the main process. */
  desktopAuth: null | {
    signIn(opts: DesktopSignInOptions): Promise<TokenSet>
    refresh(opts: DesktopRefreshOptions): Promise<TokenSet>
  }
}

export function detectPlatform(): Platform {
  const bridge = typeof window !== 'undefined' ? window.composeDesktop : undefined
  return bridge ? desktopPlatform(bridge) : webPlatform
}

/** The platform for this window, chosen once at load. */
export const platform: Platform = detectPlatform()
