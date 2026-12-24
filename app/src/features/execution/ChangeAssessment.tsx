import { errorMessage } from '@/api/client'
import type { ChangeAssessment as Assessment, ReviewScores } from '@/api/types'
import { Badge, Panel, Tip } from '@/ui'

function Commit({ value }: { value: string | null }) {
  return value ? <code className="break-all">{value}</code> : <span>Unavailable</span>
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
  return (
    <section aria-label="Current branch assessment">
      <Panel title="Current branch assessment">
        <div className="flex flex-col gap-4 text-sm">
          {loading ? (
            <p className="text-sm text-muted">Checking current Git refs…</p>
          ) : error ? (
            <p role="alert" className="text-sm text-critical-ink">Assessment unavailable: {errorMessage(error)}</p>
          ) : !assessment || !merge ? (
            <p role="alert" className="text-sm text-critical-ink">Assessment response is missing.</p>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">Git integration</span>
                <Badge variant={merge.status === 'fast_forward' || merge.status === 'already_integrated' ? 'positive' : 'attention'}>
                  {label}
                </Badge>
              </div>
              {merge.reason && <p>{merge.reason}</p>}
              <dl className="grid gap-2 font-mono text-xs">
                <div><dt className="text-muted">Default ({merge.target_branch})</dt><dd><Commit value={merge.target_sha} /></dd></div>
                <div><dt className="text-muted">Feature commit</dt><dd><Commit value={merge.feature_sha} /></dd></div>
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
              <p className="text-xs text-muted">Current branch only, not the selected run. CI, reviews, and behavioral compatibility are not checked. Checked {new Date(assessment.as_of).toLocaleString()}.</p>
              <div className="border-t border-line pt-3">
                <p className="font-semibold">Blast radius: Unknown</p>
                <p className="text-muted">{assessment.blast_radius.reason}</p>
              </div>
              <div className="border-t border-line pt-3">
                <p className="font-semibold">Production disruption: Unknown</p>
                <p className="text-muted">{assessment.production_disruption.reason}</p>
              </div>
            </>
          )}
          {scores.length > 0 && (
            <section aria-label="Selected run review scores" className="border-t border-line pt-3">
              <h3 className="mb-3 font-semibold">Review scores · selected run</h3>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {scores.map((metric) => {
                  const quality = metric.direction === 'higher-better'
                  const direction = quality ? 'higher is better' : 'higher is worse'
                  const gradient = quality
                    ? 'linear-gradient(to right, var(--critical), var(--attention-ink), var(--positive-ink))'
                    : 'linear-gradient(to right, var(--positive-ink), var(--attention-ink), var(--critical))'
                  return (
                    <div key={metric.key} className="min-w-0 rounded-sm border border-line p-3">
                      <div className="mb-2 flex items-start justify-between gap-2">
                        <Tip content={metric.description}>
                          <span tabIndex={0} className="cursor-help underline decoration-dotted underline-offset-2">
                            {metric.label}
                          </span>
                        </Tip>
                        <span className="shrink-0 font-mono text-xs tabular-nums">{metric.score} / 100</span>
                      </div>
                      <div
                        role="progressbar"
                        aria-label={metric.label}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={metric.score}
                        aria-valuetext={`${metric.score} out of 100; ${direction}`}
                        data-direction={metric.direction}
                        className="h-2 overflow-hidden rounded-full bg-paper-2"
                      >
                        <div aria-hidden className="h-full" style={{ width: `${metric.score}%`, background: gradient }} />
                      </div>
                    </div>
                  )
                })}
              </div>
            </section>
          )}
        </div>
      </Panel>
    </section>
  )
}
