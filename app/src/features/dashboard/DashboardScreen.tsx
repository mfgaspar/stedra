import { LightningBoltIcon, PlusIcon } from '@radix-ui/react-icons'
import * as ToggleGroupPrimitive from '@radix-ui/react-toggle-group'
import { Link, useParams } from 'react-router-dom'
import { errorMessage } from '@/api/client'
import { useRepoDashboard, useWorkItems } from '@/api/queries'
import type { WorkItemType } from '@/api/types'
import { useDateRange } from '@/shell/dateRange'
import { projectPath } from '@/shell/format'
import { Breadcrumb } from '@/shell/Breadcrumb'
import { Page } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import {
  Button,
  EmptyState,
  ErrorNote,
  Eyebrow,
  Field,
  Input,
  Panel,
  Skeleton,
  STATUS_META,
  Switch,
  ToggleGroup,
  ToggleGroupItem,
  QUEUE_STATUSES,
  WORK_ITEM_STATUSES,
  type QueueStatus,
} from '@/ui'
import { useStartTour } from '@/features/advisory/toTourStart'
import { useAdvisory } from '@/features/advisory/useAdvisory'
import { ItemActionsProvider } from './ItemActions'
import { KpiStrip } from './KpiStrip'
import { MobileQueue } from './MobileQueue'
import { QueueTable } from './QueueTable'
import { SpendBreakdown } from './SpendBreakdown'
import { useLatest } from '@/features/work-items/useLatest'
import { DEFAULT_QUEUE_STATUSES, useQueueFilters } from './useQueueFilters'

/** Screen 3: dashboard and work item queue (/p/:repo); cards on mobile. */
export function DashboardScreen() {
  const repo = useParams().repo ?? ''
  const range = useDateRange()
  const mobile = useIsMobile()
  const filters = useQueueFilters()
  const dashboard = useRepoDashboard(repo, range.window)
  const items = useWorkItems(repo, { type: filters.type, q: filters.q || undefined })
  const advisory = useAdvisory([repo])
  const showMe = useStartTour(advisory.lists)
  // Keep the previous rows on screen while a new filter loads (no skeleton flash).
  const rows = useLatest(items.data) ?? undefined
  const forYouKeys = new Set(advisory.lists.forYou.map((row) => row.item.key))
  const matchingRows = rows?.filter(
    (item) =>
      (item.archived ? filters.archived : filters.statuses.includes(item.status)) &&
      (!filters.forYou || forYouKeys.has(item.key)),
  )
  const visibleRows = filters.forYou && advisory.loading ? undefined : matchingRows
  const counts = dashboard.data?.counts
  const allCount = counts ? WORK_ITEM_STATUSES.reduce((sum, status) => sum + counts[status].total, 0) : undefined
  const allStatusesSelected = filters.statuses.length === WORK_ITEM_STATUSES.length
  const defaultStatusesSelected =
    filters.statuses.length === DEFAULT_QUEUE_STATUSES.length &&
    DEFAULT_QUEUE_STATUSES.every((status) => filters.statuses.includes(status))
  const filtered = !defaultStatusesSelected || !!(filters.type || filters.forYou || filters.archived || filters.q)
  const newHref = projectPath(repo, 'new') + range.search
  const clearFilters = filters.clear
  const actionNeededFilter = (enabled: boolean) =>
    filters.setForYou(
      enabled,
      enabled ? advisory.lists.forYou.map((row) => row.item.status) : [],
    )
  const toggleAllStatuses = () => filters.setStatuses(allStatusesSelected ? [] : WORK_ITEM_STATUSES)
  const actionNeededLabel = `Action needed (${advisory.loading ? '…' : advisory.lists.forYou.length})`

  const empty =
    visibleRows && visibleRows.length === 0 ? (
      filtered ? (
        <EmptyState
          title="No work items match"
          description="Try another status, type or search, or adjust the Action needed filter."
          action={
            <Button size="sm" variant="secondary" onClick={clearFilters}>
              Clear filters
            </Button>
          }
        />
      ) : (
        <EmptyState
          title="No work items yet"
          description="Create a feature or bug, or import from the backlog, to fill the queue."
          action={
            mobile ? undefined : (
              <Button asChild size="sm" variant="primary">
                <Link to={newHref}>+ New / Import</Link>
              </Button>
            )
          }
        />
      )
    ) : null

  const retryQueueButton = (
    <Button
      size="sm"
      variant="secondary"
      loading={items.isFetching}
      onClick={() => void items.refetch()}
    >
      Try again
    </Button>
  )
  const initialQueueError =
    items.isError && rows === undefined ? (
      <Panel title="Can't load work items">
        <ErrorNote className="font-mono">Couldn&apos;t load work items: {errorMessage(items.error)}</ErrorNote>
        <div className="mt-4">{retryQueueButton}</div>
      </Panel>
    ) : null
  const refreshQueueError =
    items.isError && rows !== undefined ? (
      <div className="flex flex-wrap items-center gap-3">
        <ErrorNote className="min-w-0 flex-1">Couldn&apos;t refresh work items: {errorMessage(items.error)}</ErrorNote>
        {retryQueueButton}
      </div>
    ) : null

  return (
    <ItemActionsProvider repo={repo}>
      <Page fill className="flex flex-col gap-5">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 flex-col gap-1">
            <Breadcrumb repo={repo} />
            <h1 className={mobile ? 'truncate text-heading font-semibold' : 'truncate text-display font-semibold'}>{repo}</h1>
          </div>
          <div className="flex flex-wrap items-stretch gap-6">
            {dashboard.data ? (
              <SpendBreakdown repo={repo} range={range} spend={dashboard.data.spend_usd} />
            ) : (
              <Skeleton className="mt-1 h-5 w-16" />
            )}
            {!mobile && (
              <div className="flex items-start gap-2">
                <Button asChild variant="secondary">
                  <Link to={projectPath(repo, 'foundation') + range.search}>
                    <LightningBoltIcon aria-hidden />
                    Intention &amp; Foundation
                  </Link>
                </Button>
                <Button asChild variant="primary">
                  <Link to={newHref}>
                    <PlusIcon />
                    New / Import
                  </Link>
                </Button>
              </div>
            )}
          </div>
        </header>

        {mobile ? (
          <>
            <AllStatusToggle
              count={allCount}
              active={allStatusesSelected}
              onClick={toggleAllStatuses}
            />
            <KpiStrip
              counts={counts}
              active={[...filters.statuses, ...(filters.archived ? ['archived' as const] : [])]}
              onSelect={filters.setQueueStatuses}
              compact
            />
            <section aria-label="Queue" className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <Eyebrow as="h2">{filters.forYou ? 'Action needed' : 'Work items'}</Eyebrow>
                <div className="flex flex-wrap items-center gap-4">
                  <Field label={actionNeededLabel} inline>
                    <Switch checked={filters.forYou} onCheckedChange={actionNeededFilter} />
                  </Field>
                </div>
              </div>
              {initialQueueError ? (
                initialQueueError
              ) : (
                <>
                  {refreshQueueError}
                  {empty && !items.isError ? empty : (
                    <MobileQueue repo={repo} items={visibleRows} actionableRows={advisory.lists.forYou} />
                  )}
                </>
              )}
            </section>
          </>
        ) : (
          <div className="flex min-w-0 flex-col desk:min-h-0 desk:flex-1">
            <section aria-label="Queue" className="flex min-w-0 flex-col rounded-sm border border-line bg-card desk:min-h-0 desk:flex-1">
              <div className="flex flex-col desk:min-h-0 desk:flex-1">
                <div className="border-b border-line px-4 pt-2">
                  <div className="flex flex-wrap items-center gap-1">
                    <AllStatusToggle
                      count={allCount}
                      active={allStatusesSelected}
                      onClick={toggleAllStatuses}
                    />
                    <ToggleGroupPrimitive.Root
                      type="multiple"
                      aria-label="Filter by status"
                      value={[...filters.statuses, ...(filters.archived ? ['archived'] : [])]}
                      onValueChange={(values) => filters.setQueueStatuses(values as QueueStatus[])}
                      className="flex flex-wrap gap-1"
                    >
                      {QUEUE_STATUSES.map((s) => (
                        <ToggleGroupPrimitive.Item
                          key={s}
                          value={s}
                          className="relative inline-flex min-h-9 items-center gap-2 rounded-sm px-3 font-mono text-xs font-bold text-muted transition-tone hover:text-ink data-[state=on]:text-info-ink pointer-coarse:min-h-11"
                        >
                          {STATUS_META[s].label} <Count n={counts?.[s]?.total} />
                          {(s === 'archived' ? filters.archived : filters.statuses.includes(s)) && (
                            <span aria-hidden className="absolute inset-x-2 bottom-0 h-0.5 bg-info-ink" />
                          )}
                        </ToggleGroupPrimitive.Item>
                      ))}
                    </ToggleGroupPrimitive.Root>
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
                  <Input
                    type="search"
                    aria-label="Search work items"
                    placeholder="Search by key or title"
                    value={filters.search}
                    onChange={(e) => filters.setSearch(e.target.value)}
                    className="max-w-sm min-h-9 py-2"
                  />
                  <div className="flex flex-wrap items-center gap-4">
                    <ToggleGroup
                      aria-label="Type"
                      value={filters.type ?? 'all'}
                      onValueChange={(v) => filters.setType(v === 'all' ? undefined : (v as WorkItemType))}
                    >
                      <ToggleGroupItem value="all">All</ToggleGroupItem>
                      <ToggleGroupItem value="feature">Features</ToggleGroupItem>
                      <ToggleGroupItem value="bug">Bugs</ToggleGroupItem>
                    </ToggleGroup>
                    <Field label={actionNeededLabel} inline>
                      <Switch checked={filters.forYou} onCheckedChange={actionNeededFilter} />
                    </Field>
                  </div>
                </div>
                {initialQueueError ? (
                  <div className="p-4">{initialQueueError}</div>
                ) : (
                  <>
                    {refreshQueueError && <div className="border-b border-line px-4 py-3">{refreshQueueError}</div>}
                    {empty && !items.isError ? (
                      <div className="p-4">{empty}</div>
                    ) : (
                      <QueueTable
                        repo={repo}
                        items={visibleRows}
                        actionableRows={advisory.lists.forYou}
                        onShowMe={showMe}
                        loading={(items.isFetching && !items.data) || (filters.forYou && advisory.loading)}
                      />
                    )}
                  </>
                )}
              </div>
            </section>
          </div>
        )}
      </Page>
    </ItemActionsProvider>
  )
}

function Count({ n }: { n: number | undefined }) {
  return <span className="rounded-sm bg-neutral-tint px-1.5 py-px tabular-nums text-ink">{n ?? '–'}</span>
}

function AllStatusToggle({ count, active, onClick }: { count: number | undefined; active: boolean; onClick(): void }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className="relative inline-flex min-h-9 items-center gap-2 rounded-sm px-3 font-mono text-xs font-bold text-muted transition-tone hover:text-ink data-[state=on]:text-info-ink pointer-coarse:min-h-11"
      data-state={active ? 'on' : 'off'}
    >
      All <Count n={count} />
      {active && <span aria-hidden className="absolute inset-x-2 bottom-0 h-0.5 bg-info-ink" />}
    </button>
  )
}

export default DashboardScreen
