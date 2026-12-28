const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

function isLoopbackIpv4(hostname: string): boolean {
  const octets = hostname.split('.')
  return (
    octets.length === 4 &&
    octets[0] === '127' &&
    octets.every((octet) => /^\d{1,3}$/.test(octet) && Number(octet) <= 255)
  )
}

export function validateHostedUiUrl(input: string, allowLoopbackHttp: boolean): string {
  const trimmed = input.trim()
  if (!trimmed) throw new Error('Enter the hosted Stedra web app URL')

  let url: URL
  try {
    url = new URL(trimmed)
  } catch {
    throw new Error('Enter a valid URL, including https://')
  }

  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error('Use an https:// URL')
  }
  if (url.username || url.password) {
    throw new Error('Do not include a username or password in the URL')
  }

  const hostname = url.hostname.toLowerCase()
  const isLoopback = LOOPBACK_HOSTS.has(hostname) || isLoopbackIpv4(hostname)
  if (url.protocol === 'http:' && !(allowLoopbackHttp && isLoopback)) {
    throw new Error('Use https:// for hosted Stedra web apps')
  }

  url.search = ''
  url.hash = ''
  url.pathname = url.pathname.replace(/\/+$/, '')
  return url.toString().replace(/\/$/, '')
}
