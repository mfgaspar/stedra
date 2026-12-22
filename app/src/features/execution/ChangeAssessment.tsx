import { errorMessage } from '@/api/client'
import type { ChangeAssessment as Assessment } from '@/api/types'
import { Badge, Panel } from '@/ui'

function Commit({ value }: { value: string | null }) {
  return value ? <code className="break-all">{value}</code> : <span>Unavailable</span>
}

export function ChangeAssessment({
  assessment,
  loading,
  error,
}: {
  assessment: Assessment | undefined
  loading: boolean
  error: Error | null
}) {
  const merge = assessment?.merge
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
        {loading ? (
          <p className="text-sm text-muted">Checking current Git refs…</p>
        ) : error ? (
          <p role="alert" className="text-sm text-critical-ink">Assessment unavailable: {errorMessage(error)}</p>
        ) : !assessment || !merge ? (
          <p role="alert" className="text-sm text-critical-ink">Assessment response is missing.</p>
        ) : (
          <div className="flex flex-col gap-4 text-sm">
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
          </div>
        )}
      </Panel>
    </section>
  )
}
