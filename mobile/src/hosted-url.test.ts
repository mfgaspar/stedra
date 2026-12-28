import { describe, expect, it } from 'vitest'
import { validateHostedUiUrl } from './hosted-url'

describe('validateHostedUiUrl', () => {
  it('trims whitespace and removes query, fragment, and trailing slashes', () => {
    expect(validateHostedUiUrl('  https://stedra.example/app/?mode=1#home  ', false)).toBe(
      'https://stedra.example/app',
    )
  })

  it('requires a URL with an HTTP or HTTPS scheme', () => {
    expect(() => validateHostedUiUrl('', true)).toThrow('Enter the hosted Stedra web app URL')
    expect(() => validateHostedUiUrl('stedra.example', false)).toThrow('Enter a valid URL')
    expect(() => validateHostedUiUrl('file:///tmp/index.html', true)).toThrow('Use an https:// URL')
  })

  it('rejects credentials and non-loopback HTTP', () => {
    expect(() => validateHostedUiUrl('https://user:pass@stedra.example', false)).toThrow(
      'Do not include a username or password',
    )
    expect(() => validateHostedUiUrl('http://stedra.example', true)).toThrow('Use https://')
    expect(() => validateHostedUiUrl('http://127.0.0.1', false)).toThrow('Use https://')
    expect(() => validateHostedUiUrl('http://127.evil.com', true)).toThrow('Use https://')
  })

  it.each(['localhost', '127.0.0.1', '[::1]'])('allows development HTTP for loopback host %s only', (host) => {
    expect(validateHostedUiUrl(`http://${host}:5173/`, true)).toBe(`http://${host}:5173`)
  })

  it('allows valid addresses within the IPv4 loopback range in development', () => {
    expect(validateHostedUiUrl('http://127.255.255.255:5173', true)).toBe('http://127.255.255.255:5173')
  })
})
