// @vitest-environment node
import { describe, expect, it } from 'vitest'
import * as v from '../validate'

const server = {
  id: 's1',
  url: 'http://127.0.0.1:8765',
  name: 'Stedra demo',
  version: '0.1.0',
  auth: { enabled: true, issuer: 'http://127.0.0.1:5556/dex', client_id: 'compose-desktop' },
}

describe('IPC argument checks', () => {
  it('accepts a server list and strips unknown fields', () => {
    expect(v.serverList([{ ...server, extra: 1 }])).toEqual([server])
  })

  it('rejects bad servers', () => {
    expect(() => v.serverList('nope')).toThrow(v.InvalidArgument)
    expect(() => v.serverList([{ ...server, url: 'file:///etc/passwd' }])).toThrow(v.InvalidArgument)
    expect(() => v.serverList([{ ...server, auth: { enabled: 'yes' } }])).toThrow(v.InvalidArgument)
    expect(() => v.serverList([{ ...server, id: '' }])).toThrow(v.InvalidArgument)
  })

  it('checks tokens', () => {
    expect(v.tokenSet({ idToken: 'a.b.c', expiresAt: 5 })).toEqual({ idToken: 'a.b.c', refreshToken: null, expiresAt: 5 })
    expect(v.tokenSet({ idToken: 'a.b.c', refreshToken: 'r', expiresAt: 5 }).refreshToken).toBe('r')
    expect(() => v.tokenSet({ idToken: '', expiresAt: 5 })).toThrow(v.InvalidArgument)
    expect(() => v.tokenSet({ idToken: 'x', expiresAt: '5' })).toThrow(v.InvalidArgument)
    expect(() => v.tokenSet({ idToken: 'x', expiresAt: Infinity })).toThrow(v.InvalidArgument)
  })

  it('checks server ids', () => {
    expect(v.serverId('abc')).toBe('abc')
    expect(() => v.serverId(3)).toThrow(v.InvalidArgument)
    expect(() => v.serverId('')).toThrow(v.InvalidArgument)
  })

  it('checks sign-in and refresh options', () => {
    const opts = { issuer: 'https://dex.example/dex', clientId: 'compose-desktop', scopes: ['openid', 'email'] }
    expect(v.signInOptions(opts)).toEqual(opts)
    expect(() => v.signInOptions({ ...opts, issuer: 'javascript:alert(1)' })).toThrow(v.InvalidArgument)
    expect(() => v.signInOptions({ ...opts, scopes: ['openid email'] })).toThrow(v.InvalidArgument)
    expect(() => v.signInOptions({ ...opts, clientId: 1 })).toThrow(v.InvalidArgument)
    expect(v.refreshOptions({ issuer: opts.issuer, clientId: 'c', refreshToken: 'r' }).refreshToken).toBe('r')
    expect(() => v.refreshOptions({ issuer: opts.issuer, clientId: 'c', refreshToken: '' })).toThrow(v.InvalidArgument)
  })

  it('only lets http and https links out', () => {
    expect(v.externalUrl('https://example.com/a?b=1')).toBe('https://example.com/a?b=1')
    expect(v.externalUrl('http://localhost:3000')).toBe('http://localhost:3000/')
    for (const bad of ['file:///etc/passwd', 'javascript:alert(1)', 'smb://host/share', 'app://compose/', '', 42, null]) {
      expect(() => v.externalUrl(bad), String(bad)).toThrow(v.InvalidArgument)
    }
  })

  it('validates notification text', () => {
    const notification = { title: 'Action needed', body: 'BILL-142: Review the plan' }
    expect(v.notification(notification)).toEqual(notification)
    expect(() => v.notification({ ...notification, title: '' })).toThrow(v.InvalidArgument)
    expect(() => v.notification({ ...notification, body: 42 })).toThrow(v.InvalidArgument)
    expect(() => v.notification({ ...notification, title: 'x'.repeat(501) })).toThrow(v.InvalidArgument)
    expect(() => v.notification({ ...notification, body: 'x'.repeat(2001) })).toThrow(v.InvalidArgument)
  })
})
