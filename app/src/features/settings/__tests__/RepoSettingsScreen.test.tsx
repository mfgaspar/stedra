import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import type { Me, Member, User } from '@/api/types'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { RepoSettingsScreen } from '../RepoSettingsScreen'

const REPO = 'billing-engine-v2'
const render = (search = '') =>
  renderApp(<RepoSettingsScreen />, { route: `/p/${REPO}/settings${search}`, path: '/p/:repo/settings' })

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

describe('RepoSettingsScreen · members', () => {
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

  it('enables only server-provisioned backlog sources for the project', async () => {
    const puts = spySettings()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/backlog/providers`, () =>
        HttpResponse.json([
          { id: 'planning', name: 'Planning API', kind: 'webhook', sample: false },
        ]),
      ),
      http.get(`${DEMO_URL}/repos/:repo/settings`, () =>
        HttpResponse.json({ ...fixtures.settingsRepo, backlog_providers: [] }),
      ),
    )
    const user = userEvent.setup()
    render('?tab=settings')

    await user.click(await screen.findByRole('checkbox', { name: 'Enable Planning API' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(puts).toEqual([{ backlog_providers: ['planning'] }]))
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
