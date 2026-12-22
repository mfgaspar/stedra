import type { Platform } from './index'
import type { ServerConn, TokenSet } from './bridge'
import { loadActiveServerId, local, saveActiveServerId, session } from './storage'

const SERVERS_KEY = 'stedra.servers'
const tokensKey = (serverId: string) => `stedra.tokens.${serverId}`

/** Web: servers in localStorage, sign-ins in sessionStorage (gone when the tab closes). */
export const webPlatform: Platform = {
  kind: 'web',
  os: null,
  async loadServers() {
    const list = local.getJson<ServerConn[]>(SERVERS_KEY)
    return Array.isArray(list) ? list : []
  },
  async saveServers(list) {
    local.setJson(SERVERS_KEY, list)
  },
  async loadTokens(serverId) {
    return session.getJson<TokenSet>(tokensKey(serverId))
  },
  async saveTokens(serverId, tokens) {
    session.setJson(tokensKey(serverId), tokens)
  },
  async clearTokens(serverId) {
    session.remove(tokensKey(serverId))
  },
  loadActiveServerId,
  saveActiveServerId,
  async openExternal(url) {
    window.open(url, '_blank', 'noopener,noreferrer')
  },
  desktopNotifications: null,
  desktopAuth: null,
}
