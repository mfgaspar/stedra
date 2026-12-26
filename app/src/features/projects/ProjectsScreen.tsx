import { ArrowRightIcon, PlusIcon } from '@radix-ui/react-icons'
import { Link } from 'react-router-dom'
import { errorMessage } from '@/api/client'
import { useServers } from '@/api/ServersProvider'
import { useDashboard, useRepoDashboards, useRepoWorkItems, useRepos } from '@/api/queries'
import { useCan } from '@/api/access'
import type { Dashboard, Repo } from '@/api/types'
import { cn } from '@/lib/cn'
import { useDateRange } from '@/shell/dateRange'
import { formatUsd, projectPath } from '@/shell/format'
import { Page, Pane, ScreenSkeleton } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import type { AdvisoryRow } from '@/features/advisory/lists'
import { ProjectAdvisory } from '@/features/advisory/ProjectAdvisory'
import { useStartTour } from '@/features/advisory/toTourStart'
import { useAdvisory } from '@/features/advisory/useAdvisory'
import { WorkItemTrendChart } from '@/features/projects/WorkItemTrendChart'
import { Badge, Button, EmptyState, Eyebrow, IconButton, Panel, Skeleton, Tip, WORK_ITEM_STATUSES } from '@/ui'

const total = (counts: Dashboard['counts']) => WORK_ITEM_STATUSES.reduce((n, s) => n + counts[s].total, 0)

/** "2 running · 3 done": zero parts dropped (what needs action is the card's Action needed count). */
function summaryLine({ counts }: Dashboard) {
  const parts = [
    [counts.started.total, 'running'],
    [counts.completed.total, 'done'],
  ]
    .filter(([n]) => n !== 0)
    .map(([n, label]) => `${n} ${label}`)
  return parts.length > 0 ? parts.join(' · ') : 'Nothing yet'
}

function ProjectCard({
  repo,
  dashboard,
  needYou,
  rows,
  pending,
  others,
  onShowMe,
  search,
}: {
  repo: Repo
  dashboard: Dashboard | undefined
  /** Its action-needed rows (undefined until they load): the same number as the badge. */
  needYou: number | undefined
  rows: AdvisoryRow[]
  pending: number
  others: number
  onShowMe?: (row: AdvisoryRow) => void
  search: string
}) {
  const { can } = useCan()
  const access = can('work', repo.name)
  const href = projectPath(repo.name) + search
  const newItemHref = projectPath(repo.name, 'new') + search
  const attention = needYou ?? 0
  return (
    <li className="flex min-w-0">
      <article
        aria-label={repo.name}
        className={cn(
          'flex w-full min-w-0 flex-col gap-4 rounded-sm border bg-card p-4 transition-tone hover:border-line-strong',
          attention > 0 ? 'border-attention-ink' : 'border-line',
        )}
      >
        <header className="flex min-w-0 items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="truncate text-base font-semibold">
              <Link to={href} className="hover:underline">
                {repo.name}
              </Link>
            </h2>
            <p className="truncate font-mono text-xs text-muted" title={repo.path}>
              {repo.origin_url ?? repo.path}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {dashboard ? (
              <Badge variant="neutral">
                {total(dashboard.counts)} item{total(dashboard.counts) === 1 ? '' : 's'}
              </Badge>
            ) : (
              <Skeleton className="h-5 w-20" />
            )}
            <Tip content={access.allowed ? undefined : (access.reason ?? undefined)}>
              {access.allowed ? (
                <IconButton
                  asChild
                  size="sm"
                  variant="tertiary"
                  aria-label={`Add a feature or bug to ${repo.name}`}
                >
                  <Link to={newItemHref}>
                    <PlusIcon aria-hidden />
                  </Link>
                </IconButton>
              ) : (
                <IconButton
                  size="sm"
                  variant="tertiary"
                  aria-label={`Add a feature or bug to ${repo.name}`}
                  disabled
                >
                  <PlusIcon aria-hidden />
                </IconButton>
              )}
            </Tip>
          </div>
        </header>

        <p className="font-mono text-xs text-muted">
          {dashboard ? summaryLine(dashboard) : <Skeleton className="h-4 w-40" />}
        </p>

        <ProjectAdvisory repo={repo.name} rows={rows} pending={pending} others={others} onShowMe={onShowMe} />

        <footer className="mt-auto flex items-center justify-between gap-3 border-t border-line pt-3">
          <span className="font-mono text-xs text-muted">
            Spend <span className="font-semibold text-ink tabular-nums">{dashboard ? formatUsd(dashboard.spend_usd) : '–'}</span>
          </span>
          <Button asChild size="sm" variant="secondary">
            <Link to={href} aria-label={`Open ${repo.name}`}>
              Open <ArrowRightIcon aria-hidden />
            </Link>
          </Button>
        </footer>
      </article>
    </li>
  )
}

/** `/`: the active server's projects, each with what needs attention, and a way into it. */
export function ProjectsScreen() {
  const repos = useRepos()
  const { active } = useServers()
  const range = useDateRange()
  const mobile = useIsMobile()
  const overview = useDashboard(range.window)
  const names = repos.data?.map((r) => r.name) ?? []
  const advisory = useAdvisory(names)
  const workItems = useRepoWorkItems(names)
  const showMe = useStartTour(advisory.lists)
  const dashboards = useRepoDashboards(names, range.window)
  const activityItems = workItems.flatMap((query) => query.data ?? [])
  const activityLoading = workItems.some((query) => query.isPending)
  const activityError = workItems.some((query) => query.isError)

  if (repos.isPending) return <ScreenSkeleton />
  if (repos.isError) {
    return (
      <Page className="max-w-[640px]">
        <Panel title="Can't load the projects">
          <p className="font-mono text-sm text-critical-ink">{errorMessage(repos.error)}</p>
          <Button className="mt-4" variant="secondary" onClick={() => void repos.refetch()}>
            Try again
          </Button>
        </Panel>
      </Page>
    )
  }

  const newButton = !mobile && (
    <Button asChild variant="primary">
      <Link to="/new-project">
        <PlusIcon aria-hidden /> New project
      </Link>
    </Button>
  )

  return (
    <Page fill className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <Eyebrow>{active?.name ?? 'Server'}</Eyebrow>
          <h1 className={mobile ? 'text-heading font-semibold' : 'text-display font-semibold'}>Projects</h1>
        </div>
        {names.length > 0 && newButton}
      </header>
      {names.length === 0 ? (
        <Pane>
          <EmptyState
            title="No projects on this server yet"
            description="A project is a git repo on the Stedra server. Register one to start building."
            action={newButton || undefined}
          />
        </Pane>
      ) : (
        <>
          <aside
            aria-label="All projects KPIs"
            className="shrink-0 rounded-sm border border-line bg-card p-4 md:p-5"
          >
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-3">
              <div className="flex items-baseline gap-3">
                <Eyebrow as="h2">All projects</Eyebrow>
                <span className="font-mono text-xs text-muted">Server overview</span>
              </div>
              <span className="font-mono text-xs text-muted">{range.label}</span>
            </div>
            {overview.isError && (
              <p role="alert" className="mb-3 font-mono text-xs text-critical-ink">
                Couldn't load server totals: {errorMessage(overview.error)}
              </p>
            )}
            {advisory.failed.length > 0 && (
              <p role="status" className="mb-3 font-mono text-xs text-muted">
                Action-needed and running totals are partial; {advisory.failed.length} project
                {advisory.failed.length === 1 ? '' : 's'} couldn't be loaded.
              </p>
            )}
            <dl className="grid grid-cols-2 gap-x-4 gap-y-4 md:grid-cols-3 xl:grid-cols-6 xl:divide-x xl:divide-line">
              <OverviewMetric label="Projects" value={names.length} detail="on this server" />
              <OverviewMetric
                label="Action needed"
                value={advisory.loading ? undefined : advisory.lists.forYou.length}
                detail={advisory.failed.length ? 'partial total' : 'for your role'}
                tone="attention"
              />
              <OverviewMetric
                label="Running"
                value={advisory.loading ? undefined : advisory.running}
                detail="currently active"
                tone="info"
              />
              <OverviewMetric
                label="Completed"
                value={overview.data?.counts.completed.total}
                detail={`in ${range.label.toLowerCase()}`}
                tone="positive"
              />
              <OverviewMetric
                label="Test failures"
                value={overview.data?.counts.buggy.total}
                detail={`in ${range.label.toLowerCase()}`}
                tone="critical"
              />
              <WorkItemTrendChart
                items={activityItems}
                window={range.window}
                loading={activityLoading}
                error={activityError}
              />
            </dl>
          </aside>
          <ul
            aria-label="Projects"
            className="grid min-w-0 items-start gap-4 [grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr))] desk:min-h-0 desk:flex-1 desk:overflow-y-auto"
          >
            {repos.data.map((repo, i) => (
              <ProjectCard
                key={repo.id}
                repo={repo}
                dashboard={dashboards[i]?.data}
                needYou={advisory.forYouIn[repo.name]}
                rows={advisory.lists.forYou.filter((r) => r.repo === repo.name)}
                pending={advisory.lists.pending.find((p) => p.repo === repo.name)?.count ?? 0}
                others={advisory.lists.others.filter((r) => r.repo === repo.name).length}
                onShowMe={showMe}
                search={range.search}
              />
            ))}
          </ul>
        </>
      )}
    </Page>
  )
}

function OverviewMetric({
  label,
  value,
  detail,
  tone = 'neutral',
}: {
  label: string
  value: string | number | undefined
  detail: string
  tone?: 'neutral' | 'attention' | 'info' | 'positive' | 'critical'
}) {
  const toneClass = {
    neutral: 'text-ink',
    attention: 'text-attention-ink',
    info: 'text-info-ink',
    positive: 'text-positive-ink',
    critical: 'text-critical-ink',
  }[tone]
  return (
    <div className="min-w-0 xl:px-4 xl:first:pl-0 xl:last:pr-0">
      <dt className="font-mono text-caption font-semibold tracking-wider text-muted uppercase">{label}</dt>
      <dd className={cn('mt-1 truncate font-sans text-heading font-semibold tabular-nums', toneClass)}>
        {value === undefined ? <Skeleton className="h-6 w-20" /> : value}
      </dd>
      <p className="mt-1 truncate font-mono text-xs text-muted">{detail}</p>
    </div>
  )
}

export default ProjectsScreen
