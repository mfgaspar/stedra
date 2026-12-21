import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import type { Me, WorkItem } from '@/api/types'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { groupSuggestions } from '../lists'
import { toTourStart } from '../toTourStart'

const base = (key: string) => fixtures.workItems.find((i) => i.key === key)!
/** Waiting on questions (no tour), the oldest, so it ranks first; then a gate (a tour). */
const QUESTIONS: WorkItem = {
  ...base('CB-6'),
  waiting_for: { kind: 'questions', step_id: 'clarify', role: 'member' },
  updated_at: '2026-01-01T00:00:00Z',
}
const GATE = base('CB-7')

describe('Needs your attention button', () => {
  it('shows how many actions are needed and starts the top one', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: '/' })
    const button = await screen.findByRole('button', { name: /^Needs your attention, \d+ actions? needed$/ })
    await user.click(button)
    expect(await screen.findByRole('dialog', { name: 'This feature is waiting at a review gate' })).toBeInTheDocument()
  })

  it('Next item goes on to the next one', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/' })
    await user.click(await screen.findByRole('button', { name: /^Needs your attention, \d+ actions? needed$/ }))
    await screen.findByRole('dialog', { name: 'This feature is waiting at a review gate' })
    const first = router.state.location.pathname
    // Walk the first tour's tour to its end card.
    for (let i = 0; i < 4 && !screen.queryByRole('button', { name: 'Next item' }); i++) {
      await user.click(await screen.findByRole('button', { name: /^(Next|Finish)$/ }))
    }
    await user.click(await screen.findByRole('button', { name: 'Next item' }))
    expect(await screen.findByRole('dialog', { name: 'This feature is waiting at a review gate' })).toBeInTheDocument()
    // Every demo project has the same gate items: it moves on to the next row, in another place.
    await waitFor(() => expect(router.state.location.pathname).not.toBe(first))
    expect(router.state.location.pathname).toMatch(/^\/p\/[^/]+\/items\/CB-\d+$/)
  })

  it('Show me on a home row starts that row', async () => {
    const user = userEvent.setup()
    renderApp(null, { route: '/' })
    // A card's Action needed section starts expanded; use Show me on CB-13.
    const forYou = await screen.findByRole('region', { name: 'Action needed in billing-engine-v2' })
    await user.click(within(forYou).getByRole('button', { name: 'Show me CB-13' }))
    // The demo fixture has no failed step card to point at, so the first step is skipped (after
    // the 2 s wait) and the tour carries on at Relaunch.
    expect(await screen.findByRole('dialog', { name: 'Click Relaunch' }, { timeout: 4000 })).toBeInTheDocument()
  })

  it('starts the top row that has a tour, past a questions row ranked above it', async () => {
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json([QUESTIONS, GATE])),
      http.get(`${DEMO_URL}/repos/:repo/work-items/CB-6`, () => HttpResponse.json({ audit: [], ...QUESTIONS })),
    )
    const user = userEvent.setup()
    const { router } = renderApp(null, { route: '/' })
    await user.click(await screen.findByRole('button', { name: /^Needs your attention, \d+ actions? needed$/ }))
    expect(await screen.findByRole('dialog', { name: 'This feature is waiting at a review gate' })).toBeInTheDocument()
    expect(router.state.location.pathname).toMatch(/\/items\/CB-7$/)
  })

  it('says it is loading rather than that nothing needs you', async () => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items`, () => new Promise<never>(() => {})))
    const user = userEvent.setup()
    renderApp(null, { route: '/' })
    await user.click(await screen.findByRole('button', { name: 'Needs your attention' }))
    const loading = await screen.findAllByText('Loading…')
    expect(loading.every((element) => element.closest('[role="status"]'))).toBe(true)
    expect(screen.queryByText('Nothing needs you right now.')).not.toBeInTheDocument()
  })

  it('says the projects failed rather than that nothing needs you', async () => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json({ error: 'boom' }, { status: 500 })))
    const user = userEvent.setup()
    renderApp(null, { route: '/' })
    await user.click(await screen.findByRole('button', { name: 'Needs your attention' }))
    expect(await screen.findByText(/^Couldn't load \d+ projects?\.$/)).toBeInTheDocument()
    expect(screen.queryByText('Nothing needs you right now.')).not.toBeInTheDocument()
  })

  it('says so when nothing needs you', async () => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json([])))
    const user = userEvent.setup()
    renderApp(null, { route: '/' })
    await user.click(await screen.findByRole('button', { name: 'Needs your attention' }))
    expect(await screen.findAllByText('Nothing needs you right now.')).not.toHaveLength(0)
  })

  it('says nothing needs you and points at the not-started items when that is all there is', async () => {
    const manual: WorkItem = { ...fixtures.items.pending, status: 'pending', start_mode: 'manual', waiting_for: null }
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items`, () => HttpResponse.json([manual])))
    const user = userEvent.setup()
    renderApp(null, { route: '/' })
    await user.click(await screen.findByRole('button', { name: 'Needs your attention' }))
    // The home page lists the same lines behind it: look only inside the popover.
    const popover = await screen.findByRole('dialog')
    expect(within(popover).getByText('Nothing needs you right now.')).toBeInTheDocument()
    const link = within(popover).getAllByRole('link', { name: /1 not started yet in / })[0]
    expect(link).toHaveAttribute('href', expect.stringContaining('status=pending'))
  })
})

describe('toTourStart', () => {
  const admin: Me = { ...fixtures.me, admin: true, repos: {} }
  it('leaves rows without a tour out of what follows, and carries the tour id', () => {
    const { forYou } = groupSuggestions([{ repo: 'app', items: [QUESTIONS, GATE, base('CB-13')] }], admin)
    expect(forYou.map((r) => r.suggestion.tour)).toEqual([null, 'gate', 'buggy'])
    const t = toTourStart(forYou[1], () => forYou)
    expect(t.tourId).toBe('gate')
    expect(t.remaining?.().map((r) => [r.key, r.tourId])).toEqual([['CB-13', 'buggy']])
  })
})
