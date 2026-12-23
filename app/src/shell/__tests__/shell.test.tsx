/// <reference types="node" />

import { readFileSync } from 'node:fs'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { demoServer, renderApp } from '@/test/render'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { parseRange } from '../dateRange'

/** `width` in px: answers the app's max-width queries the way a browser that wide would. */
function mockViewport(mobile: boolean, width = mobile ? 390 : 1440) {
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: (() => {
          const max = /max-width:\s*(\d+)px/.exec(query)
          return max ? width <= Number(max[1]) : false
        })(),
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  )
}

function relativeLuminance([red, green, blue]: [number, number, number]) {
  const linear = (channel: number) => {
    const value = channel / 255
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)
}

function contrastRatio(first: [number, number, number], second: [number, number, number]) {
  const [lighter, darker] = [relativeLuminance(first), relativeLuminance(second)].sort((a, b) => b - a)
  return (lighter + 0.05) / (darker + 0.05)
}

function svgFills(path: string) {
  const svg = readFileSync(new URL(path, import.meta.url), 'utf8')
  return [...svg.matchAll(/fill:rgb\((\d+),(\d+),(\d+)\)/g)].map(([, red, green, blue]) => [
    Number(red),
    Number(green),
    Number(blue),
  ] as [number, number, number])
}

afterEach(() => vi.restoreAllMocks())

describe('AppShell (desktop)', () => {
  it('keeps the inverse wordmark legible while preserving its brand accent', () => {
    const originalFills = svgFills('../../../public/name-logo.svg')
    const inverseFills = svgFills('../../../public/name-logo-dark.svg')
    const accent = (fill: [number, number, number]) => fill[0] === 198 && fill[1] === 59 && fill[2] === 26
    const inkFills = inverseFills.filter((fill) => !accent(fill))

    expect(inverseFills.filter(accent)).toEqual(originalFills.filter(accent))
    expect(inkFills.length).toBeGreaterThan(0)
    expect(inkFills.every((fill) => contrastRatio(fill, [16, 24, 32]) >= 3)).toBe(true)
  })

  it('shows the Documentation guide and an active link that keeps the date range', async () => {
    mockViewport(false, 1440)
    renderApp(null, { route: '/documentation?since=30d' })
    const docs = await screen.findByRole('link', { name: 'Documentation' })
    expect(docs).toHaveAttribute('href', '/documentation?since=30d')
    expect(docs).toHaveAttribute('aria-current', 'page')
    expect(await screen.findByRole('heading', { level: 1, name: 'Documentation' })).toBeInTheDocument()
    const topics = screen.getByRole('navigation', { name: 'Documentation topics' })
    expect(within(topics).getByRole('link', { name: /Getting started/ })).toHaveAttribute('aria-current', 'page')
    expect(within(topics).getByRole('link', { name: /Intention & Foundation/ })).toBeInTheDocument()
    expect(within(topics).getByRole('link', { name: /Troubleshooting and current limits/ })).toBeInTheDocument()
  })

  it('shows Needs your attention, Documentation, Audit and Manage in order, and no total spend', async () => {
    mockViewport(false, 1440)
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2' })
    expect(await screen.findByRole('button', { name: 'Server: Stedra demo' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Project: billing-engine-v2' })).toBeInTheDocument()
    expect(screen.queryByTestId('total-spend')).not.toBeInTheDocument()
    const wordmark = screen.getByRole('link', { name: 'Stedra' })
    expect(wordmark).toHaveAttribute('href', '/')
    expect(within(wordmark).queryByText('CB')).not.toBeInTheDocument()
    expect(wordmark.querySelector('img[src="/name-logo.svg"]')).not.toBeNull()
    expect(within(wordmark).queryByText('Stedra')).not.toBeInTheDocument()
    expect(within(wordmark).getByText('Automate')).toBeInTheDocument()
    const main = screen.getByRole('navigation', { name: 'Main' })
    const advisory = within(main).getByRole('button', { name: /^Needs your attention/ })
    const documentation = within(main).getByRole('link', { name: 'Documentation' })
    const audit = within(main).getByRole('link', { name: 'Audit' })
    const advanced = within(main).getByRole('button', { name: 'Manage' })
    expect(advisory.compareDocumentPosition(documentation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(documentation.compareDocumentPosition(audit) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(audit.compareDocumentPosition(advanced) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(documentation).toHaveAttribute('href', '/documentation')
    expect(screen.queryByRole('link', { name: 'Workflows' })).not.toBeInTheDocument()
    expect(await screen.findByRole('link', { name: /New Feature \/ Bug/ })).toHaveAttribute('href', '/p/billing-engine-v2/new')
    expect(advisory).toBeInTheDocument()
    // The dashboard rendered inside the shell.
    expect(await screen.findByRole('heading', { level: 1, name: 'billing-engine-v2' })).toBeInTheDocument()
    await user.click(advanced)
    const menu = await screen.findByRole('menu')
    expect(within(menu).getAllByRole('menuitem').map((i) => i.textContent)).toEqual([
      'Workflows',
      'Project settings',
      'Server settings',
    ])
    await user.click(within(menu).getByRole('menuitem', { name: 'Workflows' }))
    // The workflows are the server's, not the project's.
    await waitFor(() => expect(router.state.location.pathname).toBe('/workflows'))
  })

  it('keeps the configuration options in Manage on the Projects list', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/' })
    await user.click(await screen.findByRole('button', { name: 'Manage' }))
    const menu = await screen.findByRole('menu')
    expect(within(menu).getAllByRole('menuitem').map((i) => i.textContent)).toEqual([
      'Workflows',
      'Project settings',
      'Server settings',
    ])
    // Project settings opens a submenu of the server's projects (keyboard: jsdom has no pointer hover).
    within(menu).getByRole('menuitem', { name: 'Project settings' }).focus()
    await user.keyboard('{ArrowRight}')
    await waitFor(() => expect(screen.getAllByRole('menu')).toHaveLength(2))
    const projects = screen.getAllByRole('menu')[1]
    expect(within(projects).getAllByRole('menuitem').map((i) => i.textContent)).toEqual([
      'billing-engine-v2',
      'payments-api',
    ])
    within(projects).getByRole('menuitem', { name: 'payments-api' }).focus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(router.state.location.pathname).toBe('/p/payments-api/settings'))
  })

  it('sends older /p/<repo>/workflows links to the server workflows', async () => {
    const { router } = renderApp(null, { route: '/p/billing-engine-v2/workflows?since=30d' })
    await waitFor(() => expect(router.state.location.pathname).toBe('/workflows'))
    expect(router.state.location.search).toBe('?since=30d')
  })

  it('lists both projects with their Action needed counts and switches project', async () => {
    const actionable = fixtures.workItems.find((item) => item.key === 'CB-7')!
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json([actionable])))
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2/settings?since=30d' })
    await user.click(await screen.findByRole('button', { name: 'Project: billing-engine-v2' }))
    const menu = await screen.findByRole('menu')
    const items = within(menu).getAllByRole('menuitemradio')
    expect(items.map((i) => i.textContent)).toEqual([
      expect.stringContaining('billing-engine-v2'),
      expect.stringContaining('payments-api'),
    ])
    await waitFor(() => expect(within(items[0]).getByText('1')).toHaveTextContent('1 action needed'))
    expect(within(menu).getByRole('menuitem', { name: /New project/ })).toBeInTheDocument()
    await user.click(items[1])
    // Keeps the section and the date range.
    await waitFor(() => expect(router.state.location.pathname).toBe('/p/payments-api/settings'))
    expect(router.state.location.search).toBe('?since=30d')
  })

  it('switches the date range in the URL', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2' })
    await user.click(await screen.findByRole('combobox', { name: 'Date range' }))
    await user.click(await screen.findByRole('option', { name: 'Last 30 days' }))
    await waitFor(() => expect(router.state.location.search).toBe('?since=30d'))
    expect(screen.getByRole('combobox', { name: 'Date range' })).toHaveTextContent('Last 30 days')
  })

  it('selects All time and sends the explicit all-time dashboard query', async () => {
    let requestedAllTime: string | null = null
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/dashboard`, ({ request }) => {
        requestedAllTime = new URL(request.url).searchParams.get('all_time')
        return HttpResponse.json(fixtures.repoDashboard)
      }),
    )
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2' })
    await user.click(await screen.findByRole('combobox', { name: 'Date range' }))
    await user.click(await screen.findByRole('option', { name: 'All time' }))
    await waitFor(() => expect(router.state.location.search).toBe('?since=all'))
    await waitFor(() => expect(requestedAllTime).toBe('true'))
    expect(screen.getByRole('combobox', { name: 'Date range' })).toHaveTextContent('All time')
  })

  it('shows the person menu: name, Admin, sign-in off', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: '/p/billing-engine-v2' })
    await user.click(await screen.findByRole('button', { name: 'Account: local' }))
    const menu = await screen.findByRole('menu')
    expect(within(menu).getByText('Admin')).toBeInTheDocument()
    expect(within(menu).getByRole('menuitem', { name: /Sign-in is off/ })).toHaveAttribute('aria-disabled', 'true')
  })

  it('changes and persists the appearance from the desktop account menu', async () => {
    mockViewport(false)
    localStorage.removeItem('stedra.theme.preference')
    const user = userEvent.setup()
    renderApp(null, { route: '/p/billing-engine-v2' })
    await screen.findByRole('button', { name: 'Account: local' })
    const wordmark = screen.getByRole('link', { name: 'Stedra' })
    expect(wordmark.querySelector('img')).toHaveAttribute('src', '/name-logo.svg')

    await user.click(await screen.findByRole('button', { name: 'Account: local' }))
    const menu = await screen.findByRole('menu')
    expect(within(menu).getByRole('menuitemradio', { name: 'Light' })).toHaveAttribute('aria-checked', 'true')
    await user.click(within(menu).getByRole('menuitemradio', { name: 'Dark' }))

    expect(document.documentElement).toHaveAttribute('data-theme', 'dark')
    expect(localStorage.getItem('stedra.theme.preference')).toBe('dark')
    expect(wordmark.querySelector('img')).toHaveAttribute('src', '/name-logo-dark.svg')

    await user.click(await screen.findByRole('button', { name: 'Account: local' }))
    await user.click(await screen.findByRole('menuitemradio', { name: 'Light' }))
    expect(wordmark.querySelector('img')).toHaveAttribute('src', '/name-logo.svg')
  })

  it('forgets the old person on sign-out and on a sign-in as someone else', async () => {
    const auth = { enabled: true, issuer: 'https://dex.test', client_id: 'stedra-desktop' }
    const jwt = (sub: string) =>
      `h.${btoa(JSON.stringify({ sub, exp: Math.floor(Date.now() / 1000) + 3600 })).replace(/=+$/, '')}.s`
    let me = fixtures.me
    server.use(
      http.get(`${DEMO_URL}/server`, () => HttpResponse.json({ ...fixtures.server, auth })),
      http.get(`${DEMO_URL}/me`, () => HttpResponse.json(me)),
    )
    const user = userEvent.setup()
    const { store } = renderApp(null, {
      route: '/p/billing-engine-v2',
      servers: [{ ...demoServer, auth }],
      tokens: { [demoServer.id]: { idToken: jwt('local'), refreshToken: null, expiresAt: Date.now() + 3_600_000 } },
    })
    await user.click(await screen.findByRole('button', { name: 'Account: local' }))
    await user.click(within(await screen.findByRole('menu')).getByRole('menuitem', { name: /Sign out/ }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Account: …' })).toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Account: …' }))
    expect(within(await screen.findByRole('menu')).queryByText('local')).not.toBeInTheDocument()
    await user.keyboard('{Escape}')

    // Someone else signs in: their /me, never the old one's.
    me = { ...fixtures.me, name: 'Bea Costa', email: 'bea@example.com', admin: false }
    await act(() => store.setTokens(demoServer.id, { idToken: jwt('bea'), refreshToken: null, expiresAt: Date.now() + 3_600_000 }))
    expect(await screen.findByRole('button', { name: 'Account: Bea Costa' })).toBeInTheDocument()
  })

  it('opens on the project list and goes into a project from it', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Projects' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Project: all projects' })).toBeInTheDocument()
    const list = screen.getByRole('list', { name: 'Projects' })
    expect(within(list).getAllByRole('article').map((a) => a.getAttribute('aria-label'))).toEqual([
      'billing-engine-v2',
      'payments-api',
    ])
    // A project screen is project-scoped: no New Feature / Bug on the list.
    expect(screen.queryByRole('link', { name: /New Feature \/ Bug/ })).not.toBeInTheDocument()
    await user.click(within(list).getByRole('link', { name: 'Open payments-api' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/p/payments-api'))
    // The breadcrumb leads back to the list.
    await user.click(within(await screen.findByRole('navigation', { name: 'Breadcrumb' })).getByRole('link', { name: 'Projects' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })

  it('goes to the project list from the project switcher', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2' })
    await user.click(await screen.findByRole('button', { name: 'Project: billing-engine-v2' }))
    await user.click(within(await screen.findByRole('menu')).getByRole('menuitem', { name: /All projects/ }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })

  it('sends people without a server to /connect', async () => {
    const { router } = renderApp(null, { route: '/p/billing-engine-v2', servers: [] })
    await waitFor(() => expect(router.state.location.pathname).toBe('/connect'))
  })
})

describe('AppShell (narrow desktop, under 1200 px)', () => {
  it('folds Documentation into More after Needs your attention and shortens the New button', async () => {
    mockViewport(false, 900)
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2?since=30d' })
    const newItem = await screen.findByRole('link', { name: 'New Feature / Bug' })
    expect(newItem).toHaveTextContent(/^\s*New\s*$/)
    expect(newItem).toHaveAttribute('href', '/p/billing-engine-v2/new?since=30d')
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Workflows' })).not.toBeInTheDocument()
    const wordmark = screen.getByRole('link', { name: 'Stedra' })
    expect(wordmark).toBeInTheDocument()
    expect(within(wordmark).queryByText('CB')).not.toBeInTheDocument()
    expect(wordmark.querySelector('img[src="/name-logo.svg"]')).not.toBeNull()
    expect(within(wordmark).queryByText('Stedra')).not.toBeInTheDocument()

    const advisory = screen.getByRole('button', { name: /^Needs your attention/ })
    const more = screen.getByRole('button', { name: 'More' })
    expect(advisory.compareDocumentPosition(more) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    await user.click(more)
    const menu = await screen.findByRole('menu')
    expect(within(menu).getAllByRole('menuitem').map((i) => i.textContent)).toEqual([
      'Documentation',
      'Audit',
      'Workflows',
      'Project settings',
      'Server settings',
    ])
    await user.click(within(menu).getByRole('menuitem', { name: 'Audit' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/audit'))
    expect(router.state.location.search).toBe('?since=30d')
  })

  it('opens Documentation from More and preserves the date range', async () => {
    mockViewport(false, 1024)
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2?since=30d' })
    await user.click(await screen.findByRole('button', { name: 'More' }))
    const menu = await screen.findByRole('menu')
    await user.click(within(menu).getByRole('menuitem', { name: 'Documentation' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/documentation'))
    expect(router.state.location.search).toBe('?since=30d')
    expect(await screen.findByRole('heading', { name: 'Documentation' })).toBeInTheDocument()
  })

  it('keeps the full links from 1200 px', async () => {
    mockViewport(false, 1200)
    renderApp(null, { route: '/p/billing-engine-v2' })
    expect(await screen.findByRole('navigation', { name: 'Main' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: /New Feature \/ Bug/ })).toHaveTextContent('New Feature / Bug')
    expect(screen.queryByRole('button', { name: 'More' })).not.toBeInTheDocument()
  })
})

describe('AppShell (mobile)', () => {
  it('hides Workflows, New project and New Feature / Bug', async () => {
    mockViewport(true)
    const user = userEvent.setup()
    renderApp(null, { route: '/p/billing-engine-v2' })
    const project = await screen.findByRole('button', { name: 'Project: billing-engine-v2' })
    expect(screen.getByRole('combobox', { name: 'Date range' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Workflows' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /New Feature \/ Bug/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /New Feature \/ Bug/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Needs your attention/ })).not.toBeInTheDocument()

    await user.click(project)
    const projects = await screen.findByRole('menu')
    expect(within(projects).queryByRole('menuitem', { name: /New project/ })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')

    await user.click(screen.getByRole('button', { name: 'Menu' }))
    const menu = await screen.findByRole('menu')
    expect(within(menu).getByRole('menuitem', { name: 'Audit' })).toBeInTheDocument()
    expect(within(menu).getByRole('menuitem', { name: 'Documentation' })).toBeInTheDocument()
    expect(within(menu).queryByRole('menuitem', { name: 'Workflows' })).not.toBeInTheDocument()
  })

  it('opens Documentation from the mobile menu and preserves the date range', async () => {
    mockViewport(true)
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/p/billing-engine-v2?since=30d' })
    await user.click(await screen.findByRole('button', { name: 'Menu' }))
    const menu = await screen.findByRole('menu')
    await user.click(within(menu).getByRole('menuitem', { name: 'Documentation' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/documentation'))
    expect(router.state.location.search).toBe('?since=30d')
    expect(await screen.findByRole('heading', { name: 'Documentation' })).toBeInTheDocument()
  })

  it('changes and persists the appearance from the mobile menu', async () => {
    mockViewport(true)
    localStorage.removeItem('stedra.theme.preference')
    const user = userEvent.setup()
    renderApp(null, { route: '/p/billing-engine-v2' })

    await user.click(await screen.findByRole('button', { name: 'Menu' }))
    const menu = await screen.findByRole('menu')
    expect(within(menu).getByRole('menuitemradio', { name: 'Light' })).toHaveAttribute('aria-checked', 'true')
    await user.click(within(menu).getByRole('menuitemradio', { name: 'Dark' }))

    expect(document.documentElement).toHaveAttribute('data-theme', 'dark')
    expect(localStorage.getItem('stedra.theme.preference')).toBe('dark')
  })
})

describe('parseRange', () => {
  it('defaults to the last 7 days from local midnight', () => {
    const r = parseRange(null, null, '2026-11-27')
    expect(r.preset).toBe('7d')
    expect(r.window.since).toBe(new Date(2026, 10, 21).toISOString())
    expect(r.window.until).toBeUndefined()
  })
  it('reads 30d and custom days (until inclusive)', () => {
    expect(parseRange('30d', null, '2026-11-27').window.since).toBe(new Date(2026, 9, 29).toISOString())
    const c = parseRange('2026-11-01', '2026-11-10')
    expect(c.preset).toBe('custom')
    expect(c.window).toEqual({ since: new Date(2026, 10, 1).toISOString(), until: new Date(2026, 10, 11).toISOString() })
  })

  it('reads the all-time URL preset as an unbounded query', () => {
    const r = parseRange('all', null, '2026-11-27')
    expect(r.preset).toBe('all')
    expect(r.window).toEqual({ all_time: true })
    expect(r.label).toBe('All time')
  })

})
