import type { DateWindow, WorkItem } from '@/api/types'

export interface WorkItemTrendBucket {
  date: string
  label: string
  features: number
  bugs: number
}

export interface WorkItemTrend {
  interval: 'day' | 'week' | 'period'
  buckets: WorkItemTrendBucket[]
}

const DAY_MS = 86_400_000

const dateKey = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`

const shortDate = (date: Date) => date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

export function buildWorkItemTrend(items: WorkItem[], window: DateWindow, now = new Date()): WorkItemTrend {
  const oldestItemTime = window.all_time
    ? items.reduce((oldest, item) => {
        const created = Date.parse(item.created_at)
        return Number.isFinite(created) ? Math.min(oldest, created) : oldest
      }, Number.POSITIVE_INFINITY)
    : Number.NaN
  const startTime = window.all_time
    ? oldestItemTime
    : window.since
      ? Date.parse(window.since)
      : Number.NaN
  const endTime = window.all_time
    ? now.getTime()
    : window.until
      ? Date.parse(window.until)
      : now.getTime()
  if (!Number.isFinite(startTime) || !Number.isFinite(endTime) || endTime <= startTime) {
    return { interval: 'day', buckets: [] }
  }

  const firstDay = new Date(startTime)
  firstDay.setHours(0, 0, 0, 0)
  // whole local days between two dates; rounding absorbs the hour a clock change adds or takes
  const dayIndex = (time: number) => {
    const day = new Date(time)
    day.setHours(0, 0, 0, 0)
    return Math.round((day.getTime() - firstDay.getTime()) / DAY_MS)
  }
  const dayAt = (index: number) => {
    const day = new Date(firstDay)
    day.setDate(day.getDate() + index)
    return day
  }

  // straight into the buckets shown: a range can span centuries, so never one per day
  const days = dayIndex(endTime - 1) + 1
  const interval = days <= 14 ? 'day' : days <= 84 ? 'week' : 'period'
  const bucketSize = interval === 'day' ? 1 : interval === 'week' ? 7 : Math.ceil(days / 7)
  const buckets: WorkItemTrendBucket[] = []
  for (let index = 0; index < days; index += bucketSize) {
    const first = dayAt(index)
    const last = dayAt(Math.min(index + bucketSize, days) - 1)
    buckets.push({
      date: dateKey(first),
      label: interval === 'day' ? shortDate(first) : `${shortDate(first)} – ${shortDate(last)}`,
      features: 0,
      bugs: 0,
    })
  }

  for (const item of items) {
    const created = Date.parse(item.created_at)
    if (!Number.isFinite(created) || created < startTime || created >= endTime) continue
    buckets[Math.floor(dayIndex(created) / bucketSize)][item.type === 'feature' ? 'features' : 'bugs']++
  }
  return { interval, buckets }
}
