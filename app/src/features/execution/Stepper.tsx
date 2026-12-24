import * as Collapsible from '@radix-ui/react-collapsible'
import { ChevronRightIcon } from '@radix-ui/react-icons'
import { motion, useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { tourTarget } from '@/features/advisory/tour/target'
import { cn } from '@/lib/cn'
import { medium } from '@/lib/motion'
import { formatUsd } from '@/shell/format'
import { Badge, StatusBadge } from '@/ui'
import {
  allCards,
  formatDuration,
  stageStatus,
  stageTotals,
  toleratedFailures,
  type CardStatus,
  type StageStatus,
  type StepCard,
  type StepGroup,
} from './pipeline'
import { PipelineProgress } from './PipelineProgress'

const CARD_SURFACES: Record<CardStatus, string> = {
  completed: 'bg-positive-tint/50 hover:bg-positive-tint/50',
  failed: 'bg-critical-surface/50 hover:bg-critical-surface/50',
  paused: 'bg-attention-tint/50 hover:bg-attention-tint/50',
  running: 'bg-info-tint/50 hover:bg-info-tint/50',
  pending: 'bg-neutral-tint/50 hover:bg-neutral-tint/50',
  skipped: 'bg-neutral-tint/50 hover:bg-neutral-tint/50',
  aborted: 'bg-neutral-tint/50 hover:bg-neutral-tint/50',
}

export function StepCardButton({
  card,
  selected,
  waiting,
  onSelect,
  disabled,
  tourFailed = false,
}: {
  card: StepCard
  selected: boolean
  /** The gate the run waits at. */
  waiting: boolean
  onSelect?: (card: StepCard) => void
  disabled?: boolean
  /** The failed step a tour points at. */
  tourFailed?: boolean
}) {
  const reduce = useReducedMotion()
  const running = card.status === 'running'
  const context = card.description || card.command || card.type
  const cardLabel = card.name === card.id ? `${card.id}, ${card.status}` : `${card.name} (${card.id}), ${card.status}`
  const contextId = `step-context-${card.id}`
  return (
    <button
      type="button"
      onClick={() => onSelect?.(card)}
      disabled={disabled}
      aria-current={selected ? 'step' : undefined}
      aria-label={cardLabel}
      aria-describedby={contextId}
      data-step={card.id}
      data-status={card.status}
      {...(tourFailed ? tourTarget('failed-step') : {})}
      className={cn(
        'relative flex w-full flex-col gap-2 overflow-hidden rounded-sm border p-3 text-left font-mono text-xs transition-tone disabled:cursor-default',
        CARD_SURFACES[card.status],
        selected ? 'border-ink' : 'border-line',
        waiting && 'border-attention-ink bg-attention-tint/50 hover:bg-attention-tint/50 disabled:hover:bg-attention-tint/50',
        card.status === 'pending' && !selected && 'text-muted',
      )}
    >
      {running && !reduce && (
        <motion.span
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 h-0.5 bg-info-ink"
          animate={{ opacity: [0.35, 1, 0.35] }}
          transition={{ duration: 1.6, repeat: Infinity, ease: 'easeInOut' }}
        />
      )}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-bold text-ink">{card.name || card.id}</p>
          <p id={contextId} className="line-clamp-2 break-words text-muted">{context}</p>
        </div>
        <StatusBadge status={card.status} />
      </div>
      {card.gate && (
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="outline">type: gate</Badge>
          <Badge variant={waiting ? 'attention' : 'outline'}>on_reject: {card.gate.onReject}</Badge>
        </div>
      )}
      {card.loop && card.iterations !== null && card.iterations > 0 && (
        <Badge variant="outline" className="self-start">
          iteration {card.iterations}
          {card.maxIterations ? ` / ${card.maxIterations}` : ''}
        </Badge>
      )}
    </button>
  )
}

function StageHeader({
  group,
  open,
  status,
  hasWorkflowDefinition,
}: {
  group: StepGroup
  open: boolean
  status: StageStatus
  hasWorkflowDefinition: boolean
}) {
  const t = stageTotals(group)
  const metadata = [
    t.durationMs !== null ? formatDuration(t.durationMs) : null,
    t.costUsd > 0 ? formatUsd(t.costUsd) : null,
  ].filter((value): value is string => value !== null)
  return (
    <span className="flex min-w-0 flex-1 items-start gap-2">
      <ChevronRightIcon
        aria-hidden
        className={cn('mt-0.5 shrink-0 text-muted transition-transform motion-reduce:transition-none', open && 'rotate-90')}
      />
      <span className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="flex min-w-0 items-center justify-between gap-2">
          <span className="min-w-0 truncate font-mono text-xs font-semibold tracking-wider text-ink uppercase">
            {group.label}
          </span>
          <StatusBadge status={status === 'paused' ? 'needs_attention' : status} className="shrink-0" />
        </span>
        {hasWorkflowDefinition && (
          <PipelineProgress cards={group.cards} label={`Progress for ${group.label}`} />
        )}
        {metadata.length > 0 && (
          <span className="font-mono text-xs text-muted tabular-nums whitespace-nowrap">
            {metadata.join(' · ')}
          </span>
        )}
      </span>
    </span>
  )
}

/** Stages that should be open on their own: the one running, waiting or failed. */
function liveStages(groups: StepGroup[]): string[] {
  const tolerated = toleratedFailures(groups)
  return groups.filter((g) => ['running', 'paused', 'failed'].includes(stageStatus(g, tolerated))).map((g) => g.label)
}

/**
 * The pipeline: one collapsible row per stage, its status in the header; open, the stage's step
 * cards (buttons that open the step's log). The stage that is running, waiting or failed opens
 * by itself (and again when the run moves on); any other opens on click.
 */
export function Stepper({
  groups,
  selectedId,
  waitingStep,
  onSelect,
  hasWorkflowDefinition,
}: {
  groups: StepGroup[]
  selectedId: string | null
  waitingStep: string | null
  hasWorkflowDefinition: boolean
  onSelect?: (card: StepCard) => void
}) {
  const reduce = useReducedMotion()
  const live = liveStages(groups).join('|')
  const selectedStage = groups.find((g) => g.cards.some((c) => c.id === selectedId))?.label
  const [open, setOpen] = useState<Set<string>>(() => new Set(liveStages(groups)))
  useEffect(() => {
    if (!live) return
    setOpen((prev) => {
      const next = new Set(prev)
      live.split('|').forEach((l) => next.add(l))
      return next.size === prev.size ? prev : next
    })
  }, [live])
  useEffect(() => {
    if (selectedStage) setOpen((prev) => (prev.has(selectedStage) ? prev : new Set(prev).add(selectedStage)))
  }, [selectedStage])
  const tolerated = toleratedFailures(groups)
  // A tour points at the first failure the run stopped on (the failed stage is open by default).
  const failedId = allCards(groups).find((c) => c.status === 'failed' && !tolerated.has(c.id))?.id
  const toggle = (label: string, isOpen: boolean) =>
    setOpen((prev) => {
      const next = new Set(prev)
      if (isOpen) next.add(label)
      else next.delete(label)
      return next
    })

  return (
    <nav aria-label="Pipeline" className="flex flex-col gap-2">
      {groups.map((g, i) => {
        const isOpen = open.has(g.label)
        const status = stageStatus(g, tolerated)
        return (
          <Collapsible.Root key={g.label} open={isOpen} onOpenChange={(o) => toggle(g.label, o)} asChild>
            <motion.section
              aria-label={g.label}
              data-stage-status={status}
              className={cn(
                'min-w-0 rounded-sm border',
                status === 'paused' ? 'border-attention-ink' : status === 'failed' ? 'border-critical' : 'border-line',
              )}
              initial={reduce ? false : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ ...medium, delay: reduce ? 0 : i * 0.03 }}
            >
              <h3>
                <Collapsible.Trigger className="flex w-full items-center gap-2 rounded-sm px-3 py-2.5 text-left transition-tone hover:bg-paper">
                  <StageHeader
                    group={g}
                    open={isOpen}
                    status={status}
                    hasWorkflowDefinition={hasWorkflowDefinition}
                  />
                </Collapsible.Trigger>
              </h3>
              <Collapsible.Content>
                <ol className="flex flex-col gap-2 border-t border-line p-2">
                  {g.cards.map((c) => (
                    <li key={c.id}>
                      <StepCardButton
                        card={c}
                        selected={selectedId === c.id}
                        waiting={waitingStep === c.id}
                        tourFailed={c.id === failedId}
                        onSelect={onSelect}
                      />
                    </li>
                  ))}
                </ol>
              </Collapsible.Content>
            </motion.section>
          </Collapsible.Root>
        )
      })}
    </nav>
  )
}
