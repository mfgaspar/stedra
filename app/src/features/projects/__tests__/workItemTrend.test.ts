import { describe, expect, it } from 'vitest'
import type { WorkItem } from '@/api/types'
import { fixtures } from '@/test/msw/handlers'
import { buildWorkItemTrend } from '../workItemTrend'

const item = (type: WorkItem['type'], created: Date): WorkItem => ({
  ...fixtures.workItems[0],
  type,
  created_at: created.toISOString(),
})

describe('buildWorkItemTrend', () => {
  it('counts features and bugs by local day within the selected inclusive/exclusive window', () => {
    const start = new Date(2026, 10, 1)
    const nextDay = new Date(2026, 10, 2, 12)
    const end = new Date(2026, 10, 4)
    const before = new Date(2026, 9, 31, 23)
    const result = buildWorkItemTrend(
      [
        item('feature', new Date(2026, 10, 1, 9)),
        item('bug', new Date(2026, 10, 1, 10)),
        item('bug', nextDay),
        item('feature', end),
        item('feature', before),
      ],
      { since: start.toISOString(), until: end.toISOString() },
    )

    expect(result.interval).toBe('day')
    expect(result.buckets.map(({ date, features, bugs }) => ({ date, features, bugs }))).toEqual([
      { date: '2026-11-01', features: 1, bugs: 1 },
      { date: '2026-11-02', features: 0, bugs: 1 },
      { date: '2026-11-03', features: 0, bugs: 0 },
    ])
  })

  it('groups ranges longer than 14 days into weekly totals', () => {
    const start = new Date(2026, 0, 1)
    const end = new Date(2026, 0, 1)
    end.setDate(end.getDate() + 30)
    const result = buildWorkItemTrend([], { since: start.toISOString(), until: end.toISOString() })

    expect(result.interval).toBe('week')
    expect(result.buckets).toHaveLength(5)
  })

  it('groups ranges longer than 84 days into at most 7 periods', () => {
    const start = new Date(2026, 0, 1)
    const end = new Date(2027, 0, 1)
    const result = buildWorkItemTrend([], { since: start.toISOString(), until: end.toISOString() })

    expect(result.interval).toBe('period')
    expect(result.buckets.length).toBeLessThanOrEqual(7)
  })

  it('does not build a bucket per day for a range of centuries', () => {
    const end = new Date(2026, 10, 27)
    const result = buildWorkItemTrend(
      [item('feature', new Date(2026, 10, 26, 9)), item('bug', new Date(1500, 0, 1))],
      { since: '0100-01-01T00:00:00Z', until: end.toISOString() },
    )

    expect(result.buckets.length).toBeLessThanOrEqual(7)
    expect(result.buckets.at(-1)?.features).toBe(1)
    expect(result.buckets.reduce((sum, bucket) => sum + bucket.bugs, 0)).toBe(1)
  })

  it('puts items in the right day across a clock change', () => {
    const days = Array.from({ length: 10 }, (_, index) => new Date(2026, 2, 25 + index, 0, 30))
    const result = buildWorkItemTrend(days.map((day) => item('feature', day)), {
      since: new Date(2026, 2, 25).toISOString(),
      until: new Date(2026, 3, 4).toISOString(),
    })

    expect(result.buckets.map((bucket) => bucket.features)).toEqual(Array(10).fill(1))
  })

  it('covers all work items from the oldest creation date through now', () => {
    const now = new Date(2026, 10, 27, 12)
    const result = buildWorkItemTrend(
      [
        item('feature', new Date(2026, 10, 1, 9)),
        item('bug', new Date(2026, 10, 26, 9)),
      ],
      { all_time: true },
      now,
    )

    expect(result.buckets[0].date).toBe('2026-11-01')
    expect(result.buckets.reduce((sum, bucket) => sum + bucket.features, 0)).toBe(1)
    expect(result.buckets.reduce((sum, bucket) => sum + bucket.bugs, 0)).toBe(1)
  })

  it('returns no buckets for an invalid or empty range', () => {
    expect(buildWorkItemTrend([], {})).toEqual({ interval: 'day', buckets: [] })
    expect(buildWorkItemTrend([], { all_time: true })).toEqual({ interval: 'day', buckets: [] })
    expect(buildWorkItemTrend([], { since: '2026-11-02', until: '2026-11-01' })).toEqual({
      interval: 'day',
      buckets: [],
    })
  })
})
