import { ChevronDownIcon, ChevronUpIcon, Cross2Icon, PauseIcon, PlayIcon } from '@radix-ui/react-icons'
import { useMemo, useState } from 'react'
import type { RunEvent } from '@/api/types'
import { ActivityItem } from '@/features/activity/ActivityItem'
import { normalizeRunActivities } from '@/features/activity/activityModel'
import { Button, IconButton, Panel, Terminal, Toggle, type TerminalLine } from '@/ui'
import { linesFor } from './logLines'
import type { StepCard } from './pipeline'

/** The step log (desktop): the step's events on the dark canvas. */
export function StepLog({
  card,
  events,
  live,
  loading,
  onClose,
}: {
  card: StepCard
  events: RunEvent[]
  /** The run streams right now. */
  live: boolean
  loading: boolean
  onClose: () => void
}) {
  const execIds = useMemo(() => card.execs.map((e) => e.exec_id), [card.execs])
  const lines = useMemo(() => linesFor(events, execIds), [events, execIds])
  const activities = useMemo(
    () => new Map(normalizeRunActivities(events, execIds).map((entry) => [entry.id, entry])),
    [events, execIds],
  )
  const [frozen, setFrozen] = useState<TerminalLine[] | null>(null)
  const [collapsed, setCollapsed] = useState(false)
  const shown = frozen ?? lines
  const buffered = frozen ? lines.length - frozen.length : 0
  // Only the step that is running now is working; the others are done.
  const streaming = live && card.status === 'running'
  const title = card.command ?? card.id
  // A running step has no engine on its record yet: take it from its engine_started event.
  const latestExecId = card.execs.at(-1)?.exec_id
  const started = useMemo(
    () =>
      latestExecId
        ? [...events].reverse().find((e) => e.type === 'engine_started' && e.exec_id === latestExecId)
        : undefined,
    [events, latestExecId],
  )
  const engine = card.engine ?? (started?.type === 'engine_started' ? started.engine : null)
  const model = card.model

  return (
    <Panel
      aria-label={`Step log: ${card.id}`}
      title="Step log"
      flush
      actions={
        <>
          {streaming && (
            <Toggle asChild pressed={!!frozen} onPressedChange={(on) => setFrozen(on ? lines : null)}>
              <Button size="sm" variant="secondary">
                {frozen ? <PlayIcon /> : <PauseIcon />}
                {frozen ? `Resume${buffered > 0 ? ` (${buffered} new)` : ''}` : 'Pause stream'}
              </Button>
            </Toggle>
          )}
          <span aria-hidden="true" className="font-mono text-xs text-muted">
            Click to {collapsed ? 'expand' : 'collapse'} log
          </span>
          <IconButton
            aria-label={collapsed ? 'Expand the step log' : 'Collapse the step log'}
            aria-expanded={!collapsed}
            size="sm"
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <ChevronDownIcon /> : <ChevronUpIcon />}
          </IconButton>
          <IconButton aria-label="Close the step log" size="sm" onClick={onClose}>
            <Cross2Icon />
          </IconButton>
        </>
      }
    >
      {!collapsed && (
        <Terminal
          className="h-[420px] rounded-none"
          lines={shown}
          markdownKinds={['message', 'thinking']}
          live={streaming && !frozen}
          label={`Log of ${card.id}`}
          emptyText={loading ? 'Loading the log…' : card.status === 'pending' ? 'Not run yet.' : 'No output for this step.'}
          renderLine={(line) => {
            const entry = activities.get(String(line.id))
            return entry ? (
              <div className="grid grid-cols-[1rem_1fr_auto] gap-x-2">
                <span aria-hidden className="select-none text-term-tool">›</span>
                <ActivityItem entry={entry} surface="step-log" />
                <span className="text-term-system/70 tabular-nums">{line.time ?? ''}</span>
              </div>
            ) : undefined
          }}
          header={
            <div className="flex min-w-0 items-center gap-3 font-semibold">
              <span className="truncate text-term-text">{title}</span>
              {card.command && <span className="truncate text-term-system">{card.id}</span>}
              <span className="truncate text-term-system">
                Model: {model ?? (card.execs.length ? 'Unavailable' : 'default')}
              </span>
              <span className="truncate text-term-system">Agent: {engine ?? '—'}</span>
            </div>
          }
        />
      )}
    </Panel>
  )
}
