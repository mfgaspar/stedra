import { useMemo } from 'react'
import type { RunEvent } from '@/api/types'
import { Terminal } from '@/ui'
import { runNoticesFor } from './logLines'

/** Run-level notices, separate from any selected step's event log. */
export function RunNotices({ events }: { events: RunEvent[] }) {
  const lines = useMemo(() => runNoticesFor(events), [events])
  if (!lines.length) return null

  return (
    <Terminal
      className="h-auto"
      lines={lines}
      label="Run notices"
      header={<span className="font-semibold text-term-text">Run notices</span>}
    />
  )
}
