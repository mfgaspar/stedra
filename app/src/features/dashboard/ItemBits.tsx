import type { ReviewScores } from '@/api/types'
import type { WorkItem } from '@/api/types'
import { cn } from '@/lib/cn'
import { formatUsd } from '@/shell/format'
import { Badge, Progress, STATUS_META, Tip } from '@/ui'

/** `P0` in critical ink as text only (never a red fill); P1/P2 neutral outline. */
export function PriorityBadge({ priority }: { priority: WorkItem['priority'] }) {
  return (
    <Badge variant="outline" className={cn(priority === 'P0' && 'border-critical/40 text-critical-ink')}>
      <span className="sr-only">Priority </span>
      {priority}
    </Badge>
  )
}

export function LabelChip({ label }: { label: string }) {
  return (
    <Badge variant="neutral" className="font-medium">
      {label}
    </Badge>
  )
}

export const typeLabel = (t: WorkItem['type']) => (t === 'bug' ? 'Bug' : 'Feature')

/** Current step (mono) and the `n/N` bar. */
export function StageCell({ item, className }: { item: WorkItem; className?: string }) {
  const p = item.progress
  const step = item.current_step ?? (item.status === 'completed' ? 'done' : item.status === 'queued' ? 'queued' : '—')
  return (
    <div className={cn('flex min-w-0 flex-col gap-1', className)}>
      <div className="flex items-baseline justify-between gap-2 font-mono text-xs">
        <span className="truncate text-ink">{step}</span>
        {p && <span className="shrink-0 tabular-nums text-muted">{`${p.step}/${p.of}`}</span>}
      </div>
      <Progress
        hideLabel
        label={`Workflow stage of ${item.key}`}
        value={p ? p.step : 0}
        max={p?.of || 1}
        valueText={p ? `${p.step}/${p.of}` : undefined}
        tone={STATUS_META[item.status].progress}
      />
    </div>
  )
}

export function CostText({ value }: { value: number }) {
  return <span className="font-mono text-sm tabular-nums">{formatUsd(value)}</span>
}

/** `+85 −0 · 5 files`. */
export function DiffText({ diff }: { diff: WorkItem['diff'] }) {
  if (!diff.files && !diff.added && !diff.removed) return <span className="font-mono text-xs text-muted">—</span>
  return (
    <span className="font-mono text-xs whitespace-nowrap tabular-nums">
      <span className="text-positive-ink">+{diff.added}</span>{' '}
      <span className="text-critical-ink">−{diff.removed}</span>
      <span className="text-muted">{` · ${diff.files} file${diff.files === 1 ? '' : 's'}`}</span>
    </span>
  )
}

const REVIEW_SCORE_METRICS = [
  {
    key: 'code_quality',
    label: 'Quality',
    detailLabel: 'Code quality',
    initial: 'Q',
    description: 'Overall quality across correctness, readability, architecture, security, and performance. Higher is better.',
    higherIsBetter: true,
  },
  {
    key: 'overall_risk',
    label: 'Risk',
    detailLabel: 'Overall risk',
    initial: 'R',
    description: 'Likelihood and impact of material defects in the reviewed change. Higher is worse.',
    higherIsBetter: false,
  },
  {
    key: 'blast_radius',
    label: 'Blast',
    detailLabel: 'Blast radius',
    initial: 'B',
    description: 'Plausible scope of consumers, data, or services affected if the change fails. Higher is worse.',
    higherIsBetter: false,
  },
  {
    key: 'production_disruption',
    label: 'Disruption',
    detailLabel: 'Production disruption',
    initial: 'D',
    description: 'Plausible likelihood and severity of operational disruption if the change is released. Higher is worse.',
    higherIsBetter: false,
  },
] as const

export function reviewScoreTone(score: number, higherIsBetter: boolean): string {
  if (higherIsBetter) {
    return score < 40 ? 'text-critical-ink' : score < 60 ? 'text-attention-ink' : 'text-positive-ink'
  }
  return score < 40 ? 'text-positive-ink' : score < 60 ? 'text-attention-ink' : 'text-critical-ink'
}

export function ReviewScoresInline({
  itemKey,
  scores,
}: {
  itemKey: string
  scores: ReviewScores | null | undefined
}) {
  const available = REVIEW_SCORE_METRICS.flatMap((metric) => {
    const score = scores?.[metric.key]
    return typeof score === 'number' && Number.isInteger(score) && score >= 0 && score <= 100
      ? [{ ...metric, score }]
      : []
  })
  if (available.length === 0) return null

  return (
    <div
      role="group"
      aria-label={`Review scores for ${itemKey}`}
      className="mt-1 flex flex-nowrap items-center gap-1"
    >
      {available.map((metric) => {
        const tone = reviewScoreTone(metric.score, metric.higherIsBetter)
        const surface =
          tone === 'text-positive-ink'
            ? 'bg-positive-tint'
            : tone === 'text-attention-ink'
              ? 'bg-attention-tint'
              : 'bg-critical-surface'

        return (
          <Tip
            key={metric.key}
            content={
              <>
                <strong>{metric.detailLabel} · {metric.score}</strong>
                <br />
                {metric.description}
              </>
            }
          >
            <button
              type="button"
              aria-label={`${metric.detailLabel} score ${metric.score}`}
              className={cn(
                'inline-flex min-h-8 items-center gap-1 whitespace-nowrap rounded-control px-1.5 font-mono text-xs font-medium tabular-nums transition-tone pointer-coarse:min-h-11 pointer-coarse:min-w-11',
                tone,
                surface,
              )}
            >
              <span aria-hidden="true">{metric.initial}</span>
              <span>{metric.score}</span>
            </button>
          </Tip>
        )
      })}
    </div>
  )
}

/** The reason line under a status ("paused by local", the abort reason, the failure). */
export function ReasonLine({ item, className }: { item: WorkItem; className?: string }) {
  const text = item.start_error ?? item.reason
  if (!text) return null
  return (
    // Clamped to two lines; the whole text is in the DOM for screen readers, the Tip shows it on hover.
    <Tip content={text}>
      <p className={cn('line-clamp-2 max-w-64 text-xs text-muted', className)}>{text}</p>
    </Tip>
  )
}
