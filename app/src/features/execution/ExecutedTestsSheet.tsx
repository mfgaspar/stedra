import { Badge, Button, ErrorNote, Sheet, SheetContent } from '@/ui'
import { useStepRecords } from '@/api/queries'
import { errorMessage } from '@/api/client'
import type { RunEvent } from '@/api/types'
import { collectExecutedTests, TEST_GROUPS, type TestGroup } from './testResults'

function reportCounts(report: ReturnType<typeof collectExecutedTests>[number]): string {
  if (report.status === 'unknown') return 'No validated test outcomes'
  const counts = [
    report.total === null ? null : `${report.total} ${report.total === 1 ? 'test' : 'tests'}`,
    report.passed === null || report.passed === 0 ? null : `${report.passed} passed`,
    report.failed === null || report.failed === 0 ? null : `${report.failed} failed`,
    report.skipped === null || report.skipped === 0 ? null : `${report.skipped} skipped`,
  ].filter((count): count is string => count !== null)
  return counts.join(' · ') || 'Test outcome recorded'
}

function evidenceLabel(report: ReturnType<typeof collectExecutedTests>[number]): string {
  if (report.evidence_source === 'framework') {
    const reporter = report.reporter ? ` · ${report.reporter}` : ''
    return `Framework-generated · ${report.framework ?? 'unknown framework'}${reporter}`
  }
  if (report.evidence_source === 'output_derived') {
    return report.schema_version < 2
      ? 'Historical output-derived evidence'
      : 'Output-derived evidence (not framework-generated)'
  }
  return {
    unsupported: 'Framework report unavailable',
    invalid: 'Framework report invalid',
    interrupted: 'Framework report interrupted',
    generated: 'Framework report unavailable',
  }[report.report_state]
}

function unavailableReason(report: ReturnType<typeof collectExecutedTests>[number]): string {
  return {
    unsupported: 'No supported machine-readable framework report was produced for this step.',
    invalid: 'The report could not be validated, so no test cases are shown as verified.',
    interrupted: 'Execution ended before the framework report was completed.',
    generated: 'No validated framework report is available for this step.',
  }[report.report_state]
}

export function ExecutedTestsSheet({
  open,
  onOpenChange,
  runId,
  events,
  stepExecIds,
  group,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  runId: string | undefined
  events: RunEvent[]
  stepExecIds: string[]
  group: TestGroup
}) {
  const records = useStepRecords(runId, stepExecIds, open)
  const tests = collectExecutedTests(events, records.flatMap((query) => query.data ? [query.data] : []))
    .filter((test) => test.group === group)
  const loading = open && records.some((query) => query.isPending)
  const error = records.find((query) => query.isError)?.error
  const groupLabel = TEST_GROUPS[group]

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        title={`${groupLabel} results`}
        description={runId ?? 'Selected run'}
        width={720}
        className="test-report-sheet"
      >
        <div className="test-report-print-root flex flex-col gap-4 p-5">
          <div className="print-only">
            <h1 className="text-heading font-bold">Test evidence report</h1>
            <p className="font-mono text-xs">Run: {runId ?? 'Selected run'}</p>
          </div>
          <div className="flex justify-end print-hidden">
            <Button size="sm" variant="secondary" onClick={() => window.print()}>
              Print / Save as PDF
            </Button>
          </div>
          <p className="text-sm text-muted">
            Saved test evidence for this run. The sample counts in the test matrix are separate from these results.
          </p>
          {error && <ErrorNote>Couldn&apos;t load all test evidence: {errorMessage(error)}</ErrorNote>}
          {loading ? (
            <p role="status" className="font-mono text-xs text-muted">Loading saved test evidence…</p>
          ) : tests.length === 0 ? (
            <p className="font-mono text-xs text-muted">
              No recorded test evidence could be matched to {groupLabel}.
            </p>
          ) : (
            <ol aria-label={`${groupLabel} results`} className="flex flex-col gap-3">
              {tests.map((test) => (
                <li key={test.id} className="rounded-sm border border-line p-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <h3 className="min-w-0 flex-1 font-semibold">{test.suite}</h3>
                    <Badge variant={test.status === 'passed' ? 'positive' : test.status === 'failed' ? 'critical' : 'outline'}>
                      {test.status === 'unknown' ? 'outcome unavailable' : test.status}
                    </Badge>
                  </div>
                  <p className="mt-2 text-sm text-muted">
                    Evidence: <span className="font-medium text-ink">{evidenceLabel(test)}</span>
                  </p>
                  <p className="mt-1 font-mono text-xs text-muted">
                    Step: {test.step_id || 'Unavailable'}
                  </p>
                  <p className="mt-2 font-mono text-xs text-muted">{reportCounts(test)}</p>
                  {test.evidence_source === 'unavailable' && (
                    <p className="mt-3 text-sm text-muted">{unavailableReason(test)}</p>
                  )}
                  {test.inconsistent && (
                    <ErrorNote>
                      Recorded test case outcomes conflict with the test process result.
                    </ErrorNote>
                  )}
                  {test.evidence_source === 'unavailable' ? null : test.cases.length > 0 ? (
                    <ul className="mt-3 divide-y divide-line border-t border-line">
                      {test.cases.map((testCase) => (
                        <li key={`${testCase.name}-${testCase.status}`} className="flex flex-col gap-1 py-2">
                          <div className="flex items-start gap-2 font-mono text-xs">
                            <Badge variant={testCase.status === 'passed' ? 'positive' : testCase.status === 'failed' ? 'critical' : 'outline'}>
                              {testCase.status}
                            </Badge>
                            <span className="break-all">{testCase.name}</span>
                          </div>
                          {testCase.detail && (
                            <p className="whitespace-pre-wrap break-words pl-1 font-mono text-xs text-muted">
                              {testCase.detail}
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-3 text-sm text-muted">
                      {test.total === null
                        ? 'Individual test names and outcomes were not captured.'
                        : `Individual test names and outcomes were not captured for ${test.total} tests.`}
                    </p>
                  )}
                  {test.cases.length > 0 && test.total !== null && test.cases.length < test.total && (
                    <p className="mt-3 text-sm text-muted">
                      Case-level details were captured for {test.cases.length} of {test.total} tests.
                    </p>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}
