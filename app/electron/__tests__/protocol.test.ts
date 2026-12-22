// @vitest-environment node
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { beforeAll, describe, expect, it } from 'vitest'
import { CSP, corsPatch, mimeFor, originOf, resolveAppPath, serveApp } from '../protocol'

let root: string
beforeAll(() => {
  root = mkdtempSync(path.join(os.tmpdir(), 'stedra-dist-'))
  mkdirSync(path.join(root, 'assets'))
  writeFileSync(path.join(root, 'index.html'), '<!doctype html><div id="root"></div>')
  writeFileSync(path.join(root, 'assets', 'app-1.js'), 'console.log(1)')
  writeFileSync(path.join(root, 'assets', 'font.woff2'), 'x')
  writeFileSync(path.join(path.dirname(root), 'secret.txt'), 'no')
})

describe('resolveAppPath', () => {
  it('serves index.html at the root and real files as themselves', async () => {
    expect(await resolveAppPath(root, '/')).toEqual({ kind: 'file', file: path.join(root, 'index.html') })
    expect(await resolveAppPath(root, '/assets/app-1.js')).toEqual({
      kind: 'file',
      file: path.join(root, 'assets', 'app-1.js'),
    })
  })

  it('falls back to index.html for client routes', async () => {
    for (const route of ['/p/billing-engine-v2', '/p/billing-engine-v2/items/12', '/settings/server']) {
      expect(await resolveAppPath(root, route)).toEqual({ kind: 'fallback', file: path.join(root, 'index.html') })
    }
  })

  it('404s a missing asset rather than handing back HTML', async () => {
    expect(await resolveAppPath(root, '/assets/missing-abc.js')).toEqual({ kind: 'not-found' })
  })

  it('refuses traversal outside the root, encoded or not', async () => {
    for (const p of [
      '/../secret.txt',
      '/assets/../../secret.txt',
      '/%2e%2e/secret.txt',
      '/%2e%2e%2fsecret.txt',
      '/..%5csecret.txt',
      '/assets/%00.js',
      '/%E0%A4%A',
    ]) {
      expect(await resolveAppPath(root, p), p).toEqual({ kind: 'not-found' })
    }
  })
})

describe('serveApp', () => {
  it('answers with the MIME type and CSP', async () => {
    const res = await serveApp(root, 'app://stedra/assets/app-1.js')
    expect(res.status).toBe(200)
    expect(res.headers.get('content-type')).toBe('text/javascript; charset=utf-8')
    expect(res.headers.get('content-security-policy')).toBe(CSP)
    expect(await res.text()).toBe('console.log(1)')
  })

  it('serves index.html on a deep route', async () => {
    const res = await serveApp(root, 'app://stedra/p/billing-engine-v2?tab=runs')
    expect(res.status).toBe(200)
    expect(res.headers.get('content-type')).toContain('text/html')
    expect(await res.text()).toContain('id="root"')
  })

  it('404s other hosts and traversal', async () => {
    expect((await serveApp(root, 'app://other/index.html')).status).toBe(404)
    expect((await serveApp(root, 'app://stedra/%2e%2e/secret.txt')).status).toBe(404)
  })
})

describe('mimeFor and CSP', () => {
  it('knows fonts and wasm', () => {
    expect(mimeFor('a.woff2')).toBe('font/woff2')
    expect(mimeFor('a.WASM')).toBe('application/wasm')
    expect(mimeFor('a.unknown')).toBe('application/octet-stream')
  })

  it('keeps scripts to the bundle and connections open', () => {
    expect(CSP).toContain("script-src 'self'")
    expect(CSP).not.toMatch(/script-src[^;]*unsafe/)
    expect(CSP).toContain("worker-src 'self' blob:")
    expect(CSP).toMatch(/connect-src \*/)
  })
})

describe('corsPatch', () => {
  it('leaves a response the server already allowed alone', () => {
    expect(corsPatch('GET', 200, { 'access-control-allow-origin': ['app://stedra'] }, 'app://stedra')).toBeNull()
  })

  it('adds the allow origin to a plain response', () => {
    const p = corsPatch('GET', 200, { 'content-type': ['application/json'] }, 'app://stedra')
    expect(p?.headers['Access-Control-Allow-Origin']).toEqual(['app://stedra'])
    expect(p?.statusLine).toBeUndefined()
  })

  it('turns a refused preflight into a 204 that allows Authorization', () => {
    const p = corsPatch('OPTIONS', 400, { 'content-type': 'text/plain' }, 'app://stedra')
    expect(p?.statusLine).toBe('HTTP/1.1 204 No Content')
    expect(p?.headers['Access-Control-Allow-Headers']?.[0]).toContain('Authorization')
  })
})

describe('originOf', () => {
  it('gives app:// a real origin (Node URL says "null")', () => {
    expect(originOf('app://stedra/p/x?y=1')).toBe('app://stedra')
    expect(originOf('http://localhost:5173/a')).toBe('http://localhost:5173')
    expect(originOf('app://stedra.evil/')).toBe('app://stedra.evil')
    expect(originOf('about:blank')).toBeNull()
    expect(originOf('not a url')).toBeNull()
  })
})
