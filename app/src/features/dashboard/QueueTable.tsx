import { useMemo, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Link } from 'react-router-dom'
import type { WorkItem } from '@/api/types'
import type { AdvisoryRow } from '@/features/advisory/lists'
import { fast } from '@/lib/motion'
import { useDateRange } from '@/shell/dateRange'
import { projectPath } from '@/shell/format'
import { Skeleton, STATUS_META, StatusBadge, Table, TBody, Td, Th, THead, Tr, statusLabel } from '@/ui'
import { PrimaryActionButton, RowMenu } from './ItemActions'
import { CostText, DiffText, LabelChip, PriorityBadge, ReasonLine, ReviewScoresInline, StageCell, typeLabel } from './ItemBits'

type SortKey = 'title' | 'priority' | 'status' | 'stage' | 'cost' | 'diff'
type SortState = { key: SortKey; direction: 'asc' | 'desc' }
const PRIORITY_ORDER: WorkItem['priority'][] = ['P0', 'P1', 'P2']

const stageLabel = (item: WorkItem) =>
  item.current_step ?? (item.status === 'completed' ? 'done' : item.status === 'queued' ? 'queued' : '—')

function compareItems(a: WorkItem, b: WorkItem, key: SortKey) {
  switch (key) {
    case 'title':
      return a.title.localeCompare(b.title)
    case 'priority':
      return PRIORITY_ORDER.indexOf(a.priority) - PRIORITY_ORDER.indexOf(b.priority)
    case 'status':
      return STATUS_META[a.status].label.localeCompare(STATUS_META[b.status].label)
    case 'stage':
      return stageLabel(a).localeCompare(stageLabel(b))
    case 'cost':
      return a.cost_usd - b.cost_usd
    case 'diff':
      return a.diff.added + a.diff.removed - (b.diff.added + b.diff.removed)
  }
}

/** Screen 3's queue: one row per work item with its state-specific action and a row menu. */
export function QueueTable({
  repo,
  items,
  actionableRows,
  onShowMe,
  loading,
}: {
  repo: string
  items: WorkItem[] | undefined
  actionableRows: AdvisoryRow[]
  onShowMe: (row: AdvisoryRow) => void
  loading: boolean
}) {
  const [sort, setSort] = useState<SortState | null>(null)
  const range = useDateRange()
  const tourRows = new Map(actionableRows.filter((row) => row.suggestion.tour).map((row) => [row.item.key, row]))
  const sortedItems = useMemo(() => {
    if (!items) return items
    if (!sort) {
      // Default: what needs you first (stable otherwise), since that is what the queue is for.
      const needs = new Set(actionableRows.map((row) => row.item.key))
      return [...items.filter((i) => needs.has(i.key)), ...items.filter((i) => !needs.has(i.key))]
    }
    return items
      .map((item, index) => ({ item, index }))
      .sort((a, b) => {
        const comparison = compareItems(a.item, b.item, sort.key)
        return comparison === 0
          ? a.index - b.index
          : comparison * (sort.direction === 'asc' ? 1 : -1)
      })
      .map(({ item }) => item)
  }, [items, sort, actionableRows])
  const changeSort = (key: SortKey) => {
    setSort((current) =>
      current?.key === key
        ? { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
        : { key, direction: 'asc' },
    )
  }
  const sortableHeader = (key: SortKey, label: string, className?: string) => (
    <Th
      aria-sort={sort?.key === key ? (sort.direction === 'asc' ? 'ascending' : 'descending') : undefined}
      className={`p-0 ${className ?? ''}`}
    >
      <button
        type="button"
        onClick={() => changeSort(key)}
        className={`flex w-full items-center gap-1 px-3 py-2.5 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink ${
          key === 'cost' ? 'justify-end text-right' : 'text-left'
        }`}
      >
        {label}
        {sort?.key === key && <span aria-hidden="true">{sort.direction === 'asc' ? '↑' : '↓'}</span>}
      </button>
    </Th>
  )

  return (
    <Table
      aria-label="Work item queue"
      aria-busy={loading || undefined}
      wrapperClassName="desk:h-full desk:overflow-auto"
    >
      <THead className="sticky top-0 z-10 bg-card">
        <tr>
          {sortableHeader('title', 'Work Item', 'w-[34%] min-w-64')}
          <Th>Review Scores</Th>
          {sortableHeader('priority', 'Priority')}
          {sortableHeader('status', 'Status')}
          {sortableHeader('stage', 'Workflow Stage', 'w-44')}
          {sortableHeader('cost', 'Est. Cost', 'text-right')}
          {sortableHeader('diff', 'Diff', 'hidden 2xl:table-cell')}
          <Th className="text-right">Action</Th>
        </tr>
      </THead>
      <TBody>
        {!items &&
          Array.from({ length: 5 }, (_, i) => (
            <Tr key={`s${i}`}>
              {Array.from({ length: 8 }, (_, j) => (
                <Td key={j} className={j === 6 ? 'hidden 2xl:table-cell' : undefined}>
                  <Skeleton className={j === 0 ? 'h-4 w-56' : 'h-4 w-16'} />
                </Td>
              ))}
            </Tr>
          ))}
        <AnimatePresence initial={false}>
          {sortedItems?.map((item) => {
            const tourRow = tourRows.get(item.key)
            return (
              <motion.tr
                key={item.key}
                layout="position"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={fast}
                className="border-b border-line transition-tone hover:bg-paper"
                data-key={item.key}
              >
                <Td>
                  <div className="flex min-w-0 flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-muted">{item.key}</span>
                      <span className="font-mono text-xs text-muted">{typeLabel(item.type)}</span>
                      <LabelChip label={item.label} />
                    </div>
                    <Link
                      to={projectPath(repo, `items/${encodeURIComponent(item.key)}`) + range.search}
                      className="font-medium text-ink hover:underline hover:underline-offset-4"
                    >
                      {item.title}
                    </Link>
                  </div>
                </Td>
                <Td>
                  {item.type === 'feature' && item.status === 'completed' && item.review_scores && (
                    <ReviewScoresInline itemKey={item.key} scores={item.review_scores} />
                  )}
                </Td>
                <Td>
                  <PriorityBadge priority={item.priority} />
                </Td>
                <Td>
                  <div className="flex flex-col items-start gap-1">
                    <StatusBadge status={item.archived ? 'archived' : item.status} />
                    {item.archived && <span className="text-xs text-muted">Was {statusLabel(item.status)}</span>}
                    <ReasonLine item={item} />
                  </div>
                </Td>
                <Td>
                  <StageCell item={item} className="w-40" />
                </Td>
                <Td className="text-right">
                  <CostText value={item.cost_usd} />
                </Td>
                <Td className="hidden 2xl:table-cell">
                  <DiffText diff={item.diff} />
                </Td>
                <Td>
                  <div className="flex items-center justify-end gap-1">
                    <PrimaryActionButton item={item} />
                    <RowMenu item={item} onGuide={tourRow ? () => onShowMe(tourRow) : undefined} />
                  </div>
                </Td>
              </motion.tr>
            )
          })}
        </AnimatePresence>
      </TBody>
    </Table>
  )
}
