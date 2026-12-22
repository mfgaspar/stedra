/*
 * The Electron main process: one window, the app:// protocol (production) or the Vite dev
 * server (development), the composeDesktop bridge's IPC, loopback sign-in, macOS menu.
 */
import path from 'node:path'
import {
  app,
  BrowserWindow,
  nativeTheme,
  ipcMain,
  Menu,
  Notification,
  protocol,
  safeStorage,
  screen,
  session,
  shell,
  type IpcMainInvokeEvent,
  type MenuItemConstructorOptions,
} from 'electron'
import { IPC } from './ipc'
import { notificationRequestFromArgs, type NotificationRequest } from './notification-args'
import * as oidc from './oidc'
import { APP_ORIGIN, APP_SCHEME, corsPatch, originOf, serveApp } from './protocol'
import { DesktopStore, loadWindowBounds, saveWindowBounds, type WindowBounds } from './store'
import * as v from './validate'

const PAPER = '#f7f6f1'
const PAPER_DARK = '#101820'
const DEFAULT_BOUNDS = { width: 1440, height: 900 }

/**
 * Where the renderer comes from: COMPOSE_DEV_URL, else the Vite dev server when running
 * unpackaged (`npm run desktop`), else the bundled dist/ over app://. COMPOSE_USE_DIST=1 forces
 * the bundle while unpackaged.
 */
const devUrl: string | null =
  process.env.COMPOSE_DEV_URL ||
  (app.isPackaged || process.env.COMPOSE_USE_DIST === '1' ? null : 'http://localhost:5173')
const isDev = devUrl !== null
const pageOrigin = devUrl ? originOf(devUrl)! : APP_ORIGIN
const startUrl = devUrl ?? `${APP_ORIGIN}/`
const distDir = path.join(app.getAppPath(), 'dist')
const startupNotification = notificationRequestFromArgs(process.argv)

function notificationIconPath(): string {
  return app.isPackaged
    ? path.join(process.resourcesPath, 'icon.png')
    : path.join(app.getAppPath(), 'build', 'icon.png')
}

// Same name (and so the same userData folder) unpackaged as packaged. COMPOSE_USER_DATA points
// it elsewhere (a throwaway profile for checks).
app.setName('Stedra')
if (process.env.COMPOSE_USER_DATA) app.setPath('userData', path.resolve(process.env.COMPOSE_USER_DATA))

protocol.registerSchemesAsPrivileged([
  { scheme: APP_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true, codeCache: true } },
])

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', (_event, commandLine) => {
    const request = notificationRequestFromArgs(commandLine)
    if (request) {
      showNativeNotification(request)
      return
    }
    const win = mainWindow
    if (!win) return
    if (win.isMinimized()) win.restore()
    win.focus()
  })
  app.whenReady().then(() => start(startupNotification), (err) => {
    console.error(err)
    app.quit()
  })
}

let mainWindow: BrowserWindow | null = null
let store: DesktopStore

async function start(notification?: NotificationRequest | null) {
  if (process.platform === 'darwin' && !app.isPackaged) {
    if (!app.dock) throw new Error('Cannot set the Stedra Dock icon: Dock is unavailable')
    app.dock.setIcon(path.join(app.getAppPath(), 'build', 'icon.png'))
  }
  store = new DesktopStore(app.getPath('userData'), safeStorage)
  if (!isDev) protocol.handle(APP_SCHEME, (req) => serveApp(distDir, req.url))
  registerIpc()
  buildMenu()
  guardSession()
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) void createWindow()
  })
  if (notification) {
    showNativeNotification(notification)
    return
  }
  await createWindow()
}

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

// ---------------------------------------------------------------- window

function onSomeDisplay(b: WindowBounds): boolean {
  if (b.x === undefined || b.y === undefined) return true
  const { x, y, width } = b
  return screen.getAllDisplays().some(({ workArea: a }) => x + width > a.x + 40 && x < a.x + a.width - 40 && y >= a.y - 10 && y < a.y + a.height - 40)
}

async function createWindow() {
  const userData = app.getPath('userData')
  const saved = await loadWindowBounds(userData)
  const bounds = saved && onSomeDisplay(saved) ? saved : null
  const win = new BrowserWindow({
    width: bounds?.width ?? DEFAULT_BOUNDS.width,
    height: bounds?.height ?? DEFAULT_BOUNDS.height,
    x: bounds?.x,
    y: bounds?.y,
    minWidth: 1024,
    minHeight: 700,
    backgroundColor: nativeTheme.shouldUseDarkColors ? PAPER_DARK : PAPER,
    title: 'Stedra',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      spellcheck: false,
    },
  })
  mainWindow = win
  if (bounds?.maximized) win.maximize()
  win.once('ready-to-show', () => win.show())

  win.on('close', () => {
    const b = win.getNormalBounds()
    void saveWindowBounds(userData, { ...b, maximized: win.isMaximized() }).catch(() => {})
  })
  win.on('closed', () => {
    if (mainWindow === win) mainWindow = null
  })
  // Keep the document's title out of the window title bar: it's the app's name.
  win.on('page-title-updated', (e) => e.preventDefault())

  const wc = win.webContents
  wc.setWindowOpenHandler(({ url }) => {
    if (v.isExternalHttp(url)) void shell.openExternal(url)
    return { action: 'deny' }
  })
  wc.on('will-navigate', (e, url) => {
    if (isOwnPage(url)) return
    e.preventDefault()
    if (v.isExternalHttp(url)) void shell.openExternal(url)
  })
  wc.on('will-redirect', (e, url) => {
    if (!isOwnPage(url)) e.preventDefault()
  })
  wc.on('will-attach-webview', (e) => e.preventDefault())

  await win.loadURL(startUrl)
}

function isOwnPage(url: string): boolean {
  return originOf(url) === pageOrigin
}

// ---------------------------------------------------------------- session

function guardSession() {
  const ses = session.defaultSession
  // The renderer needs no web notification permission; native notifications are created in main.
  ses.setPermissionRequestHandler((_wc, permission, callback) => {
    callback(permission === 'clipboard-sanitized-write' || permission === 'fullscreen')
  })
  // Servers are people's own URLs and rarely list the app's origin for CORS: complete it for
  // our window only (see corsPatch).
  ses.webRequest.onHeadersReceived({ urls: ['http://*/*', 'https://*/*'] }, (details, callback) => {
    const fromApp = mainWindow !== null && details.webContentsId === mainWindow.webContents.id
    const resource = details.resourceType
    if (!fromApp || isOwnPage(details.url) || resource === 'mainFrame' || resource === 'subFrame') {
      callback({})
      return
    }
    const patch = corsPatch(details.method, details.statusCode, details.responseHeaders ?? {}, pageOrigin)
    callback(patch ? { responseHeaders: patch.headers, statusLine: patch.statusLine } : {})
  })
}

// ---------------------------------------------------------------- IPC

/** Only our own page may call the bridge. */
function fromOwnPage(e: IpcMainInvokeEvent): void {
  const url = e.senderFrame?.url
  if (!url || !isOwnPage(url)) throw new Error('Refused: the bridge is only for the app window')
}

function handle(channel: string, fn: (...args: unknown[]) => unknown) {
  ipcMain.handle(channel, (e, ...args) => {
    fromOwnPage(e)
    return fn(...args)
  })
}

function registerIpc() {
  handle(IPC.serversGet, () => store.getServers())
  handle(IPC.serversSet, (list) => store.setServers(v.serverList(list)))
  handle(IPC.tokensGet, (id) => store.getTokens(v.serverId(id)))
  handle(IPC.tokensSet, (id, tokens) => store.setTokens(v.serverId(id), v.tokenSet(tokens)))
  handle(IPC.tokensClear, (id) => store.clearTokens(v.serverId(id)))
  handle(IPC.authSignIn, async (opts) => {
    const tokens = await oidc.signIn(v.signInOptions(opts), { openExternal: (url) => shell.openExternal(url) })
    // Bring the app back once the browser hands over.
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore()
      mainWindow.focus()
      if (process.platform === 'darwin') app.focus({ steal: true })
    }
    return tokens
  })
  handle(IPC.authRefresh, (opts) => oidc.refresh(v.refreshOptions(opts)))
  handle(IPC.notificationsShow, (input) => {
    const content = v.notification(input)
    return showNativeNotification(content)
  })
  handle(IPC.openExternal, (url) => shell.openExternal(v.externalUrl(url)))
}

function showNativeNotification(content: NotificationRequest): boolean {
  if (!Notification.isSupported()) return false
  const notification = new Notification({ ...content, icon: notificationIconPath() })
  notification.on('failed', (_event, error) => {
    console.error(`Desktop notification failed: ${error}`)
  })
  notification.on('click', () => {
    void focusMainWindow().catch((err: unknown) => console.error(err))
  })
  notification.show()
  return true
}

async function focusMainWindow(): Promise<void> {
  if (!mainWindow || mainWindow.isDestroyed()) await createWindow()
  const win = mainWindow
  if (!win || win.isDestroyed()) return
  if (win.isMinimized()) win.restore()
  win.show()
  win.focus()
  if (process.platform === 'darwin') app.focus({ steal: true })
}

// ---------------------------------------------------------------- menu

function buildMenu() {
  const mac = process.platform === 'darwin'
  const view: MenuItemConstructorOptions[] = [
    ...(isDev
      ? ([{ role: 'reload' }, { role: 'forceReload' }, { role: 'toggleDevTools' }, { type: 'separator' }] as const)
      : []),
    { role: 'resetZoom' },
    { role: 'zoomIn' },
    { role: 'zoomOut' },
    { type: 'separator' },
    { role: 'togglefullscreen' },
  ]
  const template: MenuItemConstructorOptions[] = [
    ...(mac
      ? [
          {
            label: 'Stedra',
            submenu: [
              { role: 'about' },
              { type: 'separator' },
              { role: 'services' },
              { type: 'separator' },
              { role: 'hide' },
              { role: 'hideOthers' },
              { role: 'unhide' },
              { type: 'separator' },
              { role: 'quit' },
            ],
          } satisfies MenuItemConstructorOptions,
        ]
      : [{ label: 'File', submenu: [{ role: 'quit' }] } satisfies MenuItemConstructorOptions]),
    { role: 'editMenu' },
    { label: 'View', submenu: view },
    { role: 'windowMenu' },
  ]
  Menu.setApplicationMenu(Menu.buildFromTemplate(template))
  app.setAboutPanelOptions({ applicationName: 'Stedra', applicationVersion: app.getVersion() })
}
