import { Badge, ErrorNote, Sheet, SheetContent } from '@/ui'
import { useStepRecords } from '@/api/queries'
import { errorMessage } from '@/api/client'
import type { RunEvent } from '@/api/types'
import { collectExecutedTests, TEST_GROUPS, type TestGroup } from './testResults'

export function ExecutedTestsSheet({
  open,
  onOpenChange,
  runId,
  events,
  shellExecIds,
  group,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  runId: string | undefined
  events: RunEvent[]
  shellExecIds: string[]
  group: TestGroup
}) {
  const records = useStepRecords(runId, shellExecIds, open)
  const tests = collectExecutedTests(events, records.flatMap((query) => query.data ? [query.data] : []))
    .filter((test) => test.group === group)
  const loading = open && records.some((query) => query.isPending)
  const error = records.find((query) => query.isError)?.error
  const groupLabel = TEST_GROUPS[group]

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent title={`${groupLabel} results`} description={runId ?? 'Selected run'} width={720}>
        <div className="flex flex-col gap-4 p-5">
          <p className="text-sm text-muted">
            This list uses recorded test, security, and lint command output. Results are grouped from step
            names, commands, and test paths; unlabeled test commands appear under Unit tests. The test
            matrix counts are sample data and are not connected to these results.
          </p>
          {error && <ErrorNote>Couldn&apos;t load all shell-step results: {errorMessage(error)}</ErrorNote>}
          {loading ? (
            <p role="status" className="font-mono text-xs text-muted">Loading captured test results…</p>
          ) : tests.length === 0 ? (
            <p className="font-mono text-xs text-muted">
              No recorded command output could be matched to {groupLabel}.
            </p>
          ) : (
            <ol aria-label={`${groupLabel} results`} className="flex flex-col gap-3">
              {tests.map((test) => (
                <li key={test.id} className="rounded-sm border border-line p-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <code className="min-w-0 flex-1 whitespace-pre-wrap break-all font-mono text-xs">{test.command}</code>
                    <Badge variant={test.status === 'passed' ? 'positive' : test.status === 'failed' ? 'critical' : 'outline'}>
                      {test.status === 'unknown' ? 'result unavailable' : test.status}
                    </Badge>
                  </div>
                  {test.summary && <p className="mt-2 font-mono text-xs text-muted">{test.summary}</p>}
                  {test.cases.length > 0 ? (
                    <ul className="mt-3 divide-y divide-line border-t border-line">
                      {test.cases.map((testCase) => (
                        <li key={`${testCase.name}-${testCase.status}`} className="flex items-start gap-2 py-2 font-mono text-xs">
                          <Badge variant={testCase.status === 'passed' ? 'positive' : testCase.status === 'failed' ? 'critical' : 'outline'}>
                            {testCase.status}
                          </Badge>
                          <span className="break-all">{testCase.name}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-3 text-sm text-muted">
                      Individual test names were not listed in the captured output.
                    </p>
                  )}
                  {test.output && (
                    <details className="mt-3 border-t border-line pt-2">
                      <summary className="cursor-pointer font-mono text-xs focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
                        Show recorded output
                      </summary>
                      <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-xs">{test.output}</pre>
                    </details>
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
