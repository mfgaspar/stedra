import { cn } from '@/lib/cn'
import { stepProgress, type CardStatus, type StepCard } from './pipeline'

const OUTCOMES = [
  { key: 'executed', text: 'text-ink' },
  { key: 'missing', text: 'text-muted' },
  { key: 'failed', text: 'text-critical-ink' },
] as const

const STEP_TONES: Record<CardStatus, string> = {
  completed: 'bg-positive-ink',
  running: 'bg-info-ink',
  paused: 'bg-attention-ink',
  aborted: 'bg-line-strong',
  skipped: 'bg-line-strong',
  pending: 'bg-line',
  failed: 'bg-critical',
}

export function PipelineProgress({
  cards,
  label,
}: {
  cards: StepCard[]
  label: string
}) {
  const summary = stepProgress(cards)
  if (summary.total === 0) return null

  const counts = {
    executed: summary.executed,
    missing: summary.missing,
    failed: summary.failed,
  }
  const accessibleSummary = OUTCOMES
    .map(({ key }) => `${counts[key]} ${key}`)
    .join(', ')

  return (
    <span
      role="group"
      aria-label={`${label}: ${accessibleSummary}`}
      className="flex min-w-0 flex-col gap-1"
    >
      <span className="flex flex-wrap gap-x-2 gap-y-0.5 font-mono text-xs tabular-nums">
        {OUTCOMES.map(({ key, text }) =>
          counts[key] > 0 ? (
            <span key={key} className={cn(text, 'whitespace-nowrap')}>
              {counts[key]} {key}
            </span>
          ) : null,
        )}
      </span>
      <span aria-hidden className="flex h-1.5 w-full gap-0.5 overflow-hidden rounded-[1px] bg-paper-2">
        {cards.map((card) => (
          <span
            key={card.id}
            data-step-status={card.status}
            className={cn('h-full min-w-0 flex-1', STEP_TONES[card.status])}
          />
        ))}
      </span>
    </span>
  )
}
