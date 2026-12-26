import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { renderApp } from '@/test/render'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'

const card = () => screen.findByRole('article', { name: 'billing-engine-v2' })

describe('ProjectsScreen', () => {
  it('renders project totals when an older server omits the blocked count', async () => {
    const { blocked: _globalBlocked, ...globalCounts } = fixtures.dashboard.counts
    const { blocked: _repoBlocked, ...repoCounts } = fixtures.repoDashboard.counts
    server.use(
      http.get(`${DEMO_URL}/dashboard`, () => HttpResponse.json({ ...fixtures.dashboard, counts: globalCounts })),
      http.get(`${DEMO_URL}/repos/:repo/dashboard`, () => HttpResponse.json({ ...fixtures.repoDashboard, counts: repoCounts })),
    )
    renderApp(null, { route: '/' })
    const project = await card()
    const count = Object.values(repoCounts).reduce((sum, entry) => sum + entry.total, 0)
    expect(await within(project).findByText(`${count} items`)).toBeInTheDocument()
    expect(screen.queryByText('Something went wrong')).not.toBeInTheDocument()
  })

  it('keeps the all-projects overview above the independently scrolling project list', async () => {
    renderApp(null, { route: '/' })
    const list = await screen.findByRole('list', { name: 'Projects' })
    const main = screen.getByRole('main')
    expect(main).toHaveClass('desk:overflow-hidden')
    expect(main.firstElementChild).toHaveClass('desk:h-full')
    const kpis = screen.getByRole('complementary', { name: 'All projects KPIs' })
    expect(kpis.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(list).toHaveClass('desk:overflow-y-auto')
    expect(screen.queryByRole('region', { name: 'Action needed' })).not.toBeInTheDocument()
  })

  it('shows server-wide KPIs above the project list for the selected date range', async () => {
    renderApp(null, { route: '/?since=30d' })
    const kpis = await screen.findByRole('complementary', { name: 'All projects KPIs' })
    const activityChart = await within(kpis).findByRole('img', { name: /activity squares/ })
    expect(activityChart.closest('dl')).toBeInTheDocument()
    const projectsMetric = within(kpis).getByText('Projects').closest('div')!
    expect(within(projectsMetric).getByText(String(fixtures.repos.length))).toBeInTheDocument()
    expect(within(kpis).getByText('Action needed')).toBeInTheDocument()
    expect(within(kpis).getByText('Running')).toBeInTheDocument()
    expect(within(kpis).getByText('Completed')).toBeInTheDocument()
    expect(within(kpis).getByText('Test failures')).toBeInTheDocument()
    expect(within(kpis).queryByText('Spend')).not.toBeInTheDocument()
    expect(within(kpis).getByText('Last 30 days')).toBeInTheDocument()
  })

  it('each card carries its Action needed section, expanded with the rows visible', async () => {
    renderApp(null, { route: '/' })
    const c = await card()
    expect(await within(c).findByText('2 running · 3 done')).toBeInTheDocument()
    expect(within(c).queryByText('Pending')).not.toBeInTheDocument()
    const forYou = within(c).getByRole('region', { name: 'Action needed in billing-engine-v2' })
    const toggle = await within(forYou).findByRole('button', { name: /^Action needed\s*7$/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(within(forYou).getAllByTestId('advisory-row')).toHaveLength(7)
  })

  it('shows compact rows with actions and quiet counts, and can collapse them', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: '/' })
    const forYou = within(await card()).getByRole('region', { name: 'Action needed in billing-engine-v2' })
    const rows = within(forYou).getAllByTestId('advisory-row')
    expect(rows).toHaveLength(7)
    expect(rows[0].dataset.key).toBe('CB-6')
    expect(within(rows[0]).getByRole('button', { name: 'Review Plan CB-6' })).toBeInTheDocument()
    expect(within(rows[0]).getByRole('button', { name: 'Show me CB-6' })).toBeInTheDocument()
    expect(within(forYou).getByRole('link', { name: '4 not started yet' })).toHaveAttribute(
      'href',
      expect.stringContaining('/p/billing-engine-v2?'),
    )
    expect(within(forYou).getByRole('link', { name: '2 waiting on others' })).toBeInTheDocument()
    await user.click(within(forYou).getByRole('button', { name: /^Action needed/ }))
    expect(within(forYou).getByRole('button', { name: /^Action needed/ })).toHaveAttribute('aria-expanded', 'false')
    expect(within(forYou).queryAllByTestId('advisory-row')).toHaveLength(0)
  })

  it('opens the project work-item creation screen from the add button', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/' })
    const c = await card()
    const header = c.querySelector('header')!
    expect(await within(header).findByText(/\d+ items?/)).toBeInTheDocument()
    await user.click(within(header).getByRole('link', { name: 'Add a feature or bug to billing-engine-v2' }))
    expect(router.state.location.pathname).toBe('/p/billing-engine-v2/new')
    expect(await screen.findByRole('heading', { level: 1, name: 'New Feature / Bug' })).toBeInTheDocument()
  })

  it('disables the project add action when the user cannot work in that project', async () => {
    server.use(
      http.get(`${DEMO_URL}/me`, () =>
        HttpResponse.json({ ...fixtures.me, admin: false, repos: {} }),
      ),
    )
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/' })
    const project = await card()
    const add = await within(project).findByRole('button', {
      name: 'Add a feature or bug to billing-engine-v2',
    })

    expect(add).toBeDisabled()
    await user.hover(add)
    expect(await screen.findByRole('tooltip')).toHaveTextContent(
      'Changing work needs the Member role on billing-engine-v2',
    )
    await user.click(add)
    expect(router.state.location.pathname).toBe('/')
  })
})
