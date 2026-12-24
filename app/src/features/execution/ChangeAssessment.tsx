import { ArrowDownIcon, ArrowUpIcon, InfoCircledIcon } from '@radix-ui/react-icons'
import { errorMessage } from '@/api/client'
import type { ChangeAssessment as Assessment, ReviewScores } from '@/api/types'
import { reviewScoreTone } from '@/features/dashboard/ItemBits'
import { cn } from '@/lib/cn'
import { Badge, IconButton, Panel, Tip } from '@/ui'

/** Short SHA; the full one is in the tooltip on hover or focus. */
function Commit({ value }: { value: string | null }) {
  return value ? (
    <Tip content={value}>
      <code tabIndex={0} className="cursor-help">{value.slice(0, 8)}</code>
    </Tip>
  ) : (
    <span className="text-muted">Unavailable</span>
  )
}

const SCORE_METRICS = [
  {
    key: 'code_quality',
    label: 'Code quality',
    description: 'Overall quality across correctness, readability, architecture, security, and performance. Higher is better.',
    direction: 'higher-better',
  },
  {
    key: 'overall_risk',
    label: 'Overall risk',
    description: 'Likelihood and impact of material defects in the reviewed change. Higher is worse.',
    direction: 'higher-worse',
  },
  {
    key: 'blast_radius',
    label: 'Blast radius',
    description: 'Plausible scope of consumers, data, or services affected if the change fails. Higher is worse.',
    direction: 'higher-worse',
  },
  {
    key: 'production_disruption',
    label: 'Production disruption',
    description: 'Plausible likelihood and severity of operational disruption if the change is released. Higher is worse.',
    direction: 'higher-worse',
  },
] as const

type Metric = (typeof SCORE_METRICS)[number] & { score: number }

/** The word carries the band so colour is never the only signal; thresholds match `reviewScoreTone`. */
function scoreBand(score: number, higherIsBetter: boolean): string {
  const [low, mid, high] = higherIsBetter ? ['Poor', 'Fair', 'Good'] : ['Low', 'Medium', 'High']
  return score < 40 ? low : score < 60 ? mid : high
}

function ScoreRow({ metric }: { metric: Metric }) {
  const higherIsBetter = metric.direction === 'higher-better'
  const tone = reviewScoreTone(metric.score, higherIsBetter)
  return (
    <li className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-3">
        <span className="flex min-w-0 items-center gap-1">
          {metric.label}
          <Tip content={metric.description}>
            <IconButton
              size="sm"
              variant="ghost"
              className="size-6 text-muted hover:text-ink pointer-coarse:size-11"
              aria-label={`${metric.label} score description`}
            >
              <InfoCircledIcon aria-hidden />
            </IconButton>
          </Tip>
        </span>
        <span className="flex shrink-0 items-baseline gap-2 font-mono text-xs tabular-nums">
          <span className={cn('font-semibold', tone)}>{scoreBand(metric.score, higherIsBetter)}</span>
          <span className="w-16 text-right">
            {metric.score}
            <span className="text-muted"> / 100</span>
          </span>
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={metric.label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={metric.score}
        aria-valuetext={`${metric.score} out of 100; ${higherIsBetter ? 'higher is better' : 'higher is worse'}`}
        data-direction={metric.direction}
        className="h-1 overflow-hidden rounded-[1px] bg-line"
      >
        <div aria-hidden className={cn('h-full bg-current', tone)} style={{ width: `${metric.score}%` }} />
      </div>
    </li>
  )
}

/** Each group states which direction is good, since quality and risk scores run opposite ways. */
function ScoreGroup({ title, higherIsBetter, metrics }: { title: string; higherIsBetter: boolean; metrics: Metric[] }) {
  const Arrow = higherIsBetter ? ArrowUpIcon : ArrowDownIcon
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3 border-b border-line pb-1 font-mono text-xs">
        <h4 className="font-semibold">{title}</h4>
        <span className="flex items-center gap-1">
          <Arrow aria-hidden />
          {higherIsBetter ? 'Higher is better' : 'Lower is better'}
        </span>
      </div>
      <ul className="flex flex-col gap-3">
        {metrics.map((metric) => <ScoreRow key={metric.key} metric={metric} />)}
      </ul>
    </div>
  )
}

const BLOCK = 'border-t border-line px-4 py-4 first:border-t-0'

export function ChangeAssessment({
  assessment,
  loading,
  error,
  reviewScores,
}: {
  assessment: Assessment | undefined
  loading: boolean
  error: Error | null
  reviewScores?: ReviewScores | null
}) {
  const merge = assessment?.merge
  const scores = SCORE_METRICS.flatMap((metric) => {
    const score = reviewScores?.[metric.key]
    return typeof score === 'number' && Number.isInteger(score) && score >= 0 && score <= 100
      ? [{ ...metric, score }]
      : []
  })
  const label = merge?.status === 'fast_forward'
    ? 'Fast-forward eligible (committed snapshot)'
    : merge?.status === 'diverged'
      ? 'Cannot fast-forward'
      : merge?.status === 'already_integrated'
        ? 'Already integrated'
        : 'Unknown'
  const healthy = merge?.status === 'fast_forward' || merge?.status === 'already_integrated'
  const sameCommit = !!merge?.feature_sha && merge.feature_sha === merge.target_sha
  const quality = scores.filter((metric) => metric.direction === 'higher-better')
  const risks = scores.filter((metric) => metric.direction === 'higher-worse')
  return (
    <section aria-label="Current branch assessment">
      <Panel title="Current branch assessment" flush>
        <div className="flex flex-col text-sm">
          {loading ? (
            <p className={cn(BLOCK, 'text-muted')}>Checking current Git refs…</p>
          ) : error ? (
            <p role="alert" className={cn(BLOCK, 'text-critical-ink')}>Assessment unavailable: {errorMessage(error)}</p>
          ) : !assessment || !merge ? (
            <p role="alert" className={cn(BLOCK, 'text-critical-ink')}>Assessment response is missing.</p>
          ) : (
            <div className={cn(BLOCK, 'flex flex-col gap-3')}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">Git integration</h3>
                <Badge variant={healthy ? 'positive' : 'attention'}>{label}</Badge>
              </div>
              {!healthy && merge.reason && <p>{merge.reason}</p>}
              <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1 font-mono text-xs">
                {sameCommit ? (
                  <>
                    <dt className="break-all text-muted">{merge.target_branch} and feature branch</dt>
                    <dd><Commit value={merge.target_sha} /></dd>
                  </>
                ) : (
                  <>
                    <dt className="break-all text-muted">Default ({merge.target_branch})</dt>
                    <dd><Commit value={merge.target_sha} /></dd>
                    <dt className="text-muted">Feature commit</dt>
                    <dd><Commit value={merge.feature_sha} /></dd>
                  </>
                )}
              </dl>
              {merge.trial === 'clean' && <p>Trial merge: clean. Stedra still requires a fast-forward.</p>}
              {merge.trial === 'conflicts' && (
                <div>
                  <p>Trial merge: conflicts. Stedra cannot fast-forward.</p>
                  {merge.conflicting_paths.length > 0 && (
                    <ul className="mt-1 list-inside list-disc font-mono text-xs">
                      {merge.conflicting_paths.map((path) => <li key={path} className="break-all">{path}</li>)}
                    </ul>
                  )}
                </div>
              )}
              {merge.uncommitted_changes === true && (
                <p className="text-attention-ink">Uncommitted changes are not included in this assessment.</p>
              )}
              {merge.uncommitted_changes === null && merge.feature_sha && (
                <p className="text-muted">No feature checkout available; working changes could not be checked.</p>
              )}
              <p className="text-xs text-muted">
                Branch as of {new Date(assessment.as_of).toLocaleString()}, not the selected run. CI, reviews and
                behavioral compatibility are not checked.
              </p>
            </div>
          )}
          {scores.length > 0 && (
            <section aria-label="Selected run review scores" className={cn(BLOCK, 'flex flex-col gap-5')}>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="font-semibold">Review scores</h3>
                <span className="text-xs text-muted">Selected run</span>
              </div>
              {quality.length > 0 && <ScoreGroup title="Quality" higherIsBetter metrics={quality} />}
              {risks.length > 0 && <ScoreGroup title="Risk" higherIsBetter={false} metrics={risks} />}
            </section>
          )}
        </div>
      </Panel>
    </section>
  )
}
