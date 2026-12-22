import { describe, expect, it } from 'vitest'
import { authorizeUrl, parseJwt, toTokenSet } from '../oidc'
import { base64url, challengeFor, createPkce, createVerifier } from '../pkce'

describe('PKCE', () => {
  it('computes the S256 challenge as base64url(SHA-256(verifier)) (RFC 7636 appendix B)', async () => {
    await expect(challengeFor('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk')).resolves.toBe(
      'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
    )
  })

  it('makes URL-safe verifiers of 43 characters, different each time', () => {
    const a = createVerifier()
    expect(a).toMatch(/^[A-Za-z0-9_-]{43}$/)
    expect(createVerifier()).not.toBe(a)
  })

  it('base64url has no padding or +/', () => {
    expect(base64url(new Uint8Array([251, 255, 254]))).toBe('-__-')
  })

  it('builds the authorize URL with the challenge, state and scopes', async () => {
    const p = await createPkce()
    const url = new URL(
      authorizeUrl(
        { issuer: 'https://dex.test', authorization_endpoint: 'https://dex.test/auth', token_endpoint: 'https://dex.test/token' },
        { clientId: 'stedra-web', redirectUri: 'http://localhost:5173/callback', challenge: p.challenge, state: p.state },
      ),
    )
    expect(Object.fromEntries(url.searchParams)).toEqual({
      response_type: 'code',
      client_id: 'stedra-web',
      redirect_uri: 'http://localhost:5173/callback',
      scope: 'openid profile email groups offline_access',
      state: p.state,
      code_challenge: p.challenge,
      code_challenge_method: 'S256',
    })
  })

  it("reads the id token's exp without verifying it", () => {
    const payload = base64url(new TextEncoder().encode(JSON.stringify({ sub: 'a', exp: 2_000_000_000, name: 'Ana' })))
    const token = `e30.${payload}.sig`
    expect(parseJwt(token)).toMatchObject({ sub: 'a', name: 'Ana' })
    expect(toTokenSet(token, 'r1').expiresAt).toBe(2_000_000_000_000)
    expect(parseJwt('not-a-jwt')).toBeNull()
  })
})
