import { act, render as renderComponent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { groupSuggestions } from '@/features/advisory/lists'
import { formatUsd } from '@/shell/format'
import { TooltipProvider } from '@/ui'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { TourProvider } from '@/features/advisory/tour/TourProvider'
import DashboardScreen from '../DashboardScreen'
import { ReviewScoresInline } from '../ItemBits'

const ROUTE = '/p/billing-engine-v2'
const render = (route = ROUTE) => renderApp(<TourProvider><DashboardScreen /></TourProvider>, { route, path: '/p/:repo' })
const statusButton = (status: string) => screen.getByRole('button', { name: new RegExp(`^${status}`) })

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

/** Record POSTs to work item actions. */
function capturePosts() {
  const calls: { path: string; body: unknown }[] = []
  server.use(
    http.post(`${DEMO_URL}/repos/:repo/work-items/:key/:action`, async ({ request, params }) => {
      const text = await request.text()
      calls.push({ path: `${String(params.key)}/${String(params.action)}`, body: text ? JSON.parse(text) : null })
      return HttpResponse.json(fixtures.workItems.find((i) => i.key === params.key))
    }),
  )
  return calls
}

const table = () => screen.findByRole('table', { name: 'Work item queue' })
const kpis = () => screen.findByRole('toolbar', { name: 'Filter work items by status' })

afterEach(() => vi.restoreAllMocks())

describe('DashboardScreen (desktop)', () => {
  it('renders when an older server omits the blocked count', async () => {
    const { blocked: _blocked, ...counts } = fixtures.repoDashboard.counts
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/dashboard`, () =>
        HttpResponse.json({ ...fixtures.repoDashboard, counts }),
      ),
    )
    render()
    await waitFor(() => expect(statusButton('Pending')).toHaveTextContent(String(counts.pending.total)))
    expect(screen.queryByText('Something went wrong')).not.toBeInTheDocument()
    expect(statusButton('Blocked')).toHaveTextContent('0')
  })

  it('renders status counts and spend without a separate Action needed panel', async () => {
    render()
    const visibleCount = fixtures.workItems.filter((item) => item.status !== 'completed').length
    expect(await screen.findByRole('heading', { level: 1, name: 'billing-engine-v2' })).toBeInTheDocument()
    await waitFor(() => expect(statusButton('Pending')).toBeInTheDocument())
    expect(statusButton('Needs Attention')).toBeInTheDocument()
    expect(screen.queryByRole('toolbar', { name: 'Filter work items by status' })).not.toBeInTheDocument()
    expect(screen.getByTestId('repo-spend')).toHaveTextContent(formatUsd(fixtures.repoDashboard.spend_usd))
    expect(statusButton('Pending')).toHaveAttribute('aria-pressed', 'true')
    expect(statusButton('Completed')).toHaveAttribute('aria-pressed', 'false')

    expect(screen.queryByRole('region', { name: 'Action needed' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Needs your attention' })).not.toBeInTheDocument()

    const rows = within(await table()).getAllByRole('row')
    await waitFor(() =>
      expect(within(rows[0].closest('table')!).getAllByRole('row')).toHaveLength(visibleCount + 1),
    )
    expect(within(await table()).getByRole('button', { name: 'Review Plan CB-6' })).toBeInTheDocument()
  })

  it('shows an initial queue error instead of skeletons and retries successfully', async () => {
    const user = userEvent.setup()
    let requests = 0
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () => {
        requests += 1
        return requests === 1
          ? HttpResponse.json({ detail: 'Unavailable' }, { status: 503 })
          : HttpResponse.json(fixtures.workItems)
      }),
    )

    render()

    expect(await screen.findByRole('heading', { name: "Can't load work items" })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Unavailable')
    expect(screen.queryByRole('table', { name: 'Work item queue' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await table()).toBeVisible()
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  })

  it('shows the queue error on the mobile companion', async () => {
    mockViewport(true)
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
        HttpResponse.json({ detail: 'Unavailable' }, { status: 503 }),
      ),
    )

    render()

    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Work items' })).not.toBeInTheDocument()
  })

  it('retains stale rows and retry after a failed filtered refresh', async () => {
    const user = userEvent.setup()
    const staleItem = fixtures.workItems.find((item) => item.status !== 'completed' && !item.archived)!
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, ({ request }) =>
        new URL(request.url).searchParams.get('type') === 'bug'
          ? HttpResponse.json({ detail: 'Unavailable' }, { status: 503 })
          : HttpResponse.json(fixtures.workItems),
      ),
    )

    render()
    expect(await screen.findByText(staleItem.title)).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Bugs' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable')
    expect(screen.getByText(staleItem.title)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled()

    await user.click(screen.getByRole('button', { name: 'Try again' }))

    await waitFor(() => expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled())
    expect(screen.getByRole('alert')).toHaveTextContent('Unavailable')
    expect(screen.getByText(staleItem.title)).toBeInTheDocument()
  })

  it('does not show an empty state after a failed refresh of an empty queue', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, ({ request }) =>
        new URL(request.url).searchParams.get('type') === 'bug'
          ? HttpResponse.json({ detail: 'Unavailable' }, { status: 503 })
          : HttpResponse.json([]),
      ),
    )

    render()
    expect(await screen.findByText('No work items yet')).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Bugs' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable')
    expect(screen.queryByText('No work items match')).not.toBeInTheDocument()
    expect(screen.queryByText('No work items yet')).not.toBeInTheDocument()
  })

  it('starts collapsed, expands and collapses the spend breakdown, and follows the date range', async () => {
    const user = userEvent.setup()
    const requested: string[] = []
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/dashboard`, () =>
        HttpResponse.json({ ...fixtures.repoDashboard, spend_usd: 0.913862695 }),
      ),
      http.get(`${DEMO_URL}/repos/:repo/spend`, ({ request }) => {
        requested.push(new URL(request.url).searchParams.get('since') ?? '')
        return HttpResponse.json({
          spend_usd: 0.913862695, intention_foundation_usd: 0.63126,
          work_items_usd: 0.282602695, other_usd: 0,
        })
      }),
    )
    const { router } = render()
    const breakdown = await screen.findByRole('region', { name: 'Project spend' })
    expect(within(breakdown).getByTestId('repo-spend')).toHaveTextContent('$0.91')
    const expand = within(breakdown).getByRole('button', { name: 'Expand spend breakdown' })
    expect(expand).toHaveAttribute('aria-expanded', 'false')
    expect(requested).toHaveLength(0)
    expect(within(breakdown).queryByText('Intention & Foundation')).not.toBeInTheDocument()
    await user.click(expand)
    expect(within(breakdown).getByRole('button', { name: 'Collapse spend breakdown' })).toHaveAttribute('aria-expanded', 'true')
    expect((await within(breakdown).findByText('Intention & Foundation')).nextElementSibling).toHaveTextContent('$0.63')
    expect(within(breakdown).getByText('Work items').nextElementSibling).toHaveTextContent('$0.28')
    expect(within(breakdown).queryByText('Other project activity')).not.toBeInTheDocument()
    expect(requested).toHaveLength(1)
    await user.click(within(breakdown).getByRole('button', { name: 'Collapse spend breakdown' }))
    expect(within(breakdown).getByRole('button', { name: 'Expand spend breakdown' })).toHaveAttribute('aria-expanded', 'false')
    expect(within(breakdown).getByText('Intention & Foundation')).not.toBeVisible()
    expect(within(breakdown).getByTestId('repo-spend')).toHaveTextContent('$0.91')

    await act(async () => { await router.navigate(`${ROUTE}?since=30d`) })
    expect(requested).toHaveLength(1)
    await user.click(await screen.findByRole('button', { name: 'Expand spend breakdown' }))
    await waitFor(() => expect(requested).toHaveLength(2))
    expect(requested[1]).not.toBe(requested[0])
    expect(within(await screen.findByRole('region', { name: 'Project spend' })).getByText('Spend · Last 30 days')).toBeInTheDocument()
  })

  it('shows other project activity when it has a cost', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/spend`, () => HttpResponse.json({
        spend_usd: 0.95, intention_foundation_usd: 0.63,
        work_items_usd: 0.28, other_usd: 0.04,
      })),
    )
    render()
    const breakdown = await screen.findByRole('region', { name: 'Project spend' })
    await user.click(within(breakdown).getByRole('button', { name: 'Expand spend breakdown' }))
    expect((await within(breakdown).findByText('Other project activity')).nextElementSibling).toHaveTextContent('$0.04')
  })

  it('shows spend breakdown failures rather than empty totals on mobile', async () => {
    mockViewport(true)
    const user = userEvent.setup()
    server.use(http.get(`${DEMO_URL}/repos/:repo/spend`, () => HttpResponse.json({ detail: 'Unavailable' }, { status: 500 })))
    render()
    const breakdown = await screen.findByRole('region', { name: 'Project spend' })
    await user.click(within(breakdown).getByRole('button', { name: 'Expand spend breakdown' }))
    expect(await within(breakdown).findByRole('alert')).toHaveTextContent("Couldn't load spend breakdown")
  })

  it('guides only tour-eligible rows from the table using the existing item tour', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
        HttpResponse.json(
          fixtures.workItems.map((item) =>
            item.key === 'CB-6'
              ? { ...item, waiting_for: { kind: 'questions', step_id: 'clarify', role: 'member' } }
              : item,
          ),
        ),
      ),
    )
    const user = userEvent.setup()
    const { router } = render()
    const queue = await table()
    expect(await within(queue).findByRole('button', { name: 'Review Plan CB-7' })).toBeInTheDocument()
    // Guide me lives in the row menu, and only on rows that have a tour.
    await user.click(within(queue).getByRole('button', { name: 'More actions for CB-6' }))
    expect(screen.queryByRole('menuitem', { name: 'Guide me' })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')
    await user.click(within(queue).getByRole('button', { name: 'More actions for CB-7' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Guide me' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`${ROUTE}/items/CB-7`))
  })

  it('toggles statuses independently and keeps the date range in the URL', async () => {
    const user = userEvent.setup()
    const { router } = render(`${ROUTE}?since=30d`)
    await user.click(statusButton('Pending'))
    await user.click(statusButton('Completed'))
    await waitFor(() => {
      const params = new URLSearchParams(router.state.location.search)
      expect(params.getAll('status')).toContain('completed')
      expect(params.getAll('status')).not.toContain('pending')
    })
    expect(router.state.location.search).toContain('since=30d')
    const t = await table()
    const pending = fixtures.workItems.find((item) => item.status === 'pending')!
    const completed = fixtures.workItems.find((item) => item.status === 'completed')!
    await waitFor(() => expect(within(t).queryByText(pending.title)).not.toBeInTheDocument())
    expect(await within(t).findByText(completed.title)).toBeInTheDocument()

    await user.click(statusButton('Pending'))
    await user.click(statusButton('Completed'))
    await waitFor(() => expect(router.state.location.search).not.toContain('status='))
    expect(router.state.location.search).toContain('since=30d')
  })

  it('filters to Action needed independently of status and preserves both URL filters', async () => {
    const user = userEvent.setup()
    const expected = groupSuggestions(
      [{ repo: 'billing-engine-v2', items: fixtures.workItems }],
      fixtures.me,
    ).forYou.map((row) => row.item.key)
    const { router } = render(`${ROUTE}?since=30d&status=needs_attention`)
    const queue = await table()

    await user.click(await screen.findByRole('switch', { name: /^Action needed \(\d+\)$/ }))

    await waitFor(() => {
      expect(router.state.location.search).toContain('forYou=1')
      expect(new URLSearchParams(router.state.location.search).getAll('status')).toContain('needs_attention')
      expect(router.state.location.search).toContain('since=30d')
      const keys = within(queue)
        .getAllByRole('row')
        .slice(1)
        .map((row) => row.getAttribute('data-key'))
        .filter((key): key is string => key !== null)
      expect(keys).toHaveLength(expected.length)
      expect(new Set(keys)).toEqual(new Set(expected))
    })
  })

  it('shows the Action needed count and enables every status with actionable items', async () => {
    const user = userEvent.setup()
    const actionableItems = groupSuggestions(
      [{ repo: 'billing-engine-v2', items: fixtures.workItems }],
      fixtures.me,
    ).forYou
    const actionableStatuses = [...new Set(actionableItems.map((row) => row.item.status))]
    const { router } = render(`${ROUTE}?status=pending`)
    const toggle = await screen.findByRole('switch', { name: /^Action needed \(\d+\)$/ })
    expect(toggle).toHaveAccessibleName(`Action needed (${actionableItems.length})`)
    await user.click(toggle)

    await waitFor(() => {
      const selectedStatuses = new URLSearchParams(router.state.location.search).getAll('status')
      expect(selectedStatuses).toContain('pending')
      for (const status of actionableStatuses) expect(selectedStatuses).toContain(status)
      expect(router.state.location.search).toContain('forYou=1')
    })
  })

  it('shows completed items only when the Completed status is enabled', async () => {
    const user = userEvent.setup()
    const completed = fixtures.workItems.find((item) => item.status === 'completed')!
    render()
    const t = await table()
    const toggle = statusButton('Completed')
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    expect(within(t).queryByText(completed.title)).not.toBeInTheDocument()

    await user.click(toggle)
    expect(await within(t).findByText(completed.title)).toBeInTheDocument()

    await user.click(toggle)
    await waitFor(() => expect(within(t).queryByText(completed.title)).not.toBeInTheDocument())
  })

  it('shows compact review scores in a dedicated Review Scores column only for completed Features', async () => {
    const items = fixtures.workItems.map((item) => {
      if (item.key === 'CB-1') {
        return {
          ...item,
          review_scores: {
            code_quality: 39,
            overall_risk: 40,
            blast_radius: 59,
            production_disruption: 60,
          },
        }
      }
      if (item.key === 'CB-3') {
        return {
          ...item,
          review_scores: {
            code_quality: 60,
            overall_risk: 39,
            blast_radius: 0,
            production_disruption: 100,
          },
        }
      }
      if (item.key === 'CB-2' || item.key === 'CB-6') {
        return {
          ...item,
          review_scores: {
            code_quality: 90,
            overall_risk: 10,
          },
        }
      }
      return item
    })
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json(items)))
    const user = userEvent.setup()
    render()
    const queue = await table()
    await waitFor(() => expect(queue).not.toHaveAttribute('aria-busy', 'true'))
    const headers = within(queue).getAllByRole('columnheader').map((header) => header.textContent?.trim())
    expect(headers.slice(0, 2)).toEqual(['Work Item', 'Review Scores'])
    expect(within(queue).getByRole('columnheader', { name: 'Review Scores' })).not.toHaveClass('hidden')

    const activeFeatureRow = within(queue).getByText('Multi-currency invoices').closest('tr')!
    expect(within(activeFeatureRow).queryByRole('group', { name: /Review scores/ })).not.toBeInTheDocument()
    expect(within(activeFeatureRow).getAllByRole('cell')[1]).toBeEmptyDOMElement()

    await user.click(statusButton('Completed'))
    const featureRow = within(queue).getByText('Prorate plan upgrades mid-cycle').closest('tr')!
    const scores = within(featureRow).getByRole('group', { name: 'Review scores for CB-1' })
    const featureCells = within(featureRow).getAllByRole('cell')
    expect(featureCells[1]).toContainElement(scores)
    expect(featureCells[0]).not.toContainElement(scores)
    expect(scores).toHaveTextContent('Q39')
    expect(scores).toHaveTextContent('R40')
    expect(scores).toHaveTextContent('B59')
    expect(scores).toHaveTextContent('D60')
    expect(within(scores).getByRole('button', { name: 'Code quality score 39' })).toHaveClass('text-critical-ink', 'bg-critical-surface')
    expect(within(scores).getByRole('button', { name: 'Overall risk score 40' })).toHaveClass('text-attention-ink', 'bg-attention-tint')
    expect(within(scores).getByRole('button', { name: 'Blast radius score 59' })).toHaveClass('text-attention-ink', 'bg-attention-tint')
    expect(within(scores).getByRole('button', { name: 'Production disruption score 60' })).toHaveClass('text-critical-ink', 'bg-critical-surface')

    const betterFeatureRow = within(queue).getByText('Webhook signature verification (HMAC-SHA256)').closest('tr')!
    const betterScores = within(betterFeatureRow).getByRole('group', { name: 'Review scores for CB-3' })
    expect(within(betterScores).getByRole('button', { name: 'Code quality score 60' })).toHaveClass('text-positive-ink', 'bg-positive-tint')
    expect(within(betterScores).getByRole('button', { name: 'Overall risk score 39' })).toHaveClass('text-positive-ink', 'bg-positive-tint')
    expect(within(betterScores).getByRole('button', { name: 'Blast radius score 0' })).toHaveClass('text-positive-ink', 'bg-positive-tint')
    expect(within(betterScores).getByRole('button', { name: 'Production disruption score 100' })).toHaveClass('text-critical-ink', 'bg-critical-surface')
    expect(within(betterScores).queryByText('Unit')).not.toBeInTheDocument()

    const bugRow = within(queue).getByText('Invoice PDF shows the wrong VAT total for EU customers').closest('tr')!
    expect(within(bugRow).queryByRole('group', { name: /Review scores/ })).not.toBeInTheDocument()
    expect(within(bugRow).getAllByRole('cell')[1]).toBeEmptyDOMElement()
  })

  it('omits unavailable metrics from partial review scores', () => {
    renderComponent(
      <TooltipProvider>
        <ReviewScoresInline
          itemKey="CB-19"
          scores={{ code_quality: 80, overall_risk: 20 }}
        />
      </TooltipProvider>,
    )
    const scores = screen.getByRole('group', { name: 'Review scores for CB-19' })
    expect(scores).toHaveClass('flex-nowrap')
    expect(within(scores).getByRole('button', { name: 'Code quality score 80' })).toBeInTheDocument()
    expect(within(scores).getByRole('button', { name: 'Overall risk score 20' })).toBeInTheDocument()
    expect(within(scores).queryByRole('button', { name: /Blast radius/ })).not.toBeInTheDocument()
    expect(within(scores).queryByRole('button', { name: /Production disruption/ })).not.toBeInTheDocument()
  })

  it('keeps all review score cells on one line', () => {
    renderComponent(
      <TooltipProvider>
        <ReviewScoresInline
          itemKey="CB-19"
          scores={{ code_quality: 80, overall_risk: 20, blast_radius: 10, production_disruption: 5 }}
        />
      </TooltipProvider>,
    )
    const scores = screen.getByRole('group', { name: 'Review scores for CB-19' })
    expect(scores).toHaveClass('flex-nowrap')
    for (const cell of within(scores).getAllByRole('button')) {
      expect(cell).toHaveClass('whitespace-nowrap')
    }
  })

  it('shows each review score description on score-cell hover and focus', async () => {
    const item = fixtures.workItems.find((candidate) => candidate.key === 'CB-1')!
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
      HttpResponse.json(fixtures.workItems.map((candidate) =>
        candidate.key === item.key
          ? {
              ...candidate,
              review_scores: {
                code_quality: 86,
                overall_risk: 22,
                blast_radius: 35,
                production_disruption: 18,
              },
            }
          : candidate,
      )),
    ))
    const user = userEvent.setup()
    render(`${ROUTE}?status=completed`)
    const queue = await table()
    await within(queue).findByText(item.title)
    const row = within(queue).getByText(item.title).closest('tr')!
    const descriptions = [
      ['Code quality score 86', 'Code quality', 'Overall quality across correctness, readability, architecture, security, and performance. Higher is better.'],
      ['Overall risk score 22', 'Overall risk', 'Likelihood and impact of material defects in the reviewed change. Higher is worse.'],
      ['Blast radius score 35', 'Blast radius', 'Plausible scope of consumers, data, or services affected if the change fails. Higher is worse.'],
      ['Production disruption score 18', 'Production disruption', 'Plausible likelihood and severity of operational disruption if the change is released. Higher is worse.'],
    ] as const
    const scoreButtons = descriptions.map(([name, label, description]) => {
      const button = within(row).getByRole('button', { name })
      expect(button).toHaveClass('pointer-coarse:min-h-11', 'pointer-coarse:min-w-11')
      return { button, label, description }
    })
    for (const [index, { button, label, description }] of scoreButtons.entries()) {
      if (index > 0) {
        await user.keyboard('{Escape}')
        await waitFor(() => expect(screen.queryByRole('tooltip')).not.toBeInTheDocument())
      }
      await user.hover(button)
      await waitFor(() => {
        expect(screen.getByRole('tooltip')).toHaveTextContent(label)
        expect(screen.getByRole('tooltip')).toHaveTextContent(description)
      })
    }

    const riskInfo = scoreButtons[1]!.button
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('tooltip')).not.toBeInTheDocument())
    await act(async () => riskInfo.focus())
    await waitFor(() => expect(screen.getByRole('tooltip')).toHaveTextContent(scoreButtons[1]!.description))
  })

  it('archives a pending item, hides it by default, and restores it from the Archived filter', async () => {
    let archived = false
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/dashboard`, () =>
        HttpResponse.json({
          ...fixtures.repoDashboard,
          counts: {
            ...fixtures.repoDashboard.counts,
            pending: {
              ...fixtures.repoDashboard.counts.pending,
              total: fixtures.repoDashboard.counts.pending.total - Number(archived),
              bugs: fixtures.repoDashboard.counts.pending.bugs - Number(archived),
            },
            archived: { total: Number(archived), features: 0, bugs: Number(archived) },
          },
        }),
      ),
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
        HttpResponse.json(
          fixtures.workItems.map((item) => item.key === 'CB-22' ? { ...item, archived } : item),
        ),
      ),
      http.post(`${DEMO_URL}/repos/:repo/work-items/CB-22/archive`, () => {
        archived = true
        return HttpResponse.json({ ...fixtures.workItems.find((item) => item.key === 'CB-22'), archived })
      }),
      http.post(`${DEMO_URL}/repos/:repo/work-items/CB-22/unarchive`, () => {
        archived = false
        return HttpResponse.json({ ...fixtures.workItems.find((item) => item.key === 'CB-22'), archived })
      }),
    )
    const user = userEvent.setup()
    const { router } = render()
    const queue = await table()
    await user.click(await within(queue).findByRole('button', { name: 'More actions for CB-22' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Archive' }))
    await waitFor(() => expect(within(queue).queryByText('Duplicate emails on retry')).not.toBeInTheDocument())
    const archivedToggle = screen.getByRole('button', { name: /^Archived/ })
    await waitFor(() => expect(archivedToggle).toHaveTextContent('1'))
    expect(archivedToggle).toHaveAttribute('aria-pressed', 'false')
    await user.click(archivedToggle)
    expect(router.state.location.search).toContain('archived=1')
    expect(await within(queue).findByRole('button', { name: 'Unarchive CB-22' })).toBeInTheDocument()
    await user.click(within(queue).getByRole('button', { name: 'Unarchive CB-22' }))
    await waitFor(() => expect(within(queue).queryByRole('button', { name: 'Unarchive CB-22' })).not.toBeInTheDocument())
    expect(within(queue).getByText('Duplicate emails on retry')).toBeInTheDocument()
  })

  it('selects all statuses and clears All when one status is unchecked', async () => {
    const user = userEvent.setup()
    const { router } = render()
    const all = statusButton('All')
    expect(all).toHaveAttribute('aria-pressed', 'false')
    await waitFor(() => expect(all).toHaveTextContent(String(fixtures.workItems.length)))

    await user.click(statusButton('Archived'))
    expect(new URLSearchParams(router.state.location.search).get('archived')).toBe('1')
    await user.click(all)
    expect(all).toHaveAttribute('aria-pressed', 'true')
    expect(new URLSearchParams(router.state.location.search).getAll('status')).toEqual([
      'pending',
      'queued',
      'started',
      'stopped',
      'needs_attention',
      'completed',
      'blocked',
      'buggy',
    ])

    await user.click(all)
    expect(all).toHaveAttribute('aria-pressed', 'false')
    expect(new URLSearchParams(router.state.location.search).getAll('status')).toEqual(['none'])
    expect(new URLSearchParams(router.state.location.search).get('archived')).toBe('1')

    await user.click(all)
    await user.click(statusButton('Pending'))
    expect(statusButton('All')).toHaveAttribute('aria-pressed', 'false')
    expect(new URLSearchParams(router.state.location.search).getAll('status')).not.toContain('pending')
  })

  it('maps each status to its action in the table', async () => {
    const user = userEvent.setup()
    render()
    await user.click(statusButton('Completed'))
    const t = await table()
    expect(await within(t).findByRole('button', { name: 'Start CB-22' })).toBeInTheDocument()
    expect(within(t).getByRole('button', { name: 'Pause CB-4' })).toBeInTheDocument()
    expect(within(t).getByRole('button', { name: 'Review Plan CB-7' })).toBeInTheDocument()
    expect(within(t).getByRole('button', { name: 'Retry CB-9' })).toBeInTheDocument()
    expect(within(t).getByRole('button', { name: 'Resume CB-10' })).toBeInTheDocument()
    expect(within(t).getByRole('button', { name: 'Restart CB-11' })).toBeInTheDocument() // aborted
    expect(within(t).getByRole('button', { name: 'Relaunch CB-13' })).toBeInTheDocument()
    expect(within(t).getByRole('link', { name: 'View CB-1' })).toBeInTheDocument()
    expect(within(t).getByText('paused by local')).toBeInTheDocument()
  })

  it('sorts queue columns ascending and descending when headers are clicked', async () => {
    const sortingItems = fixtures.workItems.slice(0, 4).map((item, index) => {
      const values = [
        {
          title: 'Zulu',
          type: 'bug',
          status: 'pending',
          current_step: null,
          cost_usd: 10,
          diff: { files: 1, added: 3, removed: 7 },
        },
        {
          title: 'Alpha',
          type: 'feature',
          status: 'pending',
          current_step: 'zeta',
          cost_usd: 2,
          diff: { files: 1, added: 1, removed: 1 },
        },
        {
          title: 'Alpha',
          type: 'bug',
          status: 'started',
          current_step: 'alpha',
          cost_usd: 2,
          diff: { files: 1, added: 8, removed: 2 },
        },
        {
          title: 'Mike',
          type: 'feature',
          status: 'completed',
          current_step: null,
          cost_usd: 5,
          diff: { files: 1, added: 4, removed: 3 },
        },
      ][index]
      return { ...item, ...values }
    })
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json(sortingItems)),
    )
    const user = userEvent.setup()
    render()
    const t = await table()
    await within(t).findByText('Zulu')
    await user.click(statusButton('Completed'))
    const rowKeys = () => within(t).getAllByRole('row').slice(1).map((row) => row.getAttribute('data-key'))
    const column = (name: string) => within(t).getByRole('columnheader', { name, hidden: true })
    const titleHeader = column('Work Item')
    const titleSortButton = within(titleHeader).getByRole('button', { name: 'Work Item', hidden: true })
    expect(titleHeader).toHaveClass('p-0')
    expect(titleSortButton).toHaveClass('w-full', 'px-3', 'py-2.5')
    const sortBy = async (name: string) => user.click(within(column(name)).getByRole('button', { name, hidden: true }))

    expect(rowKeys()).toEqual(['CB-22', 'CB-21', 'CB-20', 'CB-19'])
    expect(column('Work Item')).not.toHaveAttribute('aria-sort')
    expect(column('Action').querySelector('button')).toBeNull()

    await sortBy('Status')
    expect(rowKeys()).toEqual(['CB-19', 'CB-22', 'CB-21', 'CB-20'])
    expect(column('Status')).toHaveAttribute('aria-sort', 'ascending')
    expect(column('Priority')).not.toHaveAttribute('aria-sort')

    await sortBy('Workflow Stage')
    expect(rowKeys()).toEqual(['CB-22', 'CB-20', 'CB-19', 'CB-21'])
    expect(column('Workflow Stage')).toHaveAttribute('aria-sort', 'ascending')
    expect(within(t).getByText('done')).toBeInTheDocument()

    await sortBy('Est. Cost')
    expect(rowKeys()).toEqual(['CB-21', 'CB-20', 'CB-19', 'CB-22'])
    expect(column('Est. Cost')).toHaveAttribute('aria-sort', 'ascending')

    await sortBy('Diff')
    expect(rowKeys()).toEqual(['CB-21', 'CB-19', 'CB-22', 'CB-20'])
    expect(column('Diff')).toHaveAttribute('aria-sort', 'ascending')

    await sortBy('Work Item')
    expect(rowKeys()).toEqual(['CB-21', 'CB-20', 'CB-19', 'CB-22'])
    expect(column('Work Item')).toHaveAttribute('aria-sort', 'ascending')
    await sortBy('Work Item')
    expect(rowKeys()).toEqual(['CB-22', 'CB-19', 'CB-21', 'CB-20'])
    expect(column('Work Item')).toHaveAttribute('aria-sort', 'descending')
  })

  it('sorts priority by rank while keeping equal-priority items stable', async () => {
    const priorities = ['P2', 'P0', 'P1', 'P1'] as const
    const sortingItems = fixtures.workItems.slice(0, priorities.length).map((item, index) => ({
      ...item,
      priority: priorities[index] ?? 'P2',
      status: 'pending',
    }))
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json(sortingItems)),
    )
    const user = userEvent.setup()
    render()
    const t = await table()
    await within(t).findByText(sortingItems[0].title)

    const column = within(t).getByRole('columnheader', { name: 'Priority', hidden: true })
    const sortButton = within(column).getByRole('button', { name: 'Priority', hidden: true })
    const rowKeys = () => within(t).getAllByRole('row').slice(1).map((row) => row.getAttribute('data-key'))
    const [p2, p0, p1a, p1b] = sortingItems

    await user.click(sortButton)
    expect(column).toHaveAttribute('aria-sort', 'ascending')
    expect(rowKeys()).toEqual([p0.key, p1a.key, p1b.key, p2.key])
    const p0Row = within(t).getAllByRole('row').find((row) => row.getAttribute('data-key') === p0.key)!
    expect(within(p0Row).getAllByText('P0')).toHaveLength(1)

    await user.click(sortButton)
    expect(column).toHaveAttribute('aria-sort', 'descending')
    expect(rowKeys()).toEqual([p2.key, p1a.key, p1b.key, p0.key])
  })

  it('searches by key or title on the server', async () => {
    const user = userEvent.setup()
    render()
    const t = await table()
    await within(t).findByText('Export orders to CSV')
    await user.type(screen.getByRole('searchbox', { name: 'Search work items' }), 'dunning')
    await waitFor(() => expect(within(t).queryByText('Export orders to CSV')).not.toBeInTheDocument())
    expect(within(t).getByText('Dunning emails for failed payments')).toBeInTheDocument()
  })

  it('Start calls POST …/start and confirms with a toast', async () => {
    const calls = capturePosts()
    const user = userEvent.setup()
    render()
    await user.click(await within(await table()).findByRole('button', { name: 'Start CB-22' }))
    await waitFor(() => expect(calls).toContainEqual(expect.objectContaining({ path: 'CB-22/start' })))
    expect(await screen.findByText('CB-22 started')).toBeInTheDocument()
  })

  it('removes a queued item without deleting or starting it', async () => {
    const queued = { ...fixtures.workItems.find((item) => item.key === 'CB-22')!, status: 'queued', queued: true }
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json([queued])),
    )
    const calls = capturePosts()
    const user = userEvent.setup()
    render()
    const t = await table()
    await user.click(await within(t).findByRole('button', { name: 'More actions for CB-22' }))
    await user.click(screen.getByRole('menuitem', { name: 'Remove from Queue' }))
    await waitFor(() => expect(calls).toContainEqual({ path: 'CB-22/remove-from-queue', body: {} }))
    expect(await screen.findByText('CB-22 removed from queue')).toBeInTheDocument()
  })

  it('Review Plan opens the gate modal and Approve sends the choice and note', async () => {
    const calls = capturePosts()
    const user = userEvent.setup()
    render()
    await user.click(await within(await table()).findByRole('button', { name: 'Review Plan CB-7' }))
    const dialog = await screen.findByRole('dialog', { name: 'Review plan · CB-7' })
    expect(
      await within(dialog).findByText(
        'Review the clarifications in specs/007-business-customers-can-upload/spec.md before planning.',
      ),
    ).toBeInTheDocument()
    // The step's real on_reject, from the workflow definition.
    expect(await within(dialog).findByText('on_reject: abort')).toBeInTheDocument()
    expect(within(dialog).getByRole('link', { name: 'Open full review →' })).toHaveAttribute(
      'href',
      '/p/billing-engine-v2/items/CB-7',
    )
    await user.type(within(dialog).getByRole('textbox', { name: /Note/ }), 'Use the ECB rate')
    await user.click(within(dialog).getByRole('button', { name: 'Approve & Plan' }))
    await waitFor(() =>
      expect(calls).toContainEqual({ path: 'CB-7/gate', body: { choice: 'approve', note: 'Use the ECB rate' } }),
    )
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('shows the shared gate evidence and opens a changed file in the viewer', async () => {
    const cb7 = fixtures.workItems.find((i) => i.key === 'CB-7')!
    const clarifyRun = fixtures.runGate.steps.find((step) => step.step_id === 'clarify-run')!
    const clarifyChanges = fixtures.changes.steps.find((step) => step.step_id === 'clarify-run')!
    const path = clarifyChanges.files[0].path
    const summary = 'Resolved the invoice treatment and documented the decision.'
    const event = {
      seq: 100,
      ts: '2026-12-03T09:07:26Z',
      run_id: cb7.run_id,
      type: 'engine_event',
      exec_id: clarifyRun.exec_id,
      hook_exec_id: null,
      event: { kind: 'message', text: summary },
    }
    server.use(
      http.get(`${DEMO_URL}/runs/${cb7.run_id}`, () => HttpResponse.json({
        ...fixtures.runGate,
        id: cb7.run_id,
        waiting: {
          ...fixtures.runGate.waiting,
          questions: [{
            id: 'handoff-1', kind: 'handoff', question: 'Confirm reverse-charge wording with Finance.',
            approver: 'Finance lead', options: [], document: null, recommended: null,
            free_text: false, answer: null,
          }],
        },
      })),
      http.get(`${DEMO_URL}/runs/${cb7.run_id}/events`, ({ request }) => {
        const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
        const events = after ? [] : [event]
        return HttpResponse.json({
          run_id: cb7.run_id,
          events,
          next: events.length ? event.seq : after,
        })
      }),
      http.get(`${DEMO_URL}/runs/${cb7.run_id}/changes`, () => HttpResponse.json({
        ...fixtures.changes,
        run_id: cb7.run_id,
        steps: [{ ...clarifyChanges, exec_id: clarifyRun.exec_id, run_id: cb7.run_id }],
      })),
      http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files/content`, ({ request }) => {
        const filePath = new URL(request.url).searchParams.get('path') ?? ''
        return HttpResponse.json({
          path: filePath, source: 'worktree', size: 23, binary: false, truncated: false, text: '# Review evidence\n',
        })
      }),
    )
    const user = userEvent.setup()
    render()
    await user.click(await within(await table()).findByRole('button', { name: 'Review Plan CB-7' }))
    const dialog = await screen.findByRole('dialog', { name: 'Review plan · CB-7' })
    expect(await within(dialog).findByText(summary)).toBeInTheDocument()
    expect(within(dialog).getByText('Approving continues the run.')).toBeInTheDocument()
    expect(within(dialog).getByText('Rejecting aborts the run.')).toBeInTheDocument()
    expect(within(dialog).getByText('Confirm reverse-charge wording with Finance.')).toBeInTheDocument()
    expect(within(dialog).getByText('Approver: Finance lead')).toBeInTheDocument()
    await user.click(await within(dialog).findByRole('button', { name: `Open ${path}` }))
    const sheet = await screen.findByRole('dialog', { name: path })
    expect(await within(sheet).findByRole('heading', { name: 'Review evidence' })).toBeVisible()
  })

  it('opens the full review instead of approving all skills from the dashboard', async () => {
    const cb7 = fixtures.workItems.find((i) => i.key === 'CB-7')!
    const waiting = { kind: 'gate', step_id: 'skills-gate', role: 'tech_lead' as const }
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
        HttpResponse.json(fixtures.workItems.map((i) => (i.key === 'CB-7' ? { ...i, waiting_for: waiting } : i))),
      ),
      http.get(`${DEMO_URL}/runs/${cb7.run_id}`, () =>
        HttpResponse.json({
          ...fixtures.runGate,
          waiting: { ...fixtures.runGate.waiting, step_id: 'skills-gate', options: ['reject', 'install'] },
        }),
      ),
    )
    const calls = capturePosts()
    const user = userEvent.setup()
    const { router } = render()
    await user.click(await within(await table()).findByRole('button', { name: 'Review Plan CB-7' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/p/billing-engine-v2/items/CB-7'))
    expect(screen.queryByRole('dialog', { name: 'Review plan · CB-7' })).not.toBeInTheDocument()
    expect(calls).toEqual([])
  })

  it('offers Start, not Retry, for a refused start; no Abort or Resume once aborted', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
        HttpResponse.json(
          fixtures.workItems.map((i) =>
            i.key === 'CB-21'
              ? { ...i, status: 'needs_attention', start_error: 'No test command', reason: 'No test command' }
              : i,
          ),
        ),
      ),
    )
    const user = userEvent.setup()
    render()
    await user.click(statusButton('Completed'))
    const t = await table()
    expect(await within(t).findByRole('button', { name: 'Start CB-21' })).toBeInTheDocument()
    expect(within(t).queryByRole('button', { name: 'Retry CB-21' })).not.toBeInTheDocument()

    await user.click(within(t).getByRole('button', { name: 'More actions for CB-11' }))
    expect(await screen.findByRole('menuitem', { name: 'Inspect' })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Abort…' })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(within(t).queryByRole('button', { name: 'Resume CB-11' })).not.toBeInTheDocument()

    // A buggy item can still be aborted (its run failed).
    await user.click(within(t).getByRole('button', { name: 'More actions for CB-13' }))
    expect(await screen.findByRole('menuitem', { name: 'Abort…' })).toBeInTheDocument()
  })

  it('Abort needs a reason', async () => {
    const calls = capturePosts()
    const user = userEvent.setup()
    render()
    await user.click(await within(await table()).findByRole('button', { name: 'More actions for CB-4' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Abort…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Abort CB-4?' })
    await user.click(within(dialog).getByRole('button', { name: 'Abort CB-4' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Give a reason to abort')
    expect(calls).toHaveLength(0)
    await user.type(within(dialog).getByRole('textbox', { name: /Reason/ }), 'Wrong approach')
    await user.click(within(dialog).getByRole('button', { name: 'Abort CB-4' }))
    await waitFor(() => expect(calls).toContainEqual({ path: 'CB-4/abort', body: { reason: 'Wrong approach' } }))
  })

  it.each([false, true])('lets a member complete a blocked item from More actions (mobile: %s)', async (mobile) => {
    if (mobile) mockViewport(true)
    const source = fixtures.workItems.find((item) => item.key === 'CB-13')!
    const blocked = { ...source, status: 'blocked' as const }
    let completed = false
    const calls: { path: string; body: unknown }[] = []
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
        HttpResponse.json(
          fixtures.workItems.map((item) =>
            item.key === blocked.key ? { ...blocked, status: completed ? 'completed' : 'blocked' } : item,
          ),
        ),
      ),
      http.post(`${DEMO_URL}/repos/:repo/work-items/:key/complete`, async ({ params, request }) => {
        calls.push({
          path: `${String(params.key)}/complete`,
          body: await request.json(),
        })
        completed = true
        return HttpResponse.json({ ...blocked, status: 'completed' })
      }),
    )
    const user = userEvent.setup()
    render()
    await user.click(statusButton('Completed'))
    const surface = mobile ? await screen.findByRole('list', { name: 'Work items' }) : await table()
    const blockedRow = () => {
      const action = within(surface).getByRole('button', { name: 'More actions for CB-13' })
      return action.closest<HTMLElement>('[data-key="CB-13"]')!
    }

    await user.click(within(surface).getByRole('button', { name: 'More actions for CB-22' }))
    expect(screen.queryByRole('menuitem', { name: 'Mark Completed' })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')

    expect(within(blockedRow()).getByRole('button', { name: 'Retry verification CB-13' })).toBeInTheDocument()
    await user.click(within(blockedRow()).getByRole('button', { name: 'More actions for CB-13' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Mark Completed' }))
    const dialog = await screen.findByRole('dialog', { name: 'Mark CB-13 completed?' })
    await user.click(within(dialog).getByRole('button', { name: 'Mark Completed' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Give a reason to complete')
    expect(calls).toHaveLength(0)
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(calls).toHaveLength(0)

    await user.click(within(blockedRow()).getByRole('button', { name: 'More actions for CB-13' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Mark Completed' }))
    const confirm = await screen.findByRole('dialog', { name: 'Mark CB-13 completed?' })
    await user.type(within(confirm).getByRole('textbox', { name: /Reason/ }), 'verification waived')
    await user.click(within(confirm).getByRole('button', { name: 'Mark Completed' }))
    await waitFor(() =>
      expect(calls).toContainEqual({ path: 'CB-13/complete', body: { reason: 'verification waived' } }),
    )
    await waitFor(() => expect(within(blockedRow()).getByText('Completed')).toBeInTheDocument())
    await user.click(within(blockedRow()).getByRole('button', { name: 'More actions for CB-13' }))
    expect(screen.queryByRole('menuitem', { name: 'Mark Completed' })).not.toBeInTheDocument()
  })

  it('offers Edit and Delete only on pending items; Delete asks first', async () => {
    let deleted = ''
    server.use(
      http.delete(`${DEMO_URL}/repos/:repo/work-items/:key`, ({ params }) => {
        deleted = String(params.key)
        return HttpResponse.json({ deleted: true })
      }),
    )
    const user = userEvent.setup()
    render()
    await user.click(statusButton('Completed'))
    const t = await table()
    await user.click(await within(t).findByRole('button', { name: 'More actions for CB-1' }))
    expect(await screen.findByRole('menuitem', { name: 'Inspect' })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Delete…' })).not.toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Abort…' })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')

    await user.click(within(t).getByRole('button', { name: 'More actions for CB-22' }))
    expect(await screen.findByRole('menuitem', { name: 'Edit' })).toBeInTheDocument()
    await user.click(screen.getByRole('menuitem', { name: 'Delete…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Delete CB-22?' })
    expect(deleted).toBe('')
    await user.click(within(dialog).getByRole('button', { name: 'Delete CB-22' }))
    await waitFor(() => expect(deleted).toBe('CB-22'))
  })

  it('a Member sees Approve disabled with the reason', async () => {
    server.use(
      http.get(`${DEMO_URL}/me`, () =>
        HttpResponse.json({ ...fixtures.me, admin: false, repos: { 'billing-engine-v2': 'member' } }),
      ),
    )
    const user = userEvent.setup()
    render()
    const t = await table()
    // Member may still work: Start is enabled.
    await waitFor(() => expect(within(t).getByRole('button', { name: 'Start CB-22' })).toBeEnabled())
    await user.click(within(t).getByRole('button', { name: 'Review Plan CB-7' }))
    const dialog = await screen.findByRole('dialog', { name: 'Review plan · CB-7' })
    expect(within(dialog).getByRole('button', { name: 'Approve & Plan' })).toBeDisabled()
    expect(within(dialog).getByRole('button', { name: 'Reject (Abort)' })).toBeDisabled()
    expect(within(dialog).getByText('Approving needs the Tech lead role on billing-engine-v2')).toBeInTheDocument()
  })
})

describe('DashboardScreen (mobile)', () => {
  it('shows archived cards only when selected and offers Unarchive', async () => {
    mockViewport(true)
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () =>
        HttpResponse.json(
          fixtures.workItems.map((item) => item.key === 'CB-22' ? { ...item, archived: true } : item),
        ),
      ),
    )
    render()
    const cards = await screen.findByRole('list', { name: 'Work items' })
    expect(within(cards).queryByText('Duplicate emails on retry')).not.toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole('button', { name: /^Archived/ }))
    expect(await within(cards).findByRole('button', { name: 'Unarchive CB-22' })).toBeInTheDocument()
    expect(within(cards).getByText('Was Pending')).toBeInTheDocument()
  })

  it('toggles completed work item cards independently from other statuses', async () => {
    mockViewport(true)
    const user = userEvent.setup()
    const completed = fixtures.workItems.find((item) => item.status === 'completed')!
    const pending = fixtures.workItems.find((item) => item.status === 'pending')!
    render()
    const cards = await screen.findByRole('list', { name: 'Work items' })
    const completedToggle = statusButton('Completed')
    const pendingToggle = statusButton('Pending')
    expect(completedToggle).toHaveAttribute('aria-pressed', 'false')
    expect(pendingToggle).toHaveAttribute('aria-pressed', 'true')
    expect(within(cards).queryByText(completed.title)).not.toBeInTheDocument()

    await user.click(completedToggle)
    expect(await within(cards).findByText(completed.title)).toBeInTheDocument()
    await user.click(pendingToggle)
    await waitFor(() => expect(within(cards).queryByText(pending.title)).not.toBeInTheDocument())
    expect(within(cards).getByText(completed.title)).toBeInTheDocument()
  })

  it('renders the status grid and work item cards, no table', async () => {
    mockViewport(true)
    const user = userEvent.setup()
    const { router } = render()
    const strip = await kpis()
    expect(within(strip).getAllByRole('button')).toHaveLength(9)
    const all = statusButton('All')
    expect(all).toHaveAttribute('aria-pressed', 'false')
    const needsAttention = within(strip).getByRole('button', { name: /^Needs Attention/ })
    expect(needsAttention).toHaveAttribute('aria-pressed', 'true')
    expect(needsAttention).toHaveClass('border-attention-ink')
    expect(await within(needsAttention).findByTestId('kpi-needs_attention')).toHaveClass('text-attention-ink')
    const cards = await screen.findByRole('list', { name: 'Work items' })
    expect(screen.queryByRole('heading', { name: 'Action needed' })).not.toBeInTheDocument()
    expect(await within(cards).findByRole('button', { name: 'Pause Run CB-4' })).toBeInTheDocument()
    expect(within(cards).getByRole('link', { name: 'Review Clarifications CB-7' })).toHaveAttribute(
      'href',
      '/p/billing-engine-v2/items/CB-7',
    )
    expect(within(cards).getByRole('button', { name: 'Relaunch CB-13' })).toBeInTheDocument()
    expect(within(cards).getAllByText(/agent: auto/).length).toBeGreaterThan(0)
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /New \/ Import/ })).not.toBeInTheDocument()

    const pending = fixtures.workItems.find((item) => item.status === 'pending')!
    await user.click(within(strip).getByRole('button', { name: /^Pending/ }))
    await waitFor(() => {
      expect(new URLSearchParams(router.state.location.search).getAll('status')).not.toContain('pending')
      expect(within(cards).queryByText(pending.title)).not.toBeInTheDocument()
    })
    await user.click(screen.getByRole('switch', { name: /^Action needed \(\d+\)$/ }))
    await waitFor(() => {
      expect(router.state.location.search).toContain('forYou=1')
      expect(new URLSearchParams(router.state.location.search).getAll('status')).not.toContain('pending')
    })
  })
})
