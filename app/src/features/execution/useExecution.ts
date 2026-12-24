import { useEffect, useMemo, useRef, useState } from 'react'
import { useChangeAssessment, useChanges, useRun, useRunEventLog, useRunNotices, useWorkflow, useWorkItem } from '@/api/queries'
import { useRunEvents } from '@/api/sse'
import type { RunEvent, StepChanges } from '@/api/types'
import { buildPipeline } from './pipeline'

/**
 * The item's latest run remains live for actions; the selected run supplies its own pipeline,
 * events and changes. `stream: false` (mobile: no live stream) never opens the event stream.
 */
export function useExecution(
  repo: string | undefined,
  key: string | undefined,
  { stream: streamOn = true }: { stream?: boolean } = {},
) {
  const item = useWorkItem(repo, key)
  const assessment = useChangeAssessment(repo, key, !!item.data?.branch)
  const latestRunId = item.data?.run_id ?? undefined
  const runIds = item.data?.run_ids ?? []
  const [selection, setSelection] = useState<{ itemKey: string; runId: string } | null>(null)
  const itemKey = `${repo}/${key}`
  const runId = selection?.itemKey === itemKey && runIds.includes(selection.runId) ? selection.runId : latestRunId
  const latestRun = useRun(latestRunId)
  const historicalRun = useRun(runId !== latestRunId ? runId : undefined)
  const run = runId === latestRunId ? latestRun : historicalRun
  const workflow = useWorkflow(repo, run.data?.workflow_id ?? (runId === latestRunId ? item.data?.workflow : undefined))
  const runStatus = run.data?.status
  const live = runStatus === 'created' || runStatus === 'running'
  const latestLive = latestRun.data?.status === 'created' || latestRun.data?.status === 'running'

  const stream = useRunEvents(latestRunId, { enabled: latestLive && streamOn })
  const log = useRunEventLog(runId, { enabled: !!run.data && !live })
  const noticeLog = useRunNotices(runId, { enabled: !streamOn && live, live: !streamOn && live })
  const changes = useChanges(runId)
  const selectRun = (id: string) => {
    if (runIds.includes(id)) setSelection({ itemKey, runId: id })
  }

  // The stored log and the changes go stale when the run moves on: refetch on each change of
  // status, and the changes on each poll while it runs.
  const prevStatus = useRef(runStatus)
  const { refetch: refetchLog } = log
  const { refetch: refetchChanges } = changes
  useEffect(() => {
    if (prevStatus.current && runStatus && prevStatus.current !== runStatus) {
      if (!live) void refetchLog()
      void refetchChanges()
    }
    prevStatus.current = runStatus
  }, [runStatus, live, refetchLog, refetchChanges])
  useEffect(() => {
    if (live && run.dataUpdatedAt) void refetchChanges()
  }, [live, run.dataUpdatedAt, refetchChanges])

  const events: RunEvent[] = live && runId === latestRunId
    ? stream.events
    : (log.data ?? (runId === latestRunId ? stream.events : []))
  const runNoticeEvents = !streamOn && live ? noticeLog.data?.notices ?? [] : events
  const definition = workflow.data?.id === run.data?.workflow_id || (runId === latestRunId && !run.data)
    ? workflow.data?.definition
    : undefined
  const steps = run.data?.steps
  const completed = runStatus === 'completed'
  const groups = useMemo(() => buildPipeline(definition, steps ?? [], completed), [definition, steps, completed])
  const changesByExec = useMemo(() => {
    const m = new Map<string, StepChanges>()
    for (const s of changes.data?.steps ?? []) m.set(s.exec_id, s)
    return m
  }, [changes.data])

  return {
    item,
    assessment,
    run,
    latestRun,
    workflow,
    runId,
    runIds,
    latestRunId,
    selectRun,
    live,
    stream,
    events,
    runNoticeEvents,
    eventsLoading: !live && !!runId && log.isPending && !run.error,
    eventsError: run.error ?? (live && runId === latestRunId ? stream.error : log.error),
    hasWorkflowDefinition: !!definition,
    groups,
    changesByExec,
    changes,
  }
}

export type Execution = ReturnType<typeof useExecution>
