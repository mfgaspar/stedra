import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Repo } from '@/api/types'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { loadMeta } from '../projectMeta'

const REPO = 'billing-engine-v2'
const u = (path: string) => `${DEMO_URL}${path}`

function mockViewport(mobile: boolean) {
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: mobile && query.includes('max-width: 767px'),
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

afterEach(() => {
  vi.restoreAllMocks()
  window.localStorage.clear()
})

const newRepo = (name: string, extra: Partial<Repo> = {}): Repo => ({
  ...fixtures.repos[0],
  id: `repo_${name}`,
  name,
  path: `/srv/${name}`,
  ...extra,
})

function serveCreate() {
  const bodies: unknown[] = []
  let created: Repo | null = null
  server.use(
    http.post(u('/repos'), async ({ request }) => {
      const body = (await request.json()) as { name: string; url?: string }
      bodies.push(body)
      created = newRepo(body.name, body.url ? { origin_url: body.url } : {})
      return HttpResponse.json(created, { status: 201 })
    }),
    http.get(u('/repos/:repo'), ({ params }) =>
      created && params.repo === created.name
        ? HttpResponse.json(created)
        : HttpResponse.json(fixtures.repos.find((repo) => repo.name === params.repo) ?? { detail: 'nope' }, {
            status: fixtures.repos.some((repo) => repo.name === params.repo) ? 200 : 404,
          }),
    ),
  )
  return bodies
}

describe('New project', () => {
  it('describes Intention & Foundation as the next project activity', async () => {
    renderApp(null, { route: '/new-project' })
    expect(await screen.findByText(/shape the project documents through a conversation/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Intention & Foundation' })).toBeInTheDocument()
  })

  it('creates a project and opens Intention & Foundation', async () => {
    const bodies = serveCreate()
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/new-project' })
    await user.type(await screen.findByLabelText(/Project Name/), 'shop')
    await user.type(screen.getByLabelText('Path on the server'), '/srv/shop')
    await user.type(screen.getByLabelText('Stack Tags'), 'go{Enter}')
    await user.click(screen.getByRole('button', { name: 'Create project' }))

    await waitFor(() => expect(bodies).toEqual([{ path: '/srv/shop', name: 'shop' }]))
    await waitFor(() => expect(router.state.location.pathname).toBe('/p/shop/foundation'))
    expect(loadMeta('srv_demo', 'shop').tags).toEqual(['go'])
    expect(await screen.findByRole('heading', { name: 'Intention & Foundation' })).toBeVisible()
  })

  it('creates a project from a git URL', async () => {
    const bodies = serveCreate()
    const user = userEvent.setup()
    renderApp(null, { route: '/new-project' })
    await user.type(await screen.findByLabelText(/Project Name/), 'shop')
    await user.click(screen.getByRole('radio', { name: 'Git URL' }))
    await user.type(screen.getByLabelText('Git URL'), 'https://example.com/shop.git')
    await user.click(screen.getByRole('button', { name: 'Create project' }))
    await waitFor(() => expect(bodies).toEqual([{ url: 'https://example.com/shop.git', name: 'shop' }]))
  })

  it('opens the Grill from an existing project registration page', async () => {
    renderApp(null, { route: `/new-project?repo=${REPO}` })
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Open Intention & Foundation/ })).toBeEnabled(),
    )
    expect(screen.getByRole('button', { name: 'Save & Exit' })).toBeInTheDocument()
  })

  it('shows the server refusal inline', async () => {
    server.use(http.post(u('/repos'), () => HttpResponse.json({ detail: 'Not a git repo: /nope' }, { status: 422 })))
    const user = userEvent.setup()
    renderApp(null, { route: '/new-project' })
    await user.type(await screen.findByLabelText(/Project Name/), 'shop')
    await user.type(screen.getByLabelText('Path on the server'), '/nope')
    await user.click(screen.getByRole('button', { name: 'Create project' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Not a git repo: /nope')
  })

  it('needs Admin to create a project', async () => {
    server.use(http.get(u('/me'), () => HttpResponse.json({ ...fixtures.me, admin: false, repos: { [REPO]: 'superuser' } })))
    renderApp(null, { route: '/new-project' })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Create project' })).toBeDisabled())
  })

  it('labels leaving an uncreated project as cancel setup', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/new-project' })
    await user.type(await screen.findByLabelText(/Project Name/), 'unfinished-project')
    await user.click(screen.getByRole('button', { name: 'Cancel setup' }))
    await waitFor(() => expect(router.state.location.pathname).not.toBe('/new-project'))
  })

  it('shows the mobile empty state', async () => {
    mockViewport(true)
    renderApp(null, { route: '/new-project' })
    expect(await screen.findByText('Create projects from the desktop app or a wider window')).toBeInTheDocument()
    expect(screen.queryByLabelText(/Project Name/)).not.toBeInTheDocument()
  })
})
