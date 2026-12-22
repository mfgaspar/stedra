import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Me } from '@/api/types'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'

const REPO = 'billing-engine-v2'
const NEW = `/p/${REPO}/new`

afterEach(() => vi.restoreAllMocks())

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

/** Capture the JSON body of a method+path, answering with `reply(body)`. */
function capture(method: 'post' | 'patch', path: string, reply: (body: Record<string, unknown>) => Response) {
  const bodies: Record<string, unknown>[] = []
  server.use(
    http[method](`${DEMO_URL}${path}`, async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>
      bodies.push(body)
      return reply(body)
    }),
  )
  return bodies
}

const created = (body: Record<string, unknown>, extra: object = {}) =>
  HttpResponse.json({ ...fixtures.items.pending, ...body, key: 'CB-42', id: 'CB-42', ...extra }, { status: 201 })

function mockDraft() {
  const requests: Record<string, unknown>[] = []
  server.use(
    http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>
      requests.push(body)
      const bug = body.type === 'bug'
      return HttpResponse.json({
        reply: 'This is ready to review.',
        proposal: {
          title: bug ? 'Checkout crashes for empty carts' : 'Save products to a wishlist',
          spec: bug
            ? '## Actual behavior\nCheckout crashes.\n\n## Expected behavior\nCheckout works.'
            : '## Goal\nCustomers can save products.\n\n## Acceptance criteria\n- Saved items appear.',
        },
      })
    }),
  )
  return requests
}

function rowForSourceKey(sourceKey: string) {
  const row = screen.getByText(sourceKey).closest('tr')
  if (!row) throw new Error(`No table row for ${sourceKey}`)
  return within(row)
}

async function fillForm(user: ReturnType<typeof userEvent.setup>) {
  mockDraft()
  const message = await screen.findByRole('textbox', { name: 'Message' })
  await waitFor(() => expect(message).toBeEnabled())
  await user.type(message, 'Customers need a wishlist')
  await user.click(screen.getByRole('button', { name: 'Send' }))
  await user.click(await screen.findByRole('button', { name: 'Confirm title and specification' }))
}

async function requestTypeChange(user: ReturnType<typeof userEvent.setup>, type: 'Feature' | 'Bug') {
  await user.click(await screen.findByRole('radio', { name: type }))
  await screen.findByRole('dialog')
}

async function switchType(user: ReturnType<typeof userEvent.setup>, type: 'Feature' | 'Bug') {
  await user.click(await screen.findByRole('radio', { name: type }))
  if (screen.queryByRole('dialog')) {
    await user.click(await screen.findByRole('button', { name: `Switch to ${type}` }))
  }
}

describe('Create tab', () => {
  it('follows the latest turn and offers a jump action with a new-message warning when scrolled up', async () => {
    const user = userEvent.setup()
    let turn = 0
    let scrollHeight = 1000
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, () => {
        turn += 1
        return HttpResponse.json({ reply: `Assistant reply ${turn}`, proposal: null })
      }),
    )
    renderApp(null, { route: NEW })

    const log = await screen.findByRole('log', { name: 'Work item conversation' })
    Object.defineProperties(log, {
      scrollHeight: { configurable: true, get: () => scrollHeight },
      clientHeight: { configurable: true, value: 400 },
    })
    const message = screen.getByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'First detail')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await within(log).findByText('Assistant reply 1')
    await waitFor(() => expect(log.scrollTop).toBe(scrollHeight))

    scrollHeight = 1200
    await user.type(message, 'One more detail')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await within(log).findByText('Assistant reply 2')
    await waitFor(() => expect(log.scrollTop).toBe(scrollHeight))

    log.scrollTop = 300
    fireEvent.scroll(log)
    scrollHeight = 1500
    await user.type(message, 'A final detail')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await within(log).findByText('Assistant reply 3')

    const jump = await screen.findByRole('button', { name: /Jump to latest/ })
    expect(log.scrollTop).toBe(300)
    expect(screen.getByText('New messages', { selector: '[role="status"]' })).toBeVisible()
    expect(within(jump).getByText('New messages')).toBeVisible()

    await user.click(jump)
    expect(log.scrollTop).toBe(scrollHeight)
    expect(screen.queryByText('New messages')).not.toBeInTheDocument()
  })

  it('preserves a scrolled-up position and announces an incoming assistant reply', async () => {
    const user = userEvent.setup()
    let turn = 0
    let scrollHeight = 1000
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, () => {
        turn += 1
        return HttpResponse.json({ reply: `Assistant reply ${turn}`, proposal: null })
      }),
    )
    renderApp(null, { route: NEW })

    const log = await screen.findByRole('log', { name: 'Work item conversation' })
    Object.defineProperties(log, {
      scrollHeight: { configurable: true, get: () => scrollHeight },
      clientHeight: { configurable: true, value: 400 },
    })
    const message = screen.getByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'First detail')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await within(log).findByText('Assistant reply 1')

    log.scrollTop = 300
    fireEvent.scroll(log)
    scrollHeight = 1300
    await user.type(message, 'Another detail')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await within(log).findByText('Assistant reply 2')

    const jump = await screen.findByRole('button', { name: /Jump to latest/ })
    expect(log.scrollTop).toBe(300)
    expect(screen.getByText('New messages', { selector: '[role="status"]' })).toBeVisible()
    expect(within(jump).getByText('New messages')).toBeVisible()

    await user.click(jump)
    expect(log.scrollTop).toBe(scrollHeight)
    expect(screen.queryByText('New messages')).not.toBeInTheDocument()
  })

  it('renders an agent-recommended choice in a work-item chat', async () => {
    const user = userEvent.setup()
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, () =>
        HttpResponse.json({
          reply:
            'Which approach fits best?\n\n```grill-question\n' +
            '{"type":"single_select","question":"Which approach?","options":[' +
            '{"label":"Keep it simple"},' +
            '{"label":"Add flexibility","description":"This supports later changes without changing existing behavior.","recommended":true}' +
            ']}\n```',
          proposal: null,
        }),
      ),
    )
    renderApp(null, { route: NEW })

    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'Compare two approaches')
    await user.click(screen.getByRole('button', { name: 'Send' }))

    const card = await screen.findByRole('group', { name: 'Agent question: Which approach?' })
    expect(within(card).getByText('Recommended')).toBeVisible()
    expect(
      within(card).getByText('This supports later changes without changing existing behavior.'),
    ).toBeVisible()
  })

  it('requires a reviewed proposal before enabling creation', async () => {
    const bodies = capture('post', '/repos/:repo/work-items', (b) => created(b))
    renderApp(null, { route: NEW })
    expect(await screen.findByRole('button', { name: 'Add only' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Add and start' })).toBeDisabled()
    expect(screen.queryByRole('textbox', { name: /Title/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: /Specification/ })).not.toBeInTheDocument()
    expect(bodies).toHaveLength(0)
  })

  it('overlays Execution parameters in the Workflow row without expanding it', async () => {
    renderApp(null, { route: NEW })
    const workflow = await screen.findByRole('combobox', { name: 'Workflow' })
    const workflowField = workflow.parentElement
    const heading = await screen.findByRole('heading', { name: 'Execution parameters' })
    const panel = heading.parentElement?.parentElement

    expect(workflowField).toHaveClass('lg:col-start-1', 'lg:row-start-2')
    expect(panel?.parentElement).toHaveClass('lg:col-start-2', 'lg:row-start-2', 'lg:h-0')
    expect(panel).toHaveClass('lg:absolute', 'lg:top-6', 'lg:w-full')
  })

  it('shows the branch label, preselects the type default workflow and its inputs', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    const helper = await screen.findByTestId('type-helper')
    expect(helper).toHaveTextContent('feat/')
    const workflow = screen.getByRole('combobox', { name: 'Workflow' })
    expect(workflow).toHaveTextContent('Automated Flow')
    expect(workflow).toHaveTextContent('(automated)')
    expect(await screen.findByRole('switch', { name: 'with_checklist' })).toBeInTheDocument()
    // The two switches that don't apply to a work item are gone.
    expect(screen.queryByRole('switch', { name: 'skip_clarify' })).not.toBeInTheDocument()
    expect(screen.queryByRole('switch', { name: 'with_constitution' })).not.toBeInTheDocument()
    await switchType(user, 'Bug')
    await waitFor(() => expect(screen.getByTestId('type-helper')).toHaveTextContent('fix/'))
    expect(screen.getByRole('combobox', { name: 'Workflow' })).toHaveTextContent('(bugfix)')
    // bugfix declares none of the pipeline switches.
    expect(screen.queryByRole('switch', { name: 'with_checklist' })).not.toBeInTheDocument()
  })

  it('starts from the project’s workflow for the type and sends none when it is kept', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/settings`, () =>
        HttpResponse.json({ ...fixtures.settingsRepo, feature_workflow: 'quick' }),
      ),
      http.get(`${DEMO_URL}/repos/:repo/workflows`, () =>
        HttpResponse.json(
          fixtures.workflows.map((w) => ({
            ...w,
            work_item: ['automated', 'bugfix', 'quick', 'full-cycle'].includes(w.id),
          })),
        ),
      ),
    )
    const user = userEvent.setup()
    const bodies = capture('post', '/repos/:repo/work-items', (b) => created(b, { id: 'CB-44', key: 'CB-44', number: 44 }))
    renderApp(null, { route: NEW })
    await fillForm(user)
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Workflow' })).toHaveTextContent('(quick)'))
    await user.click(screen.getByRole('button', { name: 'Add only' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).not.toHaveProperty('workflow') // the server applies the project's default
  })

  it('offers only workflows that support the selected type', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/settings`, () =>
        HttpResponse.json({
          ...fixtures.settingsRepo,
          feature_workflow: 'quick',
          bug_workflow: 'bugfix',
        }),
      ),
      http.get(`${DEMO_URL}/repos/:repo/workflows`, () =>
        HttpResponse.json(
          [
            ...fixtures.workflows.map((w) => ({
              ...w,
              work_item: ['automated', 'bugfix', 'quick', 'full-cycle'].includes(w.id),
            })),
            { ...fixtures.workflows[0], id: 'both-types', name: 'Both types', scope: 'both' },
          ],
        ),
      ),
    )
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    const workflow = await screen.findByRole('combobox', { name: 'Workflow' })
    await waitFor(() => expect(workflow).toHaveTextContent('(quick)'))
    await user.click(workflow)
    let options = await screen.findAllByRole('option')
    expect(options.map((option) => option.textContent)).toEqual(
      expect.arrayContaining([expect.stringContaining('(automated)'), expect.stringContaining('(quick)')]),
    )
    expect(options.map((option) => option.textContent).join(' ')).not.toContain('(bugfix)')
    expect(options.map((option) => option.textContent).join(' ')).toContain('(both-types)')
    await user.keyboard('{Escape}')

    await switchType(user, 'Bug')
    await waitFor(() => expect(workflow).toHaveTextContent('(bugfix)'))
    await user.click(workflow)
    options = await screen.findAllByRole('option')
    expect(options).toHaveLength(2)
    expect(options.map((option) => option.textContent).join(' ')).toContain('(bugfix)')
    expect(options.map((option) => option.textContent).join(' ')).toContain('(both-types)')
  })

  it('lets a Feature choose another compatible workflow', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/settings`, () =>
        HttpResponse.json({ ...fixtures.settingsRepo, feature_workflow: 'quick' }),
      ),
      http.get(`${DEMO_URL}/repos/:repo/workflows`, () =>
        HttpResponse.json(
          fixtures.workflows.map((w) => ({
            ...w,
            work_item: ['automated', 'bugfix', 'quick', 'full-cycle'].includes(w.id),
          })),
        ),
      ),
    )
    const user = userEvent.setup()
    const bodies = capture('post', '/repos/:repo/work-items', (b) =>
      created(b, { id: 'CB-99', key: 'CB-99', number: 99 }),
    )
    renderApp(null, { route: NEW })
    await fillForm(user)
    const workflow = await screen.findByRole('combobox', { name: 'Workflow' })
    await waitFor(() => expect(workflow).toHaveTextContent('(quick)'))
    await user.click(workflow)
    await user.click(await screen.findByRole('option', { name: /Automated Flow \(automated\)/ }))
    await user.click(screen.getByRole('button', { name: 'Add only' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toHaveProperty('workflow', 'automated')
  })

  it('filters summaries from the previous work_item_types API format', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/workflows`, () =>
        HttpResponse.json(
          fixtures.workflows.map((w) => {
            const { scope, ...legacy } = w
            return {
              ...legacy,
              work_item_types: scope === 'both' ? ['feature', 'bug'] : [scope],
            }
          }),
        ),
      ),
    )
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    const workflow = await screen.findByRole('combobox', { name: 'Workflow' })
    await user.click(workflow)
    const options = await screen.findAllByRole('option')
    expect(options.map((option) => option.textContent).join(' ')).not.toContain('(bugfix)')
  })

  it('treats summaries with no scope metadata as available to both types', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/workflows`, () =>
        HttpResponse.json(
          fixtures.workflows.map(({ scope: _, ...w }) => w),
        ),
      ),
    )
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    const workflow = await screen.findByRole('combobox', { name: 'Workflow' })
    await user.click(workflow)
    const options = await screen.findAllByRole('option')
    expect(options.map((option) => option.textContent)).toContainEqual(expect.stringContaining('(bugfix)'))
  })

  it('keeps the conversation and workflow when a type change is cancelled', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    await fillForm(user)
    expect(screen.getByRole('button', { name: 'Add only' })).toBeEnabled()

    await requestTypeChange(user, 'Bug')
    expect(await screen.findByRole('dialog')).toHaveTextContent(
      'will discard the current chat and workflow selection.',
    )

    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByRole('radio', { name: 'Feature' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByText('Save products to a wishlist')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Workflow' })).toHaveTextContent('(automated)')
    expect(screen.getByRole('button', { name: 'Add only' })).toBeEnabled()
  })

  it('switches type immediately when the form has no activity', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: NEW })

    await user.click(await screen.findByRole('radio', { name: 'Bug' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Bug' })).toHaveAttribute('aria-checked', 'true')
    expect(await screen.findByText('What problem would you like to fix?')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Workflow' })).toHaveTextContent('(bugfix)')
  })

  it('confirms before discarding unsent composer text', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'Add a wishlist')

    await user.click(screen.getByRole('radio', { name: 'Bug' }))

    expect(await screen.findByRole('dialog')).toHaveTextContent(
      'will discard the current chat and workflow selection.',
    )
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(message).toHaveValue('Add a wishlist')
    expect(screen.getByRole('radio', { name: 'Feature' })).toHaveAttribute('aria-checked', 'true')
  })

  it('confirms before discarding selected attachments', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.upload(
      screen.getByLabelText('Choose files'),
      new File(['Design notes'], 'notes.md', { type: 'text/markdown' }),
    )
    expect(screen.getByRole('list', { name: 'Attached files' })).toHaveTextContent('notes.md')

    await user.click(screen.getByRole('radio', { name: 'Bug' }))

    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })

  it('clears the current draft and uses type-specific chat guidance after confirming a type change', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: NEW })
    await fillForm(user)
    await requestTypeChange(user, 'Bug')
    await user.click(await screen.findByRole('button', { name: 'Switch to Bug' }))

    expect(screen.queryByText('Save products to a wishlist')).not.toBeInTheDocument()
    expect(screen.getByText('What problem would you like to fix?')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Workflow' })).toHaveTextContent('(bugfix)')
    expect(screen.getByRole('button', { name: 'Add only' })).toBeDisabled()
  })

  it('shows a feature-specific initial chat prompt', async () => {
    renderApp(null, { route: NEW })
    expect(await screen.findByText('What would you like to build?')).toBeInTheDocument()
  })

  it('keeps alternate workflow choices in edit mode', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/workflows`, () =>
        HttpResponse.json(
          fixtures.workflows.map((w) => ({
            ...w,
            work_item: ['automated', 'bugfix', 'quick', 'full-cycle'].includes(w.id),
          })),
        ),
      ),
    )
    renderApp(null, { route: `/p/${REPO}/items/${fixtures.items.pending.key}/edit` })
    const workflow = await screen.findByRole('combobox', { name: 'Workflow' })
    await user.click(workflow)
    const options = await screen.findAllByRole('option')
    expect(options.length).toBeGreaterThan(1)
    expect(options.map((option) => option.textContent)).toEqual(
      expect.arrayContaining([expect.stringContaining('(automated)'), expect.stringContaining('(quick)')]),
    )
  })

  it('Add only posts the confirmed proposal and goes back to the dashboard', async () => {
    const user = userEvent.setup()
    const bodies = capture('post', '/repos/:repo/work-items', (b) => created(b))
    const { router } = renderApp(null, { route: `${NEW}?since=30d` })
    await fillForm(user)
    await user.click(screen.getByRole('combobox', { name: 'Priority' }))
    await user.click(await screen.findByRole('option', { name: 'P1 — High' }))
    await user.click(await screen.findByRole('switch', { name: 'with_checklist' }))
    await user.click(screen.getByRole('button', { name: 'Add only' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}`))
    expect(router.state.location.search).toBe('?since=30d')
    expect(bodies).toEqual([
      {
        type: 'feature',
        title: 'Save products to a wishlist',
        spec: '## Goal\nCustomers can save products.\n\n## Acceptance criteria\n- Saved items appear.',
        priority: 'P1',
        start_mode: 'manual',
        queued: false,
        engine: 'auto',
        inputs: { with_checklist: true },
        start: false,
      },
    ])
    expect(await screen.findByText('CB-42 created')).toBeInTheDocument()
  })

  it('Add and start posts start: true and opens the item', async () => {
    const user = userEvent.setup()
    const bodies = capture('post', '/repos/:repo/work-items', (b) => created(b))
    const { router } = renderApp(null, { route: NEW })
    await fillForm(user)
    await user.click(screen.getByRole('button', { name: 'Add and start' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}/items/CB-42`))
    expect(bodies[0]).toMatchObject({ start: true, queued: false, start_mode: 'manual', type: 'feature' })
  })

  it('Add only saves a pending item outside the queue', async () => {
    const user = userEvent.setup()
    const bodies = capture('post', '/repos/:repo/work-items', (b) => created(b))
    const { router } = renderApp(null, { route: NEW })
    await fillForm(user)
    expect(screen.queryByText('Start mode')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add only' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}`))
    expect(bodies[0]).toMatchObject({ start: false, queued: false, start_mode: 'manual' })
  })

  it('a refused start toasts start_error and opens the item', async () => {
    const user = userEvent.setup()
    capture('post', '/repos/:repo/work-items', (b) => created(b, { start_error: 'No free capacity' }))
    const { router } = renderApp(null, { route: NEW })
    await fillForm(user)
    await user.click(screen.getByRole('button', { name: 'Add and start' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}/items/CB-42`))
    expect(await screen.findByText('No free capacity')).toBeInTheDocument()
  })

  it('a bug in a repo without a test command can be added but not started', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/settings`, () =>
        HttpResponse.json({ ...fixtures.settingsRepo, test_command: null }),
      ),
    )
    renderApp(null, { route: NEW })
    await screen.findByRole('button', { name: 'Add and start' })
    await switchType(user, 'Bug')
    await fillForm(user)
    const note = await screen.findByRole('note')
    expect(note).toHaveTextContent("this workflow can't start until a Superuser sets one")
    expect(within(note).getByRole('link', { name: 'Repo settings' })).toHaveAttribute('href', `/p/${REPO}/settings`)
    expect(screen.getByRole('button', { name: 'Add and start' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Add only' })).toBeEnabled()
  })

  it('without the Member role the actions are disabled', async () => {
    const me: Me = { ...fixtures.me, admin: false, repos: {} }
    server.use(http.get(`${DEMO_URL}/me`, () => HttpResponse.json(me)))
    renderApp(null, { route: NEW })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Add only' })).toBeDisabled())
    expect(screen.getByRole('button', { name: 'Add and start' })).toBeDisabled()
    expect(screen.getByRole('textbox', { name: 'Message' })).toBeDisabled()
  })

  it('a new message invalidates confirmation and carries the earlier proposal for revision', async () => {
    const user = userEvent.setup()
    const requests = mockDraft()
    renderApp(null, { route: NEW })
    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'Add a wishlist')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await user.click(await screen.findByRole('button', { name: 'Confirm title and specification' }))
    expect(screen.getByRole('button', { name: 'Add only' })).toBeEnabled()
    await user.type(message, 'Only for signed-in customers')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(screen.getByRole('button', { name: 'Add only' })).toBeDisabled()
    await screen.findByRole('button', { name: 'Confirm title and specification' })
    expect(requests[1].history).toEqual([
      { role: 'user', text: 'Add a wishlist' },
      { role: 'assistant', text: 'This is ready to review.' },
    ])
    expect(requests[1].previous_proposal).toMatchObject({
      title: 'Save products to a wishlist',
      spec: expect.stringContaining('## Acceptance criteria'),
    })
  })

  it('lets a bug idea be questioned before showing a proposal, then resets on confirmed type change', async () => {
    const user = userEvent.setup()
    let turns = 0
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        turns += 1
        if (turns === 1) return HttpResponse.json({ reply: 'What did you expect to happen?', proposal: null })
        expect(body.type).toBe('bug')
        return HttpResponse.json({
          reply: 'The bug is ready to review.',
          proposal: {
            title: 'Checkout crashes for empty carts',
            spec: '## Actual behavior\nCrash.\n\n## Expected behavior\nCheckout completes.',
          },
        })
      }),
    )
    renderApp(null, { route: NEW })
    await switchType(user, 'Bug')
    const message = screen.getByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'Checkout crashes')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('What did you expect to happen?')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add only' })).toBeDisabled()
    await user.type(message, 'Checkout should complete')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await user.click(await screen.findByRole('button', { name: 'Confirm title and specification' }))
    expect(screen.getByRole('button', { name: 'Add only' })).toBeEnabled()
    await switchType(user, 'Feature')
    expect(screen.getByRole('button', { name: 'Add only' })).toBeDisabled()
    expect(screen.queryByText('Checkout crashes for empty carts')).not.toBeInTheDocument()
  })

  it('keeps the idea after a failed chat request and never enables creation', async () => {
    const user = userEvent.setup()
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, () =>
        HttpResponse.json({ detail: 'Agent unavailable' }, { status: 502 }),
      ),
    )
    renderApp(null, { route: NEW })
    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'Checkout crashes')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Agent unavailable')).toBeInTheDocument()
    expect(message).toHaveValue('Checkout crashes')
    expect(screen.getByRole('button', { name: 'Add only' })).toBeDisabled()
  })

  it('keeps folder attachments selected and sends them with each follow-up turn', async () => {
    const user = userEvent.setup({ applyAccept: false })
    const requests: string[] = []
    const filenames: string[] = []
    const originalAppend = FormData.prototype.append
    vi.spyOn(FormData.prototype, 'append').mockImplementation(function (
      this: FormData,
      name,
      value,
      filename,
    ) {
      if (name === 'files' && filename) filenames.push(filename)
      if (typeof value === 'string') return originalAppend.call(this, name, value)
      return originalAppend.call(this, name, value, filename)
    })
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn-with-files`, async ({ request }) => {
        requests.push(await request.text())
        return HttpResponse.json({ reply: `Reviewed ${requests.length}`, proposal: null })
      }),
    )
    renderApp(null, { route: NEW })
    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())

    const notes = new File(['Design notes'], 'notes.md', { type: 'text/markdown' })
    Object.defineProperty(notes, 'webkitRelativePath', { value: 'design/notes.md' })
    await user.upload(screen.getByLabelText('Choose folder'), notes)
    await user.type(message, 'Add a wishlist')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(requests).toHaveLength(1))
    expect(await screen.findByText('Reviewed 1')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Attached files' })).toHaveTextContent('design/notes.md')

    await user.type(message, 'Only for signed-in customers')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Reviewed 2')).toBeInTheDocument()

    expect(requests).toHaveLength(2)
    expect(requests[0]).toContain('name="history"\r\n\r\n[]')
    expect(requests[1]).toContain(
      'name="history"\r\n\r\n[{"role":"user","text":"Add a wishlist"},{"role":"assistant","text":"Reviewed 1"}]',
    )
    expect(requests.every((body) => body.includes('name="files"'))).toBe(true)
    expect(filenames).toEqual(['design/notes.md', 'design/notes.md'])
    await user.click(screen.getByRole('button', { name: 'Remove design/notes.md' }))
    expect(screen.queryByRole('list', { name: 'Attached files' })).not.toBeInTheDocument()
  })

  it('blocks invalid attachments until they are removed', async () => {
    const user = userEvent.setup({ applyAccept: false })
    mockDraft()
    renderApp(null, { route: NEW })
    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.type(message, 'Add a wishlist')
    await user.upload(screen.getByLabelText('Choose files'), new File(['bad'], 'plan.zip'))

    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
    expect(screen.getByRole('list', { name: 'Attachment problems' })).toHaveTextContent('plan.zip')
    await user.click(screen.getByRole('button', { name: 'Remove plan.zip' }))
    expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled()
  })

  it('keeps selected attachments after a failed multipart request', async () => {
    const user = userEvent.setup()
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn-with-files`, () =>
        HttpResponse.json({ detail: 'Agent unavailable' }, { status: 502 }),
      ),
    )
    renderApp(null, { route: NEW })
    const message = await screen.findByRole('textbox', { name: 'Message' })
    await waitFor(() => expect(message).toBeEnabled())
    await user.upload(
      screen.getByLabelText('Choose files'),
      new File(['Design notes'], 'notes.md', { type: 'text/markdown' }),
    )
    await user.type(message, 'Add a wishlist')
    await user.click(screen.getByRole('button', { name: 'Send' }))

    expect(await screen.findByText('Agent unavailable')).toBeInTheDocument()
    expect(message).toHaveValue('Add a wishlist')
    expect(screen.getByRole('list', { name: 'Attached files' })).toHaveTextContent('notes.md')
  })
})

describe('Edit mode', () => {
  const pending = fixtures.items.pending

  it('prefills a pending item and PATCHes it', async () => {
    const user = userEvent.setup()
    const bodies = capture('patch', '/repos/:repo/work-items/:key', (b) => HttpResponse.json({ ...pending, ...b }))
    const { router } = renderApp(null, { route: `/p/${REPO}/items/${pending.key}/edit` })
    const title = await screen.findByRole('textbox', { name: /Title/ })
    expect(title).toHaveValue(pending.title)
    expect(screen.queryByRole('button', { name: 'Add only' })).not.toBeInTheDocument()
    await user.clear(title)
    await user.type(title, 'Renamed')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}/items/${pending.key}`))
    expect(bodies[0]).toMatchObject({ title: 'Renamed', type: pending.type, spec: pending.spec })
    expect(bodies[0]).not.toHaveProperty('start')
  })

  it('refuses to edit an item that is not pending', async () => {
    const started = fixtures.items.started
    renderApp(null, { route: `/p/${REPO}/items/${started.key}/edit` })
    expect(await screen.findByText('Only pending items can be edited')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: `Open ${started.key}` })).toHaveAttribute(
      'href',
      `/p/${REPO}/items/${started.key}`,
    )
  })
})

describe('Import tab', () => {
  const items = fixtures.backlog.items

  it('restores imported status after remount and prevents duplicate review', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/imported`, () =>
        HttpResponse.json([items[0].source_key]),
      ),
    )
    const firstMount = renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    expect(await screen.findByText('Imported')).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    expect(screen.getByRole('button', { name: 'Review selected (0)' })).toBeDisabled()

    firstMount.unmount()
    renderApp(null, { route: `${NEW}?tab=import` })

    expect(await screen.findByText('Imported')).toBeInTheDocument()
    expect(rowForSourceKey(items[1].source_key).getByText('Not reviewed')).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    expect(screen.getByRole('button', { name: 'Review selected (1)' })).toBeEnabled()
  })

  it('scopes persisted import status to the selected provider', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/imported`, ({ request }) => {
        const provider = new URL(request.url).searchParams.get('provider')
        return HttpResponse.json(provider === 'azure_devops' ? [items[0].source_key] : [])
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` })
    expect(rowForSourceKey(items[0].source_key).getByText('Not reviewed')).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Azure DevOps' }))
    expect(await rowForSourceKey(items[0].source_key).findByText('Imported')).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Jira Cloud' }))
    expect(await rowForSourceKey(items[0].source_key).findByText('Not reviewed')).toBeInTheDocument()
  })

  it('surfaces imported-status load failures and prevents review', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/imported`, () =>
        HttpResponse.json({ detail: 'Import status unavailable.' }, { status: 503 }),
      ),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Import status unavailable.')
    expect(screen.getByRole('button', { name: 'Review selected (0)' })).toBeDisabled()
  })

  it('does not assess backlog items until selected items are explicitly reviewed', async () => {
    const user = userEvent.setup()
    const reviews: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        reviews.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json({ status: 'needs_discussion', reason: 'Needs more detail.' })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.type(screen.getByRole('searchbox', { name: 'Search issues' }), items[0].source_key)
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))

    expect(reviews).toHaveLength(0)
    expect(screen.getByRole('button', { name: /Review selected/ })).toBeEnabled()
  })

  it('reviews selected issues with their complete specs and shows each result', async () => {
    const user = userEvent.setup()
    const reviews: Record<string, unknown>[] = []
    const release = new Map<string, () => void>()
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        reviews.push(body)
        const item = body.item as { source_key: string }
        return new Promise<Response>((resolve) => {
          release.set(item.source_key, () =>
            resolve(
              item.source_key === items[0].source_key
                ? HttpResponse.json({
                    status: 'imported',
                    item: { ...fixtures.items.pending, source_key: item.source_key },
                  })
                : HttpResponse.json({ status: 'needs_discussion', reason: 'Clarify the expected result.' }),
            ),
          )
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    const workflow = await screen.findByRole('combobox', { name: `Workflow for ${items[0].source_key}` })
    await user.click(workflow)
    await user.click(await screen.findByRole('option', { name: 'Quick spec to code (quick)' }))
    const engine = screen.getByRole('combobox', { name: 'Coding agent' })
    await user.click(engine)
    await user.click(await screen.findByRole('option', { name: 'copilot (GitHub Copilot)' }))
    const startMode = screen.getByRole('combobox', { name: 'Start mode' })
    await user.click(startMode)
    await user.click(await screen.findByRole('option', { name: 'Start automatically when capacity frees up' }))
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    await user.click(screen.getByRole('button', { name: /Review selected/ }))

    await waitFor(() => expect(release.size).toBe(2))
    expect(screen.getAllByText('Checking…')).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'Review selected (0)' })).toBeDisabled()
    release.get(items[0].source_key)?.()
    expect(await screen.findByText('Imported')).toBeInTheDocument()
    release.get(items[1].source_key)?.()
    expect(await screen.findByText('Needs discussion')).toBeInTheDocument()
    expect(await screen.findByText('Clarify the expected result.')).toBeInTheDocument()
    expect(reviews).toHaveLength(2)
    expect(reviews).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          provider: 'jira',
          item: items[0],
          start_mode: 'auto',
          workflow: 'quick',
          engine: 'copilot',
        }),
        expect.objectContaining({
          provider: 'jira',
          item: items[1],
          start_mode: 'auto',
          engine: 'copilot',
        }),
      ]),
    )
    reviews.forEach((review) => {
      expect(review.request_id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i)
    })
  })

  it('limits concurrent assessments to three workers', async () => {
    const user = userEvent.setup()
    const manyItems = Array.from({ length: 5 }, (_, index) => ({
      ...items[0],
      source_key: `CAP-${index + 1}`,
      title: `Capacity issue ${index + 1}`,
    }))
    const releases: Array<() => void> = []
    let active = 0
    let maximumActive = 0
    let requests = 0
    let resolved = 0
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog`, () =>
        HttpResponse.json({ ...fixtures.backlog, items: manyItems }),
      ),
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as { item: { source_key: string } }
        requests += 1
        active += 1
        maximumActive = Math.max(maximumActive, active)
        return new Promise<Response>((resolve) => {
          releases.push(() => {
            active -= 1
            resolved += 1
            resolve(
              HttpResponse.json({
                status: 'imported',
                item: { ...fixtures.items.pending, source_key: body.item.source_key },
              }),
            )
          })
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: 'Select all' }))
    await user.click(screen.getByRole('button', { name: 'Review selected (5)' }))

    await waitFor(() => expect(requests).toBe(3))
    expect(maximumActive).toBe(3)
    releases.shift()?.()
    await waitFor(() => expect(requests).toBe(4))
    releases.shift()?.()
    await waitFor(() => expect(requests).toBe(5))
    while (resolved < 5) {
      await waitFor(() => expect(releases.length).toBeGreaterThan(0))
      releases.shift()?.()
    }
    await waitFor(() => expect(screen.getAllByText('Imported')).toHaveLength(5))
    expect(maximumActive).toBe(3)
  })

  it('imports a Ready issue before a later selected assessment resolves', async () => {
    const user = userEvent.setup()
    let releaseSecond!: () => void
    const secondPending = new Promise<void>((resolve) => {
      releaseSecond = resolve
    })
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as { item: { source_key: string } }
        if (body.item.source_key === items[1].source_key) await secondPending
        return HttpResponse.json({
          status: 'imported',
          item: { ...fixtures.items.pending, source_key: body.item.source_key },
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    await user.click(screen.getByRole('button', { name: /Review selected/ }))

    expect(await screen.findByText('Imported')).toBeInTheDocument()
    expect(screen.getByText(`${items[0].source_key} imported and ready in the queue.`)).toBeInTheDocument()
    releaseSecond()
    await waitFor(() => expect(screen.getAllByText('Imported')).toHaveLength(2))
  })

  it('keeps a failed assessment retryable without blocking another import', async () => {
    const user = userEvent.setup()
    const requests: Record<string, unknown>[] = []
    let failFirst = true
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        requests.push(body)
        const item = body.item as { source_key: string }
        if (item.source_key === items[0].source_key && failFirst) {
          failFirst = false
          return HttpResponse.json({ detail: 'Assessment unavailable.' }, { status: 503 })
        }
        return HttpResponse.json({
          status: 'imported',
          item: { ...fixtures.items.pending, source_key: item.source_key },
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    await user.click(screen.getByRole('button', { name: /Review selected/ }))

    expect(await screen.findAllByText('Assessment unavailable.')).not.toHaveLength(0)
    expect(await screen.findByText('Imported')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: `Retry review for ${items[0].source_key}` }))

    await waitFor(() => expect(requests).toHaveLength(3))
    expect(requests[0].request_id).toBe(requests[2].request_id)
    expect(requests[0].item).toEqual(requests[2].item)
    expect(screen.getAllByText('Imported')).toHaveLength(2)
  })

  it('requires chat confirmation for ready assessments before importing', async () => {
    const user = userEvent.setup()
    const reviews: Record<string, unknown>[] = []
    const drafts: Record<string, unknown>[] = []
    const imports: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        reviews.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json({ status: 'ready_for_confirmation' })
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, async ({ request }) => {
        drafts.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json({
          reply: 'This issue is ready to review.',
          proposal: { title: 'Reviewed password reset', spec: 'Confirmed password reset behavior.' },
        })
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-items/import`, async ({ request }) => {
        imports.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json(
          [{ ...fixtures.items.pending, source_key: items[0].source_key }],
          { status: 201 },
        )
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (1)' }))
    expect(await screen.findByText('Ready for review')).toBeInTheDocument()
    expect(reviews[0]).toEqual(expect.objectContaining({ defer_import: true }))
    expect(imports).toHaveLength(0)

    await user.click(screen.getByRole('button', { name: 'Continue chat review (1)' }))
    const sheet = await screen.findByRole('dialog', { name: items[0].title })
    await waitFor(() => expect(drafts).toHaveLength(1))
    expect(drafts[0].message).toContain('readiness assessment found no blocking gaps')
    await user.click(within(sheet).getByRole('button', { name: 'Skip this issue' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(imports).toHaveLength(0)

    await user.click(screen.getByRole('button', { name: 'Continue chat review (1)' }))
    const revisitedSheet = await screen.findByRole('dialog', { name: items[0].title })
    await waitFor(() => expect(drafts).toHaveLength(2))
    await user.click(
      await within(revisitedSheet).findByRole('button', { name: 'Confirm title and specification' }),
    )

    await waitFor(() => expect(imports).toHaveLength(1))
    expect(imports[0]).toEqual(
      expect.objectContaining({
        provider: 'jira',
        source_keys: [items[0].source_key],
        start_mode: 'manual',
        overrides: {
          [items[0].source_key]: {
            title: 'Reviewed password reset',
            spec: 'Confirmed password reset behavior.',
          },
        },
        request_id: reviews[0].request_id,
      }),
    )
  })

  it('keeps clarification instructions out of chat and asks one decision at a time', async () => {
    const user = userEvent.setup()
    const drafts: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, () =>
        HttpResponse.json({
          status: 'needs_discussion',
          reason:
            'Specify reset completion, invalid or reused links, and whether unknown email addresses get the same response.',
        }),
      ),
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, async ({ request }) => {
        drafts.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json({ reply: 'What should happen after a valid link is opened?', proposal: null })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (1)' }))
    await user.click(await screen.findByRole('button', { name: 'Continue chat review (1)' }))

    const sheet = await screen.findByRole('dialog', { name: items[0].title })
    await waitFor(() => expect(drafts).toHaveLength(1))
    expect(within(sheet).queryByText(/Help clarify the acceptance criteria for/)).not.toBeInTheDocument()
    expect(drafts[0].message).toContain('Ask exactly one focused question')
    expect(drafts[0].message).toContain('Do not combine separate decisions')
  })

  it('clarifies Needs discussion issues in upstream order with isolated source contexts and histories', async () => {
    const user = userEvent.setup()
    const reviews: Record<string, unknown>[] = []
    const drafts: Record<string, unknown>[] = []
    const imports: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        reviews.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json({ status: 'needs_discussion', reason: 'Define the observable result.' })
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        drafts.push(body)
        return HttpResponse.json({
          reply: 'Clarified conversation.',
          proposal: { title: `Clarified ${drafts.length}`, spec: `Confirmed spec ${drafts.length}` },
        })
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-items/import`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        imports.push(body)
        return HttpResponse.json([{ ...fixtures.items.pending, source_key: (body.source_keys as string[])[0] }], {
          status: 201,
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await screen.findByRole('combobox', { name: `Workflow for ${items[0].source_key}` })
    const firstRow = rowForSourceKey(items[0].source_key)
    await user.click(firstRow.getByRole('combobox', { name: `Workflow for ${items[0].source_key}` }))
    await user.click(await screen.findByRole('option', { name: 'Quick spec to code (quick)' }))
    await user.click(screen.getByRole('combobox', { name: 'Coding agent' }))
    await user.click(await screen.findByRole('option', { name: 'copilot (GitHub Copilot)' }))
    const startMode = screen.getByRole('combobox', { name: 'Start mode' })
    await user.click(startMode)
    await user.click(await screen.findByRole('option', { name: 'Start automatically when capacity frees up' }))
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (2)' }))
    await waitFor(() => expect(screen.getAllByText('Needs discussion')).toHaveLength(2))
    await user.click(screen.getByRole('button', { name: 'Continue chat review (2)' }))

    const firstSheet = await screen.findByRole('dialog', { name: items[0].title })
    expect(firstSheet).toHaveTextContent(items[0].source_key)
    expect(firstSheet).toHaveTextContent(items[0].spec)
    await waitFor(() => expect(drafts).toHaveLength(1))
    expect(drafts[0].source_context).toEqual({
      provider: 'jira',
      source_key: items[0].source_key,
      title: items[0].title,
      type: items[0].type,
      spec: items[0].spec,
    })
    expect(drafts[0].history).toEqual([])

    const message = within(firstSheet).getByRole('textbox', { name: 'Message' })
    await user.type(message, 'The outcome should be visible in the order list.')
    await user.click(within(firstSheet).getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(drafts).toHaveLength(2))
    expect(drafts[1].source_context).toEqual(drafts[0].source_context)
    expect(drafts[1].history).toEqual([
      { role: 'user', text: drafts[0].message },
      { role: 'assistant', text: 'Clarified conversation.' },
    ])
    await user.click(await within(firstSheet).findByRole('button', { name: 'Confirm title and specification' }))

    await waitFor(() => expect(imports).toHaveLength(1))
    expect(imports[0]).toEqual({
      provider: 'jira',
      source_keys: [items[0].source_key],
      start_mode: 'auto',
      item_settings: { [items[0].source_key]: { workflow: 'quick', engine: 'copilot' } },
      overrides: { [items[0].source_key]: { title: 'Clarified 2', spec: 'Confirmed spec 2' } },
      request_id: reviews[0].request_id,
    })
    const secondSheet = await screen.findByRole('dialog', { name: items[1].title })
    await waitFor(() => expect(drafts).toHaveLength(3))
    expect(drafts[2].source_context).toEqual({
      provider: 'jira',
      source_key: items[1].source_key,
      title: items[1].title,
      type: items[1].type,
      spec: items[1].spec,
    })
    expect(drafts[2].history).toEqual([])
    await user.click(await within(secondSheet).findByRole('button', { name: 'Confirm title and specification' }))
    await waitFor(() => expect(imports).toHaveLength(2))
    expect(imports[1]).toEqual({
      provider: 'jira',
      source_keys: [items[1].source_key],
      start_mode: 'auto',
      item_settings: { [items[1].source_key]: { engine: 'copilot' } },
      overrides: { [items[1].source_key]: { title: 'Clarified 3', spec: 'Confirmed spec 3' } },
      request_id: reviews[1].request_id,
    })
  })

  it('retains a failed confirmed import proposal and retries with the same request ID', async () => {
    const user = userEvent.setup()
    const reviews: Record<string, unknown>[] = []
    const imports: Record<string, unknown>[] = []
    let fail = true
    let releaseFailure: (() => void) | undefined
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        reviews.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json({ status: 'needs_discussion', reason: 'Specify the expected result.' })
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, () =>
        HttpResponse.json({
          reply: 'Please confirm this proposal.',
          proposal: { title: 'Confirmed title', spec: 'Confirmed specification.' },
        }),
      ),
      http.post(`${DEMO_URL}/repos/:repo/work-items/import`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        imports.push(body)
        if (fail) {
          fail = false
          return new Promise<Response>((resolve) => {
            releaseFailure = () =>
              resolve(HttpResponse.json({ detail: 'Import is temporarily unavailable.' }, { status: 503 }))
          })
        }
        return HttpResponse.json([{ ...fixtures.items.pending, source_key: items[0].source_key }], { status: 201 })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (1)' }))
    await waitFor(() => expect(screen.getByText('Needs discussion')).toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Continue chat review (1)' }))
    const sheet = await screen.findByRole('dialog', { name: items[0].title })
    await user.click(await within(sheet).findByRole('button', { name: 'Confirm title and specification' }))

    await waitFor(() => expect(imports).toHaveLength(1))
    expect(screen.getByRole('radio', { name: 'Jira Cloud', hidden: true })).toBeDisabled()
    expect(screen.getByRole('radio', { name: 'Azure DevOps', hidden: true })).toBeDisabled()
    expect(screen.getByRole('radio', { name: 'GitHub Issues', hidden: true })).toBeDisabled()
    expect(screen.getByRole('radio', { name: 'Jira Cloud', hidden: true })).toHaveAttribute('data-state', 'on')

    releaseFailure?.()
    expect(await within(sheet).findByText('Import is temporarily unavailable.')).toBeInTheDocument()
    expect(within(sheet).getByRole('heading', { name: 'Confirmed title' })).toBeInTheDocument()
    await user.click(within(sheet).getByRole('button', { name: 'Retry import' }))

    await waitFor(() => expect(imports).toHaveLength(2))
    expect(imports[0].request_id).toBe(reviews[0].request_id)
    expect(imports[1].request_id).toBe(imports[0].request_id)
    expect(imports[1].overrides).toEqual({
      [items[0].source_key]: { title: 'Confirmed title', spec: 'Confirmed specification.' },
    })
  })

  it('skips an issue without importing it and advances to the next discussion item', async () => {
    const user = userEvent.setup()
    const drafts: Record<string, unknown>[] = []
    const imports: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, () =>
        HttpResponse.json({ status: 'needs_discussion', reason: 'Clarify the result.' }),
      ),
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, async ({ request }) => {
        drafts.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json({ reply: 'Question first.', proposal: null })
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-items/import`, async ({ request }) => {
        imports.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json([], { status: 201 })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (2)' }))
    await waitFor(() => expect(screen.getAllByText('Needs discussion')).toHaveLength(2))
    await user.click(screen.getByRole('button', { name: 'Continue chat review (2)' }))
    const firstSheet = await screen.findByRole('dialog', { name: items[0].title })
    await waitFor(() => expect(drafts).toHaveLength(1))
    await user.click(within(firstSheet).getByRole('button', { name: 'Skip this issue' }))

    expect(await screen.findByRole('dialog', { name: items[1].title })).toBeInTheDocument()
    await waitFor(() => expect(drafts).toHaveLength(2))
    expect(imports).toHaveLength(0)
    expect(screen.getAllByText('Needs discussion')).toHaveLength(2)
  })

  it('keeps completed imports when leaving clarification and discards its temporary chat', async () => {
    const user = userEvent.setup()
    const drafts: Record<string, unknown>[] = []
    let reviewIndex = 0
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        await request.json()
        const result = reviewIndex++ === 0
          ? { status: 'imported', item: { ...fixtures.items.pending, source_key: items[0].source_key } }
          : { status: 'needs_discussion', reason: 'Clarify the result.' }
        return HttpResponse.json(result)
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-item-draft/turn`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        drafts.push(body)
        return HttpResponse.json({ reply: 'Temporary conversation.', proposal: null })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (2)' }))
    await waitFor(() => expect(screen.getByText('Imported')).toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Continue chat review (1)' }))
    let sheet = await screen.findByRole('dialog', { name: items[1].title })
    await waitFor(() => expect(drafts).toHaveLength(1))
    const message = within(sheet).getByRole('textbox', { name: 'Message' })
    await user.type(message, 'Temporary note')
    await user.click(within(sheet).getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(drafts).toHaveLength(2))
    await user.keyboard('{Escape}')
    expect(screen.getByText('Imported')).toBeInTheDocument()
    expect(screen.getByText('Needs discussion')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Continue chat review (1)' }))
    sheet = await screen.findByRole('dialog', { name: items[1].title })
    await waitFor(() => expect(drafts).toHaveLength(3))
    expect(drafts[2].history).toEqual([])
    expect(drafts[2].source_context).toEqual(drafts[0].source_context)
    expect(within(sheet).queryByText('Temporary note')).not.toBeInTheDocument()
  })

  it('imports the selected issues', async () => {
    const user = userEvent.setup()
    const bodies: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        bodies.push(body)
        const item = body.item as { source_key: string }
        return HttpResponse.json({
          status: 'imported',
          item: { ...fixtures.items.pending, key: `CB-${100 + bodies.length}`, source_key: item.source_key },
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })
    await waitFor(() =>
      expect(screen.getByTestId('board')).toHaveTextContent(`Jira Cloud · ${fixtures.backlog.board}`),
    )
    expect(screen.queryByText('Sample data')).not.toBeInTheDocument()
    expect(screen.getByText('Not connected')).toBeInTheDocument()
    const button = screen.getByRole('button', { name: 'Review selected (0)' })
    expect(button).toBeDisabled()
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[2].source_key}` }))
    expect(screen.getByRole('checkbox', { name: 'Select all' })).toHaveAttribute('aria-checked', 'mixed')
    await user.click(screen.getByRole('button', { name: 'Review selected (2)' }))
    await waitFor(() => expect(bodies).toHaveLength(2))
    expect(bodies.map((body) => body.item)).toEqual([items[0], items[2]])
    expect(bodies.every((body) => !('engine' in body))).toBe(true)
    expect(screen.getAllByText('Imported')).toHaveLength(2)
  })

  it('shows descriptions in the file-viewer Sheet and preserves selection when it closes', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: `${NEW}?tab=import` })

    expect(await screen.findByTestId('board')).toBeInTheDocument()
    const workflow = await screen.findByRole('combobox', { name: `Workflow for ${items[0].source_key}` })
    const engine = screen.getByRole('combobox', { name: 'Coding agent' })
    const settingsGrid = workflow.closest('.grid')
    expect(settingsGrid).toHaveClass('grid-cols-1')
    expect(settingsGrid).not.toContainElement(engine)
    expect(screen.queryByRole('combobox', { name: `Coding agent for ${items[0].source_key}` })).not.toBeInTheDocument()
    expect(workflow).toHaveClass('min-h-8', 'pointer-coarse:min-h-11')
    expect(engine).toHaveClass('min-h-11')
    expect(engine).not.toHaveClass('min-h-8')
    expect(screen.getAllByText('Workflow', { exact: true })).toHaveLength(1)
    expect(workflow).toHaveClass('[&>span]:truncate')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))

    const first = await screen.findByRole('button', { name: `Show details for ${items[0].source_key}` })
    expect(first.parentElement).toHaveTextContent(items[0].title)
    expect(first).toHaveAttribute('aria-expanded', 'false')
    await user.click(first)
    let sheet = await screen.findByRole('dialog', { name: items[0].title })
    expect(sheet).toHaveTextContent(items[0].spec)
    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: `Select ${items[0].source_key}` })).toBeChecked()

    const second = screen.getByRole('button', { name: `Show details for ${items[1].source_key}` })
    await user.click(second)
    expect(second).toHaveAccessibleName(`Hide details for ${items[1].source_key}`)
    expect(second).toHaveAttribute('aria-expanded', 'true')
    sheet = screen.getByRole('dialog', { name: items[1].title })
    expect(sheet).toHaveTextContent(items[1].spec)

    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: `Select ${items[0].source_key}` })).toBeChecked()
  })

  it('uses project import defaults and applies the agent override to the selected batch', async () => {
    const user = userEvent.setup()
    const bodies: Record<string, unknown>[] = []
    const [firstFeature, secondFeature] = items.filter((item) => item.type === 'feature')
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/settings`, () =>
        HttpResponse.json({
          ...fixtures.settingsRepo,
          default_engine: 'copilot',
          feature_workflow: 'quick',
          bug_workflow: 'bugfix',
        }),
      ),
      http.get(`${DEMO_URL}/repos/:repo/workflows`, () =>
        HttpResponse.json(fixtures.workflows.map((workflow) => ({ ...workflow, work_item: true }))),
      ),
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        bodies.push(body)
        const item = body.item as { source_key: string }
        return HttpResponse.json({
          status: 'imported',
          item: { ...fixtures.items.pending, source_key: item.source_key },
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    const workflow = await screen.findByRole('combobox', { name: `Workflow for ${firstFeature.source_key}` })
    const engine = screen.getByRole('combobox', { name: 'Coding agent' })
    await waitFor(() => {
      expect(workflow).toHaveTextContent('(quick)')
      expect(engine).toHaveTextContent('copilot')
    })
    const bug = items.find((item) => item.type === 'bug')!
    expect(screen.getByRole('combobox', { name: `Workflow for ${bug.source_key}` })).toHaveTextContent('(bugfix)')

    await user.click(workflow)
    await user.click(await screen.findByRole('option', { name: /Automated Flow \(automated\)/ }))
    await user.click(engine)
    await user.click(await screen.findByRole('option', { name: /claude/i }))
    await user.click(await screen.findByRole('checkbox', { name: `Select ${firstFeature.source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${secondFeature.source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (2)' }))

    await waitFor(() => expect(bodies).toHaveLength(2))
    expect(bodies).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          provider: 'jira',
          item: firstFeature,
          start_mode: 'manual',
          workflow: 'automated',
          engine: 'claude',
        }),
        expect.objectContaining({
          provider: 'jira',
          item: secondFeature,
          start_mode: 'manual',
          engine: 'claude',
        }),
      ]),
    )
  })

  it('hides source controls when project settings are unavailable', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/settings`, () =>
        HttpResponse.json({ detail: 'Settings service unavailable' }, { status: 503 }),
      ),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    expect(await screen.findByText(/Project defaults unavailable: Settings service unavailable/)).toBeInTheDocument()
    expect(screen.queryByRole('searchbox', { name: 'Search issues' })).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: `Workflow for ${items[0].source_key}` })).not.toBeInTheDocument()
  })

  it('imports from a configured webhook alongside other project connections', async () => {
    const user = userEvent.setup()
    const hookItem = { ...items[0], source_key: 'PLN-1', title: 'Ship export' }
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/providers`, () =>
        HttpResponse.json([
          { id: 'jira', name: 'Jira Cloud', kind: 'jira', complete: true },
          { id: 'azure_devops', name: 'Azure DevOps', kind: 'azure_devops', complete: true },
          { id: 'github', name: 'GitHub Issues', kind: 'github', complete: true },
          { id: 'planning', name: 'Planning API', kind: 'webhook', complete: true },
        ]),
      ),
      http.get(`${DEMO_URL}/repos/:repo/backlog`, () =>
        HttpResponse.json({
          ...fixtures.backlog,
          provider: 'planning',
          connected: true,
          sample: false,
          board: 'Planning API',
          items: [hookItem],
        }),
      ),
    )
    const bodies: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        bodies.push(body)
        return HttpResponse.json({
          status: 'imported',
          item: { ...fixtures.items.pending, key: 'CB-101' },
        })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await user.click(await screen.findByRole('radio', { name: 'Planning API' }))
    await user.click(await screen.findByRole('checkbox', { name: 'Select PLN-1' }))
    expect(screen.getByText('Connected')).toBeInTheDocument()
    expect(screen.getByTestId('board')).toHaveTextContent('Planning API')
    await user.click(screen.getByRole('button', { name: 'Review selected (1)' }))

    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toEqual(
      expect.objectContaining({ provider: 'planning', item: hookItem, start_mode: 'manual' }),
    )
  })

  it('uses each configured connection name and ID for backlog, imported status, and review', async () => {
    const backlogIntegrationIds: string[] = []
    const importedIntegrationIds: string[] = []
    const reviewBodies: Record<string, unknown>[] = []
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/providers`, () =>
        HttpResponse.json([
          { id: 'jira', name: 'Finance tracker', kind: 'jira', complete: true },
          { id: 'operations-connection', name: 'Operations tracker', kind: 'jira', complete: true },
        ]),
      ),
      http.get(`${DEMO_URL}/repos/:repo/backlog`, ({ request }) => {
        const integrationId = new URL(request.url).searchParams.get('provider') ?? ''
        backlogIntegrationIds.push(integrationId)
        return HttpResponse.json({
          ...fixtures.backlog,
          provider: integrationId,
          board: `Board for ${integrationId}`,
        })
      }),
      http.get(`${DEMO_URL}/repos/:repo/backlog/imported`, ({ request }) => {
        importedIntegrationIds.push(new URL(request.url).searchParams.get('provider') ?? '')
        return HttpResponse.json([])
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        reviewBodies.push(body)
        return HttpResponse.json({ status: 'needs_discussion', reason: 'Add acceptance criteria.' })
      }),
    )
    renderApp(null, { route: `${NEW}?tab=import` })

    await waitFor(() =>
      expect(screen.getByTestId('board')).toHaveTextContent('Finance tracker · Board for jira'),
    )
    expect(screen.getByRole('radio', { name: 'Finance tracker' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Operations tracker' })).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Operations tracker' }))
    await waitFor(() =>
      expect(screen.getByTestId('board')).toHaveTextContent(
        'Operations tracker · Board for operations-connection',
      ),
    )
    await user.click(await screen.findByRole('checkbox', { name: `Select ${fixtures.backlog.items[0].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (1)' }))

    await waitFor(() =>
      expect(reviewBodies).toEqual([
        expect.objectContaining({
          provider: 'operations-connection',
          item: fixtures.backlog.items[0],
        }),
      ]),
    )
    expect(backlogIntegrationIds).toContain('operations-connection')
    expect(importedIntegrationIds).toContain('operations-connection')
  })

  it('shows project integration setup and skips backlog requests when no complete connection exists', async () => {
    let backlogRequests = 0
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/providers`, () => HttpResponse.json([])),
      http.get(`${DEMO_URL}/repos/:repo/backlog`, () => {
        backlogRequests += 1
        return HttpResponse.json(fixtures.backlog)
      }),
    )
    const { router } = renderApp(null, { route: `${NEW}?tab=import` })

    expect(await screen.findByText('No project integrations configured')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Jira Cloud' })).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Upstream tracker' })).not.toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Manage integrations' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}/settings`))
    expect(router.state.location.search).toBe('?tab=integrations')
    expect(backlogRequests).toBe(0)
  })

  it('select all selects every visible issue, and search filters', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: `${NEW}?tab=import` })
    const all = await screen.findByRole('checkbox', { name: 'Select all' })
    await user.click(all)
    expect(screen.getByRole('button', { name: `Review selected (${items.length})` })).toBeEnabled()
    expect(all).toHaveAttribute('aria-checked', 'true')
    await user.click(all)
    expect(screen.getByRole('button', { name: 'Review selected (0)' })).toBeDisabled()

    await user.type(screen.getByRole('searchbox', { name: 'Search issues' }), items[2].source_key)
    expect(screen.getAllByRole('checkbox', { name: /^Select [A-Z]/ })).toHaveLength(1)
    await user.click(screen.getByRole('checkbox', { name: 'Select all' }))
    expect(screen.getByRole('button', { name: 'Review selected (1)' })).toBeEnabled()
  })
})

describe('Mobile', () => {
  const items = fixtures.backlog.items

  it.each([NEW, `${NEW}?tab=create`])('opens Import only on a phone at %s', async (route) => {
    mockViewport(true)
    const user = userEvent.setup()
    renderApp(null, { route })
    expect(await screen.findByRole('tab', { name: 'Import from upstream' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.queryByRole('tab', { name: 'Create' })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: /Title/ })).not.toBeInTheDocument()
    expect(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` })).toBeInTheDocument()
    expect(await screen.findByRole('list', { name: 'Upstream issues' })).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    const details = screen.getByRole('button', { name: `Show details for ${items[0].source_key}` })
    expect(screen.getByText(items[0].title).parentElement).toContainElement(details)
    expect(details.parentElement).toHaveClass('flex', 'min-w-0')
    expect(details.parentElement).not.toHaveClass('flex-wrap')
    expect(details).toHaveClass('shrink-0')
    await user.click(details)
    const sheet = await screen.findByRole('dialog', { name: items[0].title })
    expect(sheet).toHaveTextContent(items[0].spec)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('selects and imports multiple issue cards with one batch coding agent', async () => {
    mockViewport(true)
    const user = userEvent.setup()
    const bodies: Record<string, unknown>[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>
        bodies.push(body)
        const item = body.item as { source_key: string }
        return HttpResponse.json({
          status: 'imported',
          item: { ...fixtures.items.pending, source_key: item.source_key },
        })
      }),
    )
    renderApp(null, { route: NEW })

    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    expect(screen.queryByRole('combobox', { name: `Coding agent for ${items[0].source_key}` })).not.toBeInTheDocument()
    const engine = screen.getByRole('combobox', { name: 'Coding agent' })
    await user.click(engine)
    await user.click(await screen.findByRole('option', { name: 'copilot (GitHub Copilot)' }))
    await user.click(screen.getByRole('button', { name: 'Review selected (2)' }))

    await waitFor(() => expect(bodies).toHaveLength(2))
    expect(bodies).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ provider: 'jira', item: items[0], start_mode: 'manual', engine: 'copilot' }),
        expect.objectContaining({
          provider: 'jira',
          item: items[1],
          start_mode: 'manual',
          engine: 'copilot',
        }),
      ]),
    )
    expect(screen.getAllByText('Imported')).toHaveLength(2)
  })

  it('lets mobile import Ready issues but defers Needs discussion without chat controls', async () => {
    mockViewport(true)
    const user = userEvent.setup()
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/import/review`, async ({ request }) => {
        const body = (await request.json()) as { item: { source_key: string } }
        return body.item.source_key === items[0].source_key
          ? HttpResponse.json({
              status: 'imported',
              item: { ...fixtures.items.pending, source_key: body.item.source_key },
            })
          : HttpResponse.json({ status: 'needs_discussion', reason: 'Define the expected result.' })
      }),
    )
    renderApp(null, { route: NEW })

    await screen.findByTestId('board')
    await user.click(await screen.findByRole('checkbox', { name: `Select ${items[0].source_key}` }))
    await user.click(screen.getByRole('checkbox', { name: `Select ${items[1].source_key}` }))
    await user.click(screen.getByRole('button', { name: 'Review selected (2)' }))

    expect(await screen.findByText('Imported')).toBeInTheDocument()
    expect(await screen.findByText('Needs discussion: Define the expected result.')).toBeInTheDocument()
    expect(screen.getByText('Continue on desktop.', { exact: false })).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Message' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm title and specification' })).not.toBeInTheDocument()
  })

  it('keeps pending-item editing unavailable on a phone', async () => {
    mockViewport(true)
    renderApp(null, { route: `/p/${REPO}/items/${fixtures.items.pending.key}/edit` })
    expect(await screen.findByText('Edit work items from the desktop or a wider window')).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: /Title/ })).not.toBeInTheDocument()
  })
})

describe('Breadcrumb', () => {
  it('uses shared spacing and preserves the create hierarchy', async () => {
    renderApp(null, { route: NEW })
    const breadcrumb = await screen.findByRole('navigation', { name: 'Breadcrumb' })
    const header = breadcrumb.closest('header')
    const page = header?.parentElement

    expect(breadcrumb.querySelector('ol')).toHaveClass('gap-2')
    expect(page).toHaveClass('py-6')
    expect(page).not.toHaveClass('pt-0')
    expect(header).toHaveClass('gap-4')
    expect(within(breadcrumb).getByRole('link', { name: 'Projects' })).toHaveAttribute('href', '/')
    expect(within(breadcrumb).getByRole('link', { name: REPO }).getAttribute('href')).toMatch(
      new RegExp(`^/p/${REPO}(?:\\?.*)?$`),
    )
    expect(within(breadcrumb).getByText('New work item').closest('[aria-current="page"]')).not.toBeNull()
  })

  it('keeps the item link and current-page marker in edit mode', async () => {
    const itemKey = fixtures.items.pending.key
    renderApp(null, { route: `/p/${REPO}/items/${itemKey}/edit` })
    const breadcrumb = await screen.findByRole('navigation', { name: 'Breadcrumb' })

    expect(within(breadcrumb).getByRole('link', { name: itemKey })).toHaveAttribute(
      'href',
      `/p/${REPO}/items/${itemKey}`,
    )
    expect(within(breadcrumb).getByText('Edit').closest('[aria-current="page"]')).not.toBeNull()
  })
})
