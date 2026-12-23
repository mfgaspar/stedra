import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AuditEntry, AuditPage } from '@/api/types'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { AuditScreen } from '../AuditScreen'

const render = (search = '') => renderApp(<AuditScreen />, { route: `/audit${search}`, path: '/audit' })

/** Record every /audit request's query. */
function spyAudit(respond?: (url: URL) => Response | undefined) {
  const seen: URLSearchParams[] = []
  server.use(
    http.get(`${DEMO_URL}/audit`, ({ request }) => {
      const url = new URL(request.url)
      seen.push(url.searchParams)
      return respond?.(url) ?? HttpResponse.json(url.searchParams.get('before') ? { entries: [], next: null } : fixtures.audit)
    }),
  )
  return seen
}

const denied: AuditEntry = {
  id: 'aud_denied1',
  ts: new Date(Date.now() - 5 * 60_000).toISOString(),
  actor_id: 'https://dex|ana',
  actor_name: 'Ana Silva',
  action: 'denied:approve',
  repo_id: fixtures.repos[0].id,
  work_item_id: 'CB-12',
  run_id: 'run_01M8FKWJ4D0Q47RYR1JR8QNM43',
  detail: { needs: 'tech_lead' },
  result: 'denied',
}

const executionFallback: AuditEntry = {
  id: 'aud_fallback1',
  ts: new Date(Date.now() - 5 * 60_000).toISOString(),
  actor_id: 'stedra',
  actor_name: 'Stedra',
  action: 'execution_fallback',
  repo_id: fixtures.repos[0].id,
  work_item_id: 'CB-12',
  run_id: 'run_01M8FKWJ4D0Q47RYR1JR8QNM43',
  detail: {
    kind: 'engine',
    requested: 'claude',
    effective: 'copilot',
    reason: 'Claude is unavailable',
  },
  result: 'ok',
}

describe('AuditScreen', () => {
  it('keeps audit results in a desktop scroll region', async () => {
    renderApp(null, { route: '/audit' })

    const table = await screen.findByRole('table', { name: 'Audit entries' })
    const results = screen.getByRole('region', { name: 'Audit results' })

    expect(results).toContainElement(table)
    expect(results).toHaveClass('desk:overflow-y-auto')
  })

  it('lists the entries with person, action, project, work item and result', async () => {
    render()
    const table = await screen.findByRole('table', { name: 'Audit entries' })
    const bodies = table.querySelectorAll('tbody')
    expect(bodies).toHaveLength(fixtures.audit.entries.length)
    const first = within(bodies[0] as HTMLElement)
    expect(first.getByText('Imported work items')).toBeInTheDocument()
    expect(first.getByText('2 items · from Jira')).toBeInTheDocument()
    expect(first.getByText('billing-engine-v2')).toBeInTheDocument()
    // the import also wrote one work_item_create per item, just before it
    const created = within(bodies[1] as HTMLElement)
    const key = fixtures.audit.entries[1].work_item_id!
    expect(created.getByText('Created a work item')).toBeInTheDocument()
    expect(created.getByRole('link', { name: key })).toHaveAttribute('href', `/p/billing-engine-v2/items/${key}`)
    expect(screen.getByText(`${fixtures.audit.entries.length} entries · older entries available`)).toBeInTheDocument()
  })

  it('expands an entry to show what was recorded in words, with the raw JSON on request', async () => {
    const user = userEvent.setup()
    render()
    const buttons = await screen.findAllByRole('button', { name: 'Details of Imported work items' })
    await user.click(buttons[0])
    const recorded = await screen.findByRole('region', { name: 'What was recorded' })
    expect(within(recorded).getByText('Imported from')).toBeInTheDocument()
    expect(within(recorded).getByText('Jira')).toBeInTheDocument()
    expect(within(recorded).getByText('ENG-102')).toBeInTheDocument()
    const context = screen.getByRole('region', { name: 'Context' })
    expect(within(context).getByText('work_item_import')).toBeInTheDocument()
    expect(screen.queryByText(/"provider": "jira"/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show raw JSON' }))
    expect(await screen.findByText(/"provider": "jira"/)).toBeInTheDocument()
  })

  it('shows Stedra execution fallback records and offers their action filter', async () => {
    spyAudit(() => HttpResponse.json({ entries: [executionFallback], next: null } satisfies AuditPage))
    const user = userEvent.setup()
    render()

    const table = await screen.findByRole('table', { name: 'Audit entries' })
    const row = within(table.querySelector('tbody') as HTMLElement)
    expect(row.getByText('Stedra')).toBeInTheDocument()
    expect(row.getByText('Execution fallback')).toBeInTheDocument()
    expect(row.getByText('Engine fallback · using Copilot')).toBeInTheDocument()

    await user.click(row.getByRole('button', { name: 'Details of Execution fallback' }))
    const recorded = await screen.findByRole('region', { name: 'What was recorded' })
    expect(within(recorded).getByText('Fallback kind')).toBeInTheDocument()
    expect(within(recorded).getByText('claude')).toBeInTheDocument()
    expect(within(recorded).getByText('copilot')).toBeInTheDocument()
    expect(within(recorded).getByText('Claude is unavailable')).toBeInTheDocument()

    await user.click(screen.getByRole('combobox', { name: 'Person' }))
    await user.click(await screen.findByRole('option', { name: 'Stedra' }))

    await user.click(screen.getByRole('combobox', { name: 'Action' }))
    expect(await screen.findByRole('option', { name: 'Execution fallback' })).toBeInTheDocument()
  })

  it('marks denied rows', async () => {
    spyAudit(() => HttpResponse.json({ entries: [denied, ...fixtures.audit.entries.slice(0, 2)], next: null } satisfies AuditPage))
    render()
    const badge = await screen.findByText('Denied')
    const row = badge.closest('tbody')!
    expect(row).toHaveAttribute('data-result', 'denied')
    expect(within(row).getByText('Refused approving')).toBeInTheDocument()
    expect(within(row).getByText('Ana Silva')).toBeInTheDocument()
    expect(screen.getAllByText('Denied')).toHaveLength(1)
    expect(screen.getByText(/3 entries · 1 denied/)).toBeInTheDocument()
    // A left border marks it (no shadows); every row keeps a 2 px border so nothing shifts.
    const first = row.querySelector('td')!
    expect(first.className).toMatch(/\bborder-l-critical\b/)
    expect(first.className).not.toMatch(/shadow/)
    const okRow = [...document.querySelectorAll('tbody[data-result="ok"]')][0]
    expect(okRow.querySelector('td')!.className).toMatch(/\bborder-l-2\b.*\bborder-l-transparent\b/)
  })

  it('sends the filters in the request query and keeps them in the URL', async () => {
    const seen = spyAudit()
    const user = userEvent.setup()
    const { router } = render('?action=work_item_gate&from=2026-11-01')
    await screen.findByRole('table', { name: 'Audit entries' })
    expect(seen.at(-1)!.get('action')).toBe('work_item_gate')
    expect(seen.at(-1)!.get('since')).toBe(new Date(2026, 10, 1).toISOString())

    await user.type(screen.getByLabelText('Work item'), 'cb-16')
    await waitFor(() => expect(seen.at(-1)!.get('work_item')).toBe('CB-16'))
    expect(router.state.location.search).toContain('work_item=CB-16')

    await user.click(screen.getByRole('combobox', { name: 'Project' }))
    await user.click(await screen.findByRole('option', { name: 'payments-api' }))
    await waitFor(() => expect(seen.at(-1)!.get('repo')).toBe('payments-api'))

    await user.click(screen.getByRole('combobox', { name: 'Person' }))
    await user.click(await screen.findByRole('option', { name: 'Scheduler' }))
    await waitFor(() => expect(seen.at(-1)!.get('user')).toBe('scheduler'))

    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => expect([...seen.at(-1)!.keys()]).toEqual(['limit']))
    expect(seen.at(-1)!.get('limit')).toBe('50')
  })

  it('offers every project to a non-Superuser, who sees only their own entries there', async () => {
    server.use(
      http.get(`${DEMO_URL}/me`, () =>
        HttpResponse.json({
          ...fixtures.me,
          id: 'dex|rui',
          name: 'Rui Costa',
          admin: false,
          kind: 'person',
          repos: { 'billing-engine-v2': 'superuser' },
        }),
      ),
    )
    const seen = spyAudit()
    const user = userEvent.setup()
    render()
    expect(
      await screen.findByText('You see your own entries and every entry of billing-engine-v2 (Superuser).'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('combobox', { name: 'Project' }))
    expect(await screen.findByRole('option', { name: 'billing-engine-v2' })).toBeInTheDocument()
    await user.click(screen.getByRole('option', { name: 'payments-api' }))
    await waitFor(() => expect(seen.at(-1)!.get('repo')).toBe('payments-api'))
    expect(
      screen.getByText('You see only your own entries in payments-api; its Superusers see all of them.'),
    ).toBeInTheDocument()
  })

  it('loads older entries with before=<next>', async () => {
    const seen = spyAudit((url) =>
      url.searchParams.get('before')
        ? HttpResponse.json({ entries: [{ ...denied, id: 'aud_older', result: 'ok', action: 'sign_in' }], next: null })
        : undefined,
    )
    const user = userEvent.setup()
    render()
    await user.click(await screen.findByRole('button', { name: 'Load older' }))
    await waitFor(() => expect(seen.at(-1)!.get('before')).toBe(fixtures.audit.next))
    expect(await screen.findByText('Signed in')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Load older' })).not.toBeInTheDocument()
    expect(screen.getByText(`${fixtures.audit.entries.length + 1} entries · that’s all`)).toBeInTheDocument()
  })

  describe('Export CSV', () => {
    const created: Blob[] = []
    beforeEach(() => {
      URL.createObjectURL = vi.fn((b: Blob) => {
        created.push(b)
        return 'blob:test'
      })
      URL.revokeObjectURL = vi.fn()
    })
    afterEach(() => {
      created.length = 0
    })

    it('downloads every page of the filtered CSV as stedra-audit.csv', async () => {
      const seen = spyAudit((url) => {
        if (url.searchParams.get('format') !== 'csv') return undefined
        const before = url.searchParams.get('before')
        return before
          ? new HttpResponse('id,ts\naud_2,t2\n', { headers: { 'Content-Type': 'text/csv' } })
          : new HttpResponse('id,ts\naud_1,t1\n', { headers: { 'Content-Type': 'text/csv', 'X-Next-Before': 'aud_1' } })
      })
      const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
        expect(this.download).toBe('stedra-audit.csv')
      })
      const user = userEvent.setup()
      render('?action=work_item_gate')
      await screen.findByRole('table', { name: 'Audit entries' })
      await user.click(screen.getByRole('button', { name: 'Export CSV' }))
      await waitFor(() => expect(click).toHaveBeenCalled())
      const csvCalls = seen.filter((q) => q.get('format') === 'csv')
      expect(csvCalls).toHaveLength(2)
      expect(csvCalls[0].get('action')).toBe('work_item_gate')
      expect(csvCalls[1].get('before')).toBe('aud_1')
      expect(await created[0].text()).toBe('id,ts\naud_1,t1\naud_2,t2\n')
      click.mockRestore()
    })
  })
})
