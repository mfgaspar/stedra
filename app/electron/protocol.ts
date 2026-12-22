/*
 * The `app://stedra/` protocol: serves the Vite build (dist/) with an SPA fallback, MIME types
 * and the CSP. Pure Node (no Electron imports) so it can be unit-tested.
 */
import { promises as fs } from 'node:fs'
import path from 'node:path'

export const APP_SCHEME = 'app'
export const APP_HOST = 'stedra'
export const APP_ORIGIN = `${APP_SCHEME}://${APP_HOST}`

/**
 * Servers are URLs people choose (http or https, any host), so connect-src is open; everything
 * the page itself loads comes from the bundle.
 */
export const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "worker-src 'self' blob:",
  'connect-src * http: https: ws: wss:',
  "object-src 'none'",
  "base-uri 'self'",
  "frame-ancestors 'none'",
].join('; ')

/**
 * scheme://host[:port] of a URL. Node's URL gives app:// an opaque "null" origin (it isn't a
 * special scheme there), so origins are compared with this instead of `url.origin`.
 */
export function originOf(url: string): string | null {
  try {
    const u = new URL(url)
    return u.host ? `${u.protocol}//${u.host}` : null
  } catch {
    return null
  }
}

const MIME: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.otf': 'font/otf',
  '.wasm': 'application/wasm',
  '.txt': 'text/plain; charset=utf-8',
}

export function mimeFor(file: string): string {
  return MIME[path.extname(file).toLowerCase()] ?? 'application/octet-stream'
}

export type Resolved =
  | { kind: 'file'; file: string }
  /** Unknown route (no extension): serve index.html so the router handles it. */
  | { kind: 'fallback'; file: string }
  | { kind: 'not-found' }

/**
 * Map a request pathname to a file under `root`. Decodes percent-escapes, refuses anything that
 * lands outside `root` (traversal, absolute paths, NUL), and falls back to index.html for
 * extension-less paths (client-side routes) that don't exist.
 */
export async function resolveAppPath(
  root: string,
  pathname: string,
  exists: (file: string) => Promise<boolean> = isFile,
): Promise<Resolved> {
  const base = path.resolve(root)
  const index = path.join(base, 'index.html')
  let decoded: string
  try {
    decoded = decodeURIComponent(pathname)
  } catch {
    return { kind: 'not-found' }
  }
  if (decoded.includes('\0') || decoded.includes('\\')) return { kind: 'not-found' }
  const rel = decoded.replace(/^\/+/, '')
  if (rel === '') return { kind: 'file', file: index }
  const file = path.resolve(base, rel)
  if (file !== base && !file.startsWith(base + path.sep)) return { kind: 'not-found' }
  if (await exists(file)) return { kind: 'file', file }
  // A missing asset (has an extension, e.g. /assets/x.js) is a real 404; a route is not.
  if (path.extname(rel) === '') return { kind: 'fallback', file: index }
  return { kind: 'not-found' }
}

async function isFile(file: string): Promise<boolean> {
  try {
    return (await fs.stat(file)).isFile()
  } catch {
    return false
  }
}

/** Answer one `app://stedra/...` request from `root`. */
export async function serveApp(root: string, requestUrl: string): Promise<Response> {
  const url = new URL(requestUrl)
  if (url.host !== APP_HOST) return new Response('Not found', { status: 404 })
  const resolved = await resolveAppPath(root, url.pathname)
  if (resolved.kind === 'not-found') {
    return new Response('Not found', { status: 404, headers: { 'Content-Type': 'text/plain' } })
  }
  const body = await fs.readFile(resolved.file)
  const headers: Record<string, string> = {
    'Content-Type': mimeFor(resolved.file),
    'Content-Security-Policy': CSP,
    'X-Content-Type-Options': 'nosniff',
    // Hashed assets never change; the page itself always comes fresh.
    'Cache-Control': resolved.file.endsWith('index.html') ? 'no-cache' : 'public, max-age=31536000, immutable',
  }
  return new Response(new Uint8Array(body), { status: 200, headers })
}

/**
 * The servers people add rarely list the desktop app's origin in their CORS settings (it isn't
 * a web origin), so the main process completes CORS for the app's own window: it adds the
 * allow headers a server left out and answers a refused preflight. The renderer is our own
 * bundle under a strict script-src, so this is no wider than a native client's reach.
 */
export function corsPatch(
  method: string,
  statusCode: number,
  headers: Record<string, string[] | string>,
  origin: string,
): { headers: Record<string, string[]>; statusLine?: string } | null {
  const out: Record<string, string[]> = {}
  for (const [k, v] of Object.entries(headers)) out[k] = Array.isArray(v) ? v : [v]
  const lower = Object.keys(out).map((k) => k.toLowerCase())
  if (lower.includes('access-control-allow-origin')) return null
  const drop = (name: string) => {
    for (const k of Object.keys(out)) if (k.toLowerCase() === name) delete out[k]
  }
  drop('access-control-allow-credentials')
  out['Access-Control-Allow-Origin'] = [origin]
  out['Access-Control-Expose-Headers'] = ['*']
  const preflight = method.toUpperCase() === 'OPTIONS'
  if (!preflight) return { headers: out }
  out['Access-Control-Allow-Methods'] = ['GET, POST, PUT, PATCH, DELETE, OPTIONS']
  out['Access-Control-Allow-Headers'] = ['Authorization, Content-Type, Accept, Last-Event-ID, *']
  out['Access-Control-Max-Age'] = ['600']
  const ok = statusCode >= 200 && statusCode < 300
  return ok ? { headers: out } : { headers: out, statusLine: 'HTTP/1.1 204 No Content' }
}
