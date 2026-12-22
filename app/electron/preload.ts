/*
 * The sandboxed preload: exposes `window.composeDesktop` (src/platform/bridge.d.ts) and nothing
 * else. Every call is an ipcRenderer.invoke that main validates.
 */
import { contextBridge, ipcRenderer } from 'electron'
import type { StedraDesktopBridge } from '../src/platform/bridge'
import { IPC } from './ipc'

const platform = process.platform
const bridge: StedraDesktopBridge = {
  platform: platform === 'darwin' || platform === 'win32' ? platform : 'linux',
  servers: {
    get: () => ipcRenderer.invoke(IPC.serversGet),
    set: (list) => ipcRenderer.invoke(IPC.serversSet, list),
  },
  tokens: {
    get: (serverId) => ipcRenderer.invoke(IPC.tokensGet, serverId),
    set: (serverId, tokens) => ipcRenderer.invoke(IPC.tokensSet, serverId, tokens),
    clear: (serverId) => ipcRenderer.invoke(IPC.tokensClear, serverId),
  },
  auth: {
    signIn: (opts) => ipcRenderer.invoke(IPC.authSignIn, opts),
    refresh: (opts) => ipcRenderer.invoke(IPC.authRefresh, opts),
  },
  notifications: {
    show: (notification) => ipcRenderer.invoke(IPC.notificationsShow, notification),
  },
  openExternal: (url) => ipcRenderer.invoke(IPC.openExternal, url),
}

contextBridge.exposeInMainWorld('composeDesktop', bridge)
