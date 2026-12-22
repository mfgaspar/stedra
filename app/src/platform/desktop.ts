import type { Platform } from './index'
import type { StedraDesktopBridge } from './bridge'
import { loadActiveServerId, saveActiveServerId } from './storage'

/** Desktop: everything through the Electron bridge (tokens encrypted with safeStorage). */
export function desktopPlatform(bridge: StedraDesktopBridge): Platform {
  return {
    kind: 'desktop',
    os: bridge.platform,
    loadServers: () => bridge.servers.get(),
    saveServers: (list) => bridge.servers.set(list),
    loadTokens: (id) => bridge.tokens.get(id),
    saveTokens: (id, tokens) => bridge.tokens.set(id, tokens),
    clearTokens: (id) => bridge.tokens.clear(id),
    loadActiveServerId,
    saveActiveServerId,
    openExternal: (url) => bridge.openExternal(url),
    desktopNotifications: bridge.notifications,
    desktopAuth: { signIn: (o) => bridge.auth.signIn(o), refresh: (o) => bridge.auth.refresh(o) },
  }
}
