import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Fragment } from 'react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import type { IntegrationRequest, IntegrationTestResult, Me, Member, RepoIntegration, User } from '@/api/types'
import { useBacklogProviders } from '@/api/queries'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { RepoSettingsScreen } from '../RepoSettingsScreen'

const REPO = 'billing-engine-v2'
function BacklogProvidersProbe() {
  const providers = useBacklogProviders(REPO)
  return <output data-testid="backlog-providers">{providers.data?.length ?? 0}</output>
}

const render = (search = '', includeProviderProbe = false) =>
  renderApp(
    includeProviderProbe ? (
      <Fragment>
        <RepoSettingsScreen />
        <BacklogProvidersProbe />
      </Fragment>
    ) : (
      <RepoSettingsScreen />
    ),
    { route: `/p/${REPO}/settings${search}`, path: '/p/:repo/settings' },
  )

const asMe = (repos: Me['repos'], admin = false) => {
  const me: Me = { ...fixtures.me, id: 'dex|me', name: 'Me', admin, kind: 'person', repos }
  server.use(http.get(`${DEMO_URL}/me`, () => HttpResponse.json(me)))
}

const ana = fixtures.members[0] // tech_lead, pending, by email
const lead: Member = {
  user_id: 'dex|bea',
  name: 'Bea Santos',
  email: 'bea@example.com',
  role: 'superuser',
  pending: false,
  added_by: 'local',
  added_at: '2026-11-27T10:00:00Z',
  last_seen: '2026-11-27T22:00:00Z',
}
const users: User[] = [
  { id: 'dex|bea', name: 'Bea Santos', email: 'bea@example.com', last_seen: lead.last_seen },
  { id: 'dex|carl', name: 'Carl Dias', email: 'carl@example.com', last_seen: lead.last_seen },
]

function spyMembers(opts: { deleteStatus?: number } = {}) {
  const puts: unknown[] = []
  const deletes: string[] = []
  server.use(
    http.get(`${DEMO_URL}/repos/:repo/members`, () => HttpResponse.json([lead, ...fixtures.members])),
    http.get(`${DEMO_URL}/users`, () => HttpResponse.json(users)),
    http.put(`${DEMO_URL}/repos/:repo/members/:who`, async ({ request, params }) => {
      const who = String(params.who)
      const body = (await request.json()) as Record<string, string>
      puts.push({ who, ...body })
      const byId = !who.includes('@')
      return HttpResponse.json({ ...ana, ...body, ...(byId ? { user_id: who, email: null, name: 'Carl Dias' } : { email: who, name: null }) })
    }),
    http.delete(`${DEMO_URL}/repos/:repo/members/:who`, ({ params }) => {
      deletes.push(String(params.who))
      return opts.deleteStatus
        ? HttpResponse.json({ detail: "Can't remove the last Superuser of billing-engine-v2" }, { status: opts.deleteStatus })
        : HttpResponse.json({ removed: params.who })
    }),
  )
  return { puts, deletes }
}

async function pick(user: ReturnType<typeof userEvent.setup>, combobox: HTMLElement, option: string | RegExp) {
  await user.click(combobox)
  await user.click(await screen.findByRole('option', { name: option }))
}

async function clickEnabled(user: ReturnType<typeof userEvent.setup>, name: string) {
  await screen.findByRole('button', { name })
  await waitFor(() => expect(screen.getByRole('button', { name })).toBeEnabled())
  await user.click(screen.getByRole('button', { name }))
}

describe('RepoSettingsScreen · members', () => {
  it('shows the Roles reference on Members only', async () => {
    spyMembers()
    render()
    expect(await screen.findByText('Roles')).toBeInTheDocument()
  })

  it('lists members with their role and pending state', async () => {
    spyMembers()
    render()
    const table = await screen.findByRole('table', { name: 'Members' })
    const anaRow = within(table).getByText(ana.email!).closest('tr')!
    expect(within(anaRow).getByText('pending')).toBeInTheDocument()
    expect(within(anaRow).getByRole('combobox', { name: `Role of ${ana.email}` })).toHaveTextContent('Tech lead')
    expect(within(table).getByText('Bea Santos').closest('tr')).toHaveTextContent('Superuser')
  })

  it('changes a role with PUT {email, role}', async () => {
    const { puts } = spyMembers()
    const user = userEvent.setup()
    render()
    await pick(user, await screen.findByRole('combobox', { name: `Role of ${ana.email}` }), 'Member')
    await waitFor(() => expect(puts).toEqual([{ who: ana.email, role: 'member' }]))
  })

  it('confirms before removing, then DELETEs', async () => {
    const { deletes } = spyMembers()
    const user = userEvent.setup()
    render()
    await user.click(await screen.findByRole('button', { name: `Remove ${ana.email}` }))
    const dialog = await screen.findByRole('dialog', { name: `Remove ${ana.email}?` })
    expect(deletes).toEqual([])
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(deletes).toEqual([ana.email]))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('shows the server’s reason when the last Superuser can’t be removed', async () => {
    spyMembers({ deleteStatus: 409 })
    const user = userEvent.setup()
    render()
    await user.click(await screen.findByRole('button', { name: 'Remove Bea Santos' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent("Can't remove the last Superuser of billing-engine-v2")
  })

  it('adds a member by email with PUT {email, role}', async () => {
    const { puts } = spyMembers()
    const user = userEvent.setup()
    render()
    const email = await screen.findByLabelText('Email')
    await waitFor(() => expect(email).toBeEnabled())
    await user.type(email, 'dina@example.com')
    await pick(user, screen.getByRole('combobox', { name: 'Role for the new member' }), 'Tech lead')
    await user.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(puts).toEqual([{ who: 'dina@example.com', role: 'tech_lead' }]))
  })

  it('adds someone who has signed in with PUT {user_id, role}', async () => {
    const { puts } = spyMembers()
    const user = userEvent.setup()
    render()
    // Bea is already a member, so only Carl is offered.
    await pick(user, await screen.findByRole('combobox', { name: 'Someone who has signed in' }), /Carl Dias/)
    expect(screen.getByLabelText('Email')).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(puts).toEqual([{ who: 'dex|carl', role: 'member' }]))
  })

  it('lets a Superuser manage others but not name or change Superusers', async () => {
    asMe({ [REPO]: 'superuser' })
    spyMembers()
    const user = userEvent.setup()
    render()
    expect(await screen.findByRole('combobox', { name: 'Role of Bea Santos' })).toBeDisabled()
    const anaRole = screen.getByRole('combobox', { name: `Role of ${ana.email}` })
    expect(anaRole).toBeEnabled()
    await user.click(anaRole)
    expect(await screen.findByRole('option', { name: /Superuser — needs Admin/ })).toHaveAttribute('aria-disabled', 'true')
  })

  it('shows a Member disabled controls with the reason', async () => {
    asMe({ [REPO]: 'member' })
    spyMembers()
    render()
    expect(await screen.findByText(`Managing members needs the Superuser role on ${REPO}`)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('combobox', { name: `Role of ${ana.email}` })).toBeDisabled())
    expect(screen.getByRole('button', { name: `Remove ${ana.email}` })).toBeDisabled()
    expect(screen.getByLabelText('Email')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Add' })).toBeDisabled()
  })
})

describe('RepoSettingsScreen · repo settings', () => {
  function spySettings() {
    const puts: unknown[] = []
    server.use(
      http.put(`${DEMO_URL}/repos/:repo/settings`, async ({ request }) => {
        const body = (await request.json()) as object
        puts.push(body)
        return HttpResponse.json({ ...fixtures.settingsRepo, ...body })
      }),
    )
    return puts
  }

  it('gives Repo settings the full layout without the Roles reference', async () => {
    render('?tab=settings')
    await screen.findByLabelText('Test command')
    expect(screen.queryByText('Roles')).not.toBeInTheDocument()
  })

  it('saves only the changed fields, test_command null when cleared', async () => {
    const puts = spySettings()
    const user = userEvent.setup()
    render('?tab=settings')
    const cmd = await screen.findByLabelText('Test command')
    expect(cmd).toHaveValue(fixtures.settingsRepo.test_command)
    await user.clear(cmd)
    await pick(user, screen.getByRole('combobox', { name: 'Default engine' }), 'copilot (GitHub Copilot)')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(puts).toEqual([{ test_command: null, default_engine: 'copilot' }]))
  })

  it('keeps backlog connection management out of general project settings', async () => {
    render('?tab=settings')
    await screen.findByLabelText('Test command')
    expect(screen.queryByText('Backlog sources')).not.toBeInTheDocument()
  })

  it('offers every coding agent as the default engine', async () => {
    const puts = spySettings()
    const user = userEvent.setup()
    render('?tab=settings')
    const engine = await screen.findByRole('combobox', { name: 'Default engine' })
    await user.click(engine)
    const names = (await screen.findAllByRole('option')).map((o) => o.textContent)
    expect(names).toEqual([
      'auto (Server default)',
      'claude (Claude Code)',
      'copilot (GitHub Copilot)',
      'cursor (Cursor)',
      'codex (OpenAI Codex)',
      'antigravity (Google Antigravity)',
    ])
    await user.click(screen.getByRole('option', { name: 'codex (OpenAI Codex)' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(puts).toEqual([{ default_engine: 'codex' }]))
  })

  it('sends allowed tools comma-separated', async () => {
    const puts = spySettings()
    const user = userEvent.setup()
    render('?tab=settings')
    await user.type(await screen.findByLabelText('Allowed tools'), 'Read, Edit ,Bash')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(puts).toEqual([{ allowed_tools: 'Read,Edit,Bash' }]))
  })

  it('picks the workflow new features and bugs run, from the work-item workflows', async () => {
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
    const puts = spySettings()
    const user = userEvent.setup()
    render('?tab=settings')
    const feature = await screen.findByRole('combobox', { name: 'Feature workflow' })
    await waitFor(() => expect(feature).toBeEnabled())
    expect(feature).toHaveTextContent('(automated)')
    expect(screen.getByRole('combobox', { name: 'Bug workflow' })).toHaveTextContent('(bugfix)')
    await user.click(feature)
    const options = await screen.findAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual([
      expect.stringContaining('(automated)'),
      expect.stringContaining('(full-cycle)'),
      expect.stringContaining('(quick)'),
    ])
    await user.click(options[2])
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(puts).toEqual([{ feature_workflow: 'quick' }]))

    await user.click(screen.getByRole('combobox', { name: 'Bug workflow' }))
    const bugOptions = await screen.findAllByRole('option')
    expect(bugOptions).toHaveLength(1)
    expect(bugOptions[0]).toHaveTextContent('(bugfix)')
  })

  it('shows a Member the form disabled with the reason', async () => {
    asMe({ [REPO]: 'member' })
    render('?tab=settings')
    expect(await screen.findByText(`Changing repo settings needs the Superuser role on ${REPO}`)).toBeInTheDocument()
    expect(screen.getByLabelText('Test command')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  })
})

const githubConnection: RepoIntegration = {
  id: 'github-connection',
  kind: 'github',
  name: 'Product repository',
  config: { owner: 'acme', repo: 'product', bug_labels: ['bug', 'defect'], state: 'all' },
  secret_env: 'STEDRA_INTEGRATION_GITHUB_TOKEN',
  complete: true,
}

function spyIntegrations(initial: RepoIntegration[] = [], testResult: IntegrationTestResult = { ok: true }) {
  const integrations = [...initial]
  const created: IntegrationRequest[] = []
  const updated: { id: string; body: IntegrationRequest }[] = []
  const deleted: string[] = []
  const tested: string[] = []
  let listRequests = 0
  server.use(
    http.get(`${DEMO_URL}/repos/:repo/integrations`, () => {
      listRequests += 1
      return HttpResponse.json(integrations)
    }),
    http.post(`${DEMO_URL}/repos/:repo/integrations`, async ({ request }) => {
      const body = (await request.json()) as IntegrationRequest
      created.push(body)
      const id = `integration-${created.length}`
      integrations.push({ ...body, id, complete: true } as RepoIntegration)
      return HttpResponse.json({ id }, { status: 201 })
    }),
    http.put(`${DEMO_URL}/repos/:repo/integrations/:id`, async ({ request, params }) => {
      const body = (await request.json()) as IntegrationRequest
      const id = String(params.id)
      updated.push({ id, body })
      const saved = { ...body, id, complete: true } as RepoIntegration
      const index = integrations.findIndex((item) => item.id === id)
      if (index >= 0) integrations[index] = saved
      return HttpResponse.json(saved)
    }),
    http.delete(`${DEMO_URL}/repos/:repo/integrations/:id`, ({ params }) => {
      const id = String(params.id)
      deleted.push(id)
      const index = integrations.findIndex((item) => item.id === id)
      if (index >= 0) integrations.splice(index, 1)
      return new HttpResponse(null, { status: 204 })
    }),
    http.post(`${DEMO_URL}/repos/:repo/integrations/:id/test`, ({ params }) => {
      tested.push(String(params.id))
      return HttpResponse.json(testResult)
    }),
  )
  return { created, updated, deleted, tested, get listRequests() { return listRequests } }
}

describe('RepoSettingsScreen · integrations', () => {
  it('shows an established integration name and provider label without the logo', async () => {
    spyIntegrations([githubConnection])
    render('?tab=integrations')

    const heading = await screen.findByRole('heading', { name: 'Product repository' })
    expect(heading.querySelector('svg')).not.toBeInTheDocument()
    expect(screen.getByText('GitHub')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Test Product repository' })).toBeInTheDocument()
  })

  it('shows Add integration as a separate section above Project integrations', async () => {
    spyIntegrations()
    const user = userEvent.setup()
    render('?tab=integrations')

    expect(screen.queryByRole('heading', { name: 'Add integration' })).not.toBeInTheDocument()
    await clickEnabled(user, 'Add integration')

    const addHeading = screen.getByRole('heading', { name: 'Add integration' })
    const listHeading = screen.getByRole('heading', { name: 'Project integrations' })
    expect(addHeading).toBeInTheDocument()
    expect(listHeading).toBeInTheDocument()
    expect(addHeading.compareDocumentPosition(listHeading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('heading', { name: 'Add integration' })).not.toBeInTheDocument()
  })

  it('gives Integrations the full layout without the Roles reference', async () => {
    spyIntegrations()
    render('?tab=integrations')
    await screen.findByText('No project integrations configured.')
    expect(screen.queryByText('Roles')).not.toBeInTheDocument()
  })

  it('navigates to the Integrations tab and preserves it in the URL', async () => {
    spyIntegrations()
    const user = userEvent.setup()
    const { router } = render()
    await user.click(screen.getByRole('tab', { name: 'Integrations' }))
    expect(await screen.findByText('No project integrations configured.')).toBeInTheDocument()
    await waitFor(() => expect(router.state.location.search).toBe('?tab=integrations'))
  })

  it('shows explicit loading, error, and empty states', async () => {
    let release!: () => void
    const gate = new Promise<void>((resolve) => { release = resolve })
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/integrations`, async () => {
        await gate
        return HttpResponse.json([])
      }),
    )
    render('?tab=integrations')
    expect(screen.getByText('Loading project integrations…')).toBeInTheDocument()
    await act(async () => release())
    expect(await screen.findByText('No project integrations configured.')).toBeInTheDocument()

    server.use(
      http.get(`${DEMO_URL}/repos/:repo/integrations`, () =>
        HttpResponse.json({ detail: 'Service unavailable' }, { status: 503 }),
      ),
    )
    render('?tab=integrations')
    expect(await screen.findByRole('alert')).toHaveTextContent(/couldn't load project integrations/i)
  })

  it('provides labelled, grouped fields for all four providers', async () => {
    spyIntegrations()
    const user = userEvent.setup()
    render('?tab=integrations')
    await clickEnabled(user, 'Add integration')

    expect(screen.getByRole('group', { name: 'Connection details' })).toBeInTheDocument()
    const connectionName = screen.getByRole('textbox', { name: 'Connection name' })
    await user.type(connectionName, 'Project integration')
    const provider = screen.getByRole('radiogroup', { name: 'Provider' })
    expect(provider).toHaveAttribute('aria-orientation', 'vertical')
    expect(within(provider).getByRole('radio', { name: 'Jira' })).toHaveAttribute('aria-checked', 'true')
    const providerFields: Record<string, string[]> = {
      Jira: ['Base URL', 'Project key', 'Account email', 'JQL filter', 'Bug issue types'],
      'Azure DevOps': ['Organization', 'Project', 'WIQL query', 'Bug work item types'],
      GitHub: ['Owner', 'Repository', 'Bug labels'],
      Webhook: ['URL', 'Items path', 'Source key field', 'Title field', 'Type field', 'Spec field', 'Engine field', 'Source URL field'],
    }

    for (const [kind, labels] of Object.entries(providerFields)) {
      const option = within(provider).getByRole('radio', { name: kind })
      expect(option.parentElement?.querySelector('svg')).toBeInTheDocument()
      await user.click(option)
      expect(option).toHaveAttribute('aria-checked', 'true')
      expect(within(provider).getAllByRole('radio').filter((radio) => radio.getAttribute('aria-checked') === 'true')).toHaveLength(1)
      const selectedProviderHeading = screen.getByRole('heading', { name: kind })
      expect(selectedProviderHeading.parentElement?.parentElement?.querySelector('svg')).toBeInTheDocument()
      expect(connectionName).toHaveValue('Project integration')
      for (const label of labels) expect(screen.getByRole('textbox', { name: label })).toBeInTheDocument()
      if (kind === 'GitHub') {
        expect(screen.getByRole('combobox', { name: 'Issue state' })).toBeInTheDocument()
      }
    }
    expect(screen.getByText('Custom HTTPS endpoint', { selector: 'p' })).toBeInTheDocument()
    expect(screen.getByLabelText('Secret environment variable')).toBeInTheDocument()
    expect(screen.getByText(/start with STEDRA_INTEGRATION_ and enter the variable name, not its secret value/i)).toBeInTheDocument()
  })

  it('supports keyboard selection between providers in the vertical list', async () => {
    spyIntegrations()
    const user = userEvent.setup()
    render('?tab=integrations')
    await clickEnabled(user, 'Add integration')

    const jira = screen.getByRole('radio', { name: 'Jira' })
    await user.click(jira)
    fireEvent.keyDown(jira, { key: 'ArrowDown' })

    await waitFor(() => expect(screen.getByRole('radio', { name: 'Azure DevOps' })).toHaveAttribute('aria-checked', 'true'))
    fireEvent.keyUp(jira, { key: 'ArrowDown' })
    expect(screen.getByRole('textbox', { name: 'Organization' })).toBeInTheDocument()
  })

  it('creates a connection using an environment-variable reference, never a credential value', async () => {
    const spies = spyIntegrations()
    const { created } = spies
    let providerRequests = 0
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/providers`, () => {
        providerRequests += 1
        return HttpResponse.json([])
      }),
    )
    const user = userEvent.setup()
    render('?tab=integrations', true)
    await waitFor(() => expect(providerRequests).toBe(1))
    await clickEnabled(user, 'Add integration')
    await user.click(screen.getByRole('radio', { name: 'GitHub' }))
    await user.type(screen.getByRole('textbox', { name: 'Connection name' }), 'Product GitHub')
    await user.type(screen.getByRole('textbox', { name: 'Owner' }), 'acme')
    await user.type(screen.getByRole('textbox', { name: 'Repository' }), 'product')
    await user.type(screen.getByLabelText('Secret environment variable'), 'STEDRA_INTEGRATION_GITHUB_TOKEN')
    await user.click(screen.getByRole('button', { name: 'Save integration' }))

    await waitFor(() =>
      expect(created).toEqual([
        {
          kind: 'github',
          name: 'Product GitHub',
          config: { owner: 'acme', repo: 'product', bug_labels: ['bug'], state: 'open' },
          secret_env: 'STEDRA_INTEGRATION_GITHUB_TOKEN',
        },
      ]),
    )
    await waitFor(() => expect(providerRequests).toBeGreaterThanOrEqual(2))
    await waitFor(() => expect(spies.listRequests).toBeGreaterThanOrEqual(2))
  })

  it('submits Jira and Azure filters and lets GitHub include closed issues', async () => {
    const { created } = spyIntegrations()
    const user = userEvent.setup()
    render('?tab=integrations')

    await clickEnabled(user, 'Add integration')
    await user.type(screen.getByRole('textbox', { name: 'Connection name' }), 'Jira')
    await user.type(screen.getByRole('textbox', { name: 'Base URL' }), 'https://acme.atlassian.net')
    await user.type(screen.getByRole('textbox', { name: 'Project key' }), 'APP')
    await user.type(screen.getByRole('textbox', { name: 'Account email' }), 'bot@example.com')
    await user.type(screen.getByRole('textbox', { name: 'JQL filter' }), 'status = Open')
    await user.click(screen.getByRole('button', { name: 'Save integration' }))
    await waitFor(() => expect(created[0]).toEqual({
      kind: 'jira',
      name: 'Jira',
      config: {
        base_url: 'https://acme.atlassian.net',
        project_key: 'APP',
        account_email: 'bot@example.com',
        jql_filter: 'status = Open',
        bug_issue_types: ['Bug'],
      },
      secret_env: null,
    }))

    await clickEnabled(user, 'Add integration')
    await user.click(screen.getByRole('radio', { name: 'Azure DevOps' }))
    await user.type(screen.getByRole('textbox', { name: 'Connection name' }), 'Azure')
    await user.type(screen.getByRole('textbox', { name: 'Organization' }), 'acme')
    await user.type(screen.getByRole('textbox', { name: 'Project' }), 'App')
    fireEvent.change(screen.getByRole('textbox', { name: 'WIQL query' }), {
      target: { value: "[System.State] = 'Active'" },
    })
    await user.click(screen.getByRole('button', { name: 'Save integration' }))
    await waitFor(() => expect(created[1]).toEqual({
      kind: 'azure_devops',
      name: 'Azure',
      config: {
        organization: 'acme',
        project: 'App',
        wiql_query: "[System.State] = 'Active'",
        bug_work_item_types: ['Bug'],
      },
      secret_env: null,
    }))

    await clickEnabled(user, 'Add integration')
    await user.click(screen.getByRole('radio', { name: 'GitHub' }))
    await user.type(screen.getByRole('textbox', { name: 'Connection name' }), 'GitHub')
    await user.type(screen.getByRole('textbox', { name: 'Owner' }), 'acme')
    await user.type(screen.getByRole('textbox', { name: 'Repository' }), 'app')
    await pick(user, screen.getByRole('combobox', { name: 'Issue state' }), 'Closed')
    await user.click(screen.getByRole('button', { name: 'Save integration' }))
    await waitFor(() => expect(created[2]).toEqual({
      kind: 'github',
      name: 'GitHub',
      config: { owner: 'acme', repo: 'app', state: 'closed', bug_labels: ['bug'] },
      secret_env: null,
    }))
  })

  it('allows Jira CLI authentication without an account email', async () => {
    const { created } = spyIntegrations()
    const user = userEvent.setup()
    render('?tab=integrations')

    await clickEnabled(user, 'Add integration')
    await user.type(screen.getByRole('textbox', { name: 'Connection name' }), 'Jira CLI')
    await user.type(screen.getByRole('textbox', { name: 'Base URL' }), 'https://acme.atlassian.net')
    await user.type(screen.getByRole('textbox', { name: 'Project key' }), 'APP')
    await user.click(screen.getByRole('button', { name: 'Save integration' }))

    await waitFor(() =>
      expect(created[0]).toEqual({
        kind: 'jira',
        name: 'Jira CLI',
        config: {
          base_url: 'https://acme.atlassian.net',
          project_key: 'APP',
          bug_issue_types: ['Bug'],
        },
        secret_env: null,
      }),
    )
  })

  it('edits, tests, and confirms removal as separate actions without showing credentials', async () => {
    const spies = spyIntegrations([
      { ...githubConnection, leaked_credential: 'never-display-this-token' } as RepoIntegration,
    ])
    const { updated, tested, deleted } = spies
    let providerRequests = 0
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/providers`, () => {
        providerRequests += 1
        return HttpResponse.json([])
      }),
    )
    const user = userEvent.setup()
    render('?tab=integrations', true)
    await waitFor(() => expect(providerRequests).toBe(1))

    expect(await screen.findByRole('heading', { name: 'Product repository' })).toBeInTheDocument()
    expect(screen.getByText('STEDRA_INTEGRATION_GITHUB_TOKEN')).toBeInTheDocument()
    expect(screen.queryByText('never-display-this-token')).not.toBeInTheDocument()
    expect(screen.queryByText(/^\s*\{/)).not.toBeInTheDocument()

    await clickEnabled(user, 'Edit Product repository')
    expect(screen.getByRole('radio', { name: 'GitHub' })).toHaveAttribute('aria-checked', 'true')
    const repo = screen.getByRole('textbox', { name: 'Repository' })
    await user.clear(repo)
    await user.type(repo, 'product-v2')
    await user.click(screen.getByRole('button', { name: 'Save integration' }))
    await waitFor(() =>
      expect(updated).toEqual([
        {
          id: githubConnection.id,
          body: {
            kind: 'github',
            name: 'Product repository',
            config: { owner: 'acme', repo: 'product-v2', bug_labels: ['bug', 'defect'], state: 'all' },
            secret_env: 'STEDRA_INTEGRATION_GITHUB_TOKEN',
          },
        },
      ]),
    )
    await waitFor(() => expect(providerRequests).toBe(2))
    await waitFor(() => expect(spies.listRequests).toBeGreaterThanOrEqual(2))

    await clickEnabled(user, 'Test Product repository')
    expect(await screen.findByText('Connection test succeeded.')).toBeInTheDocument()
    expect(tested).toEqual([githubConnection.id])
    await waitFor(() => expect(providerRequests).toBe(3))
    await waitFor(() => expect(spies.listRequests).toBeGreaterThanOrEqual(3))

    await clickEnabled(user, 'Remove Product repository')
    const dialog = await screen.findByRole('dialog', { name: 'Remove Product repository?' })
    expect(deleted).toEqual([])
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(deleted).toEqual([githubConnection.id]))
    await waitFor(() => expect(providerRequests).toBe(4))
    await waitFor(() => expect(spies.listRequests).toBeGreaterThanOrEqual(4))
  })

  it('disables every management action for a Member and explains why', async () => {
    asMe({ [REPO]: 'member' })
    spyIntegrations([githubConnection])
    render('?tab=integrations')
    expect(await screen.findByText(`Changing repo settings needs the Superuser role on ${REPO}`)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add integration' })).toBeDisabled()
    expect(await screen.findByRole('button', { name: 'Edit Product repository' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Remove Product repository' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Test Product repository' })).toBeDisabled()
  })

  it('shows a connection test failure with the server explanation', async () => {
    spyIntegrations([githubConnection], { ok: false, error: 'Missing STEDRA_INTEGRATION_GITHUB_TOKEN' })
    const user = userEvent.setup()
    render('?tab=integrations')
    await clickEnabled(user, 'Test Product repository')
    expect(await screen.findByRole('alert')).toHaveTextContent('Connection test failed: Missing STEDRA_INTEGRATION_GITHUB_TOKEN')
  })

  it('shows an inline error when creating a connection fails', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/integrations`, () => HttpResponse.json([])),
      http.post(`${DEMO_URL}/repos/:repo/integrations`, () =>
        HttpResponse.json({ detail: 'Invalid provider configuration' }, { status: 422 }),
      ),
    )
    const user = userEvent.setup()
    render('?tab=integrations')
    await clickEnabled(user, 'Add integration')
    await user.type(screen.getByRole('textbox', { name: 'Connection name' }), 'Bad connection')
    await user.type(screen.getByRole('textbox', { name: 'Base URL' }), 'https://example.com')
    await user.type(screen.getByRole('textbox', { name: 'Project key' }), 'APP')
    await user.type(screen.getByRole('textbox', { name: 'Account email' }), 'a@example.com')
    await user.click(screen.getByRole('button', { name: 'Save integration' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid provider configuration')
  })
})
