import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { stepChain } from '../ProjectSetupScreen'

const REPO = 'billing-engine-v2'
const ROUTE = `/p/${REPO}/setup`
const u = (p: string) => `${DEMO_URL}${p}`

describe('Project setup, step 2', () => {
  it('marks step 2 current and shows the sample backlog with its board', async () => {
    renderApp(null, { route: ROUTE })
    const steps = await screen.findByRole('navigation', { name: 'New project steps' })
    expect(within(steps).getAllByRole('listitem')[1]).toHaveAttribute('aria-current', 'step')
    expect(await screen.findByText('Sample data')).toBeInTheDocument()
    expect(screen.getByText('Not connected')).toBeInTheDocument()
    expect(screen.queryByText('Connected')).not.toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Jira Cloud' })).toBeChecked()
    expect(screen.getByLabelText('Project / Board')).toHaveTextContent('BILLING-ENGINE-V2-ENG')
    const table = screen.getByRole('table', { name: 'Backlog preview' })
    expect(within(table).getByText('Crash when the cart is empty')).toBeInTheDocument()
    expect(within(table).getAllByText('Bug')).toHaveLength(2)
    expect(screen.getByRole('checkbox', { name: 'Sync all' })).toBeChecked()
  })

  it('imports the checked items when launching and opens the dashboard', async () => {
    const bodies: unknown[] = []
    server.use(
      http.post(u('/repos/:repo/work-items/import'), async ({ request }) => {
        const body = (await request.json()) as { source_keys: string[] }
        bodies.push(body)
        return HttpResponse.json(body.source_keys.map((k) => ({ ...fixtures.items.pending, source_key: k })), { status: 201 })
      }),
    )
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: ROUTE })
    await user.click(await screen.findByRole('checkbox', { name: 'Sync ENG-103' }))
    expect(screen.getByRole('checkbox', { name: 'Sync all' })).toHaveAttribute('data-state', 'indeterminate')
    await user.click(screen.getByRole('button', { name: /Launch Project Factory \(4\)/ }))
    await waitFor(() =>
      expect(bodies).toEqual([
        { provider: 'jira', source_keys: ['ENG-101', 'ENG-102', 'ENG-104', 'ENG-105'], start_mode: 'manual' },
      ]),
    )
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}`))
  })

  it('launches without importing when nothing is checked', async () => {
    let imported = false
    server.use(
      http.post(u('/repos/:repo/work-items/import'), () => {
        imported = true
        return HttpResponse.json([], { status: 201 })
      }),
    )
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: ROUTE })
    await user.click(await screen.findByRole('checkbox', { name: 'Sync all' }))
    await user.click(screen.getByRole('button', { name: /Launch without importing/ }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}`))
    expect(imported).toBe(false)
  })

  it('saves changed settings on launch for a Superuser', async () => {
    const puts: unknown[] = []
    server.use(
      http.put(u('/repos/:repo/settings'), async ({ request }) => {
        const body = await request.json()
        puts.push(body)
        return HttpResponse.json({ ...fixtures.settingsRepo, ...(body as object) })
      }),
    )
    const user = userEvent.setup()
    renderApp(null, { route: ROUTE })
    const test = await screen.findByLabelText('Test command')
    await user.clear(test)
    await user.type(test, 'pytest -q')
    await user.click(screen.getByRole('checkbox', { name: 'Sync all' }))
    await user.click(screen.getByRole('button', { name: /Launch without importing/ }))
    await waitFor(() => expect(puts).toEqual([{ test_command: 'pytest -q' }]))
  })

  it('disables Save settings for a Member and says why', async () => {
    server.use(http.get(u('/me'), () => HttpResponse.json({ ...fixtures.me, admin: false, repos: { [REPO]: 'member' } })))
    const user = userEvent.setup()
    renderApp(null, { route: ROUTE })
    const save = await screen.findByRole('button', { name: 'Save settings' })
    await waitFor(() => expect(screen.getByLabelText('Test command')).toBeDisabled())
    expect(save).toBeDisabled()
    await user.hover(save.parentElement!)
    expect(await screen.findByRole('tooltip')).toHaveTextContent(`Changing repo settings needs the Superuser role on ${REPO}`)
  })

  it('lists the two pipelines with their step chain', async () => {
    renderApp(null, { route: ROUTE })
    const automated = await screen.findByRole('listitem', { name: 'Automated Flow' })
    expect(within(automated).getByText(`v${fixtures.workflows.find((w) => w.id === 'automated')!.version}`)).toBeInTheDocument()
    expect(await within(automated).findByText(/specify → clarify → plan/)).toBeInTheDocument()
    expect(screen.getByRole('listitem', { name: 'Bug fix' })).toBeInTheDocument()
    expect(stepChain(fixtures.workflowAutomated.definition.steps)).toContain('converge-loop (max ')
  })

  it('goes back to Intention & Foundation with the repo', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: ROUTE })
    await user.click(await screen.findByRole('button', { name: /Back to Intention & Foundation/ }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}/foundation`))
  })
})
