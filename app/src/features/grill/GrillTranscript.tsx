/*
 * The Intention Foundation transcript: messages, optimistic echoes and the per-turn activity
 * groups. The rules it implements are in design/patterns/grill.md.
 */
import { useEffect, useState } from 'react'
import type { GrillEvent, GrillSendBody } from '@/api/types'
import { ActivityItem as SharedActivityItem } from '@/features/activity/ActivityItem'
import { normalizeGrillActivity, summarizeActivityEntries } from '@/features/activity/activityModel'
import { GrillQuestionCard, parseGrillMessage } from './GrillQuestions'
import { Button, ErrorNote } from '@/ui'
import { MarkdownContent } from '@/ui/MarkdownContent'

export interface OptimisticMessage {
  id: string
  payload: { sessionId: string } & GrillSendBody
  afterSeq: number
  scope: string
  turnId?: string
  status: 'sending' | 'failed'
  error?: string
}

type ConversationItem =
  | ConversationEntry
  | { kind: 'optimistic-message'; message: OptimisticMessage }

export function insertOptimisticMessages(
  entries: ConversationEntry[],
  messages: OptimisticMessage[],
): ConversationItem[] {
  const result: ConversationItem[] = [...entries]
  for (const message of messages) {
    const index = result.findIndex((entry) => {
      const latestSeq =
        entry.kind === 'activity-group'
          ? entry.group.firstSeq
          : entry.kind === 'optimistic-message'
            ? entry.message.afterSeq
            : entry.event.seq
      return latestSeq > message.afterSeq
    })
    result.splice(
      index < 0 ? result.length : index,
      0,
      { kind: 'optimistic-message', message },
    )
  }
  return result
}

export function matchesOptimisticMessage(message: OptimisticMessage, event: GrillEvent): boolean {
  if (!isUserMessageEvent(event) || event.seq <= message.afterSeq) {
    return false
  }
  if (message.turnId && event.payload.turn_id !== message.turnId) return false
  if (event.payload.text !== message.payload.text) return false
  const eventAttachments = event.payload.attachments ?? []
  return Array.isArray(eventAttachments) &&
    eventAttachments.length === message.payload.attachments.length &&
    eventAttachments.every((attachment, index) => attachment === message.payload.attachments[index])
}

function isUserMessageEvent(event: GrillEvent): boolean {
  return event.kind === 'message' &&
    (event.payload.role === 'user' || (event.payload.role === undefined && event.by !== null))
}

export function EventItem({
  event,
  questionAnswerDisabled,
  submittedAnswerEvents,
  locallySubmittedQuestions,
  onQuestionAnswer,
}: {
  event: GrillEvent
  questionAnswerDisabled: boolean
  submittedAnswerEvents: { question: string; seq: number }[]
  locallySubmittedQuestions: ReadonlySet<string>
  onQuestionAnswer: (question: string, answer: string) => Promise<boolean>
}) {
  const payload = event.payload
  if (event.kind === 'message') {
    const assistant = payload.role === 'assistant'
    const text = typeof payload.text === 'string' ? payload.text : ''
    if (!text) return null
    const parsed = assistant
      ? parseGrillMessage(text)
      : { parts: [{ kind: 'text' as const, text }], invalidQuestionCount: 0 }
    if (parsed.parts.length === 0 && parsed.invalidQuestionCount === 0) return null
    return (
      <div className={`flex w-full ${assistant ? 'justify-start' : 'justify-end'}`}>
        <article
          aria-label={assistant ? 'Agent message' : 'Your message'}
          className={`w-fit min-w-0 max-w-[80%] rounded-sm border border-line p-3 ${
            assistant ? 'bg-card' : 'bg-paper-2'
          }`}
        >
          <h2 className="mb-2 font-mono text-caption font-semibold tracking-wider text-muted uppercase">
            {assistant ? 'Agent' : 'You'}
          </h2>
          {parsed.parts.map((part, index) => (
            part.kind === 'text'
              ? <MarkdownContent key={`text-${index}`} text={part.text} />
              : (
                <GrillQuestionCard
                  key={`question-${index}`}
                  question={part.question}
                  disabled={
                    questionAnswerDisabled ||
                    locallySubmittedQuestions.has(part.question.question) ||
                    submittedAnswerEvents.some(
                      (answer) =>
                        answer.question === part.question.question && answer.seq > event.seq,
                    )
                  }
                  onAnswer={onQuestionAnswer}
                />
              )
          ))}
          {parsed.invalidQuestionCount > 0 && (
            <p role="status" className="text-xs text-muted">
              A question card could not be displayed. You can still answer in Message the Grill.
            </p>
          )}
        </article>
      </div>
    )
  }
  if (event.kind === 'activity') {
    return <GrillActivityItem event={event} />
  }
  if (event.kind === 'error') {
    return (
      <ErrorNote>
        {typeof payload.error === 'string' ? payload.error : 'The Grill turn failed.'}
      </ErrorNote>
    )
  }
  if (event.kind === 'status' && payload.state === 'failed') {
    return <p role="alert" className="text-sm text-critical-ink">The coding agent turn failed. Review the error above before continuing.</p>
  }
  return null
}

export function OptimisticMessageItem({
  message,
  onRetry,
  sendPending,
}: {
  message: OptimisticMessage
  onRetry: (payload: OptimisticMessage['payload'], retryId?: string) => void
  sendPending: boolean
}) {
  return (
    <div className="flex w-full justify-end">
      <article
        aria-label="Your message"
        className="w-fit min-w-0 max-w-[80%] rounded-sm border border-line bg-paper-2 p-3"
      >
        <h2 className="mb-2 font-mono text-caption font-semibold tracking-wider text-muted uppercase">
          You
        </h2>
        <MarkdownContent text={message.payload.text} />
        {message.status === 'sending' ? (
          <p role="status" aria-label="Sending message" className="mt-2 text-xs text-muted">
            Sending…
          </p>
        ) : (
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <p role="alert" aria-label="Message failed to send" className="text-xs text-critical-ink">
              {message.error ? `Message failed to send: ${message.error}` : 'Message failed to send.'}
            </p>
            <Button
              size="sm"
              variant="secondary"
              disabled={sendPending}
              onClick={() => onRetry(message.payload, message.id)}
            >
              Retry
            </Button>
          </div>
        )}
      </article>
    </div>
  )
}

interface GrillActivityGroup {
  turnId: string
  key: string
  firstSeq: number
  latestSeq: number
  events: GrillEvent[]
  progress: GrillEvent | null
  plan: GrillEvent | null
  notices: GrillEvent[]
  tasks: GrillEvent[]
  thoughts: GrillEvent[]
}

export type ConversationEntry =
  | { kind: 'event'; event: GrillEvent }
  | { kind: 'notice'; event: GrillEvent }
  | { kind: 'files'; event: GrillEvent }
  | { kind: 'stream'; event: GrillEvent }
  | { kind: 'activity-group'; group: GrillActivityGroup }

export function groupActivityEvents(
  events: GrillEvent[],
  activeTurnId: string | null,
  finishedTurnIds: ReadonlySet<string> = new Set(),
): ConversationEntry[] {
  const entries: ConversationEntry[] = []
  const groups = new Map<string, GrillActivityGroup>()
  // A message splits a turn's activity so work done after it renders below it.
  let segment = 0
  const streams = new Map<string, { first: GrillEvent; text: string; last: GrillEvent }>()
  for (const event of events) {
    if (event.kind !== 'activity' && event.kind !== 'progress') {
      if (event.kind === 'message') segment += 1
      entries.push({ kind: 'event', event })
      continue
    }
    if (event.kind === 'progress' && event.payload.stage === 'stream') {
      const id = `${String(event.payload.turn_id)}:${String(event.payload.message_id)}`
      const piece = typeof event.payload.text === 'string' ? event.payload.text : ''
      const known = streams.get(id)
      streams.set(id, {
        first: known?.first ?? event,
        text: (known?.text ?? '') + piece,
        last: event,
      })
      continue
    }
    if (event.kind === 'progress' && !progressLabel(event)) continue
    if (event.kind === 'progress' && event.payload.stage === 'files') {
      entries.push({ kind: 'files', event })
      segment += 1
      continue
    }
    if (
      event.kind === 'progress' &&
      event.payload.stage === 'notice' &&
      event.payload.severity !== 'info'
    ) {
      entries.push({ kind: 'notice', event })
      segment += 1
      continue
    }
    const turnId =
      typeof event.payload.turn_id === 'string' && event.payload.turn_id
        ? event.payload.turn_id
        : `unassigned-${event.seq}`
    const groupKey = `${turnId}:${segment}`
    let group = groups.get(groupKey)
    if (!group) {
      group = { turnId, key: groupKey, firstSeq: event.seq, latestSeq: event.seq, events: [], progress: null, plan: null, notices: [], tasks: [], thoughts: [] }
      groups.set(groupKey, group)
      entries.push({ kind: 'activity-group', group })
    }
    group.firstSeq = Math.min(group.firstSeq, event.seq)
    group.latestSeq = Math.max(group.latestSeq, event.seq)
    if (event.kind === 'activity') group.events.push(event)
    else if (event.payload.stage === 'notice') group.notices.push(event)
    else if (event.payload.stage === 'task') {
      const at = group.tasks.findIndex((task) => task.payload.task_id === event.payload.task_id)
      if (at >= 0) group.tasks[at] = event
      else group.tasks.push(event)
    } else if (event.payload.stage === 'plan') {
      if (!group.plan || event.seq > group.plan.seq) group.plan = event
    } else if (event.payload.stage === 'thinking' && progressDetail(event)) {
      group.thoughts.push(event) // reasoning with text is kept; a bare status is not
    } else if (!group.progress || event.seq > group.progress.seq) group.progress = event
  }
  // Transient progress only belongs to a turn's newest segment; earlier ones are settled.
  const newestByTurn = new Map<string, GrillActivityGroup>()
  for (const group of groups.values()) newestByTurn.set(group.turnId, group)
  for (const group of groups.values()) {
    // Once its turn is over, a status like "Thinking" says nothing any more.
    if (newestByTurn.get(group.turnId) !== group || finishedTurnIds.has(group.turnId)) group.progress = null
  }
  // A reply still being written; once the finished message arrives it replaces this.
  for (const { first, text, last } of streams.values()) {
    const turnId = first.payload.turn_id
    const finished = events.some(
      (event) =>
        event.kind === 'message' &&
        event.payload.role === 'assistant' &&
        event.payload.turn_id === turnId &&
        event.seq > last.seq,
    )
    if (turnId === activeTurnId && !finished && text.trim()) {
      entries.push({ kind: 'stream', event: { ...first, payload: { ...first.payload, text } } })
    }
  }
  // A settled group left with nothing to show (only transient status) would render empty.
  const visible = entries.filter(
    (entry) =>
      entry.kind !== 'activity-group' ||
      entry.group.events.length ||
      entry.group.plan ||
      entry.group.tasks.length ||
      entry.group.notices.length ||
      entry.group.thoughts.length ||
      entry.group.progress,
  )
  return visible.sort((a, b) => {
    const aSeq = a.kind === 'activity-group' ? a.group.firstSeq : a.event.seq
    const bSeq = b.kind === 'activity-group' ? b.group.firstSeq : b.event.seq
    return aSeq - bSeq
  })
}

export function ActivityGroup({
  group,
  expanded,
}: {
  group: GrillActivityGroup
  expanded: boolean
}) {
  return (
    <details name="grill-activity" open={expanded} className="ml-1 border-l border-line pl-3">
      <summary className="cursor-pointer font-mono text-xs text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
        {summarizeGroup(group)}
      </summary>
      <div className="mt-2 flex flex-col gap-2">
        {group.plan && <PlanItem event={group.plan} />}
        {group.tasks.length > 0 && <TaskList tasks={group.tasks} />}
        {group.notices.map((notice) => <NoticeItem key={notice.id} event={notice} />)}
        {[...group.events, ...group.thoughts, ...(group.progress ? [group.progress] : [])]
          .sort((a, b) => a.seq - b.seq)
          .map((event) =>
            event.kind === 'progress'
              ? <ProgressItem key={event.id} event={event} />
              : <GrillActivityItem key={event.id} event={event} />,
          )}
      </div>
    </details>
  )
}

function summarizeGroup(group: GrillActivityGroup): string {
  if (group.events.length) {
    const base = summarizeActivity(group.events)
    return group.thoughts.length ? `${base} · Reasoned` : base
  }
  const parts: string[] = []
  if (group.thoughts.length) parts.push('Reasoning')
  if (group.plan) parts.push('Plan')
  if (group.tasks.length) parts.push(pluralize(group.tasks.length, 'background task'))
  if (group.notices.length) {
    parts.push(
      group.notices.length === 1
        ? noticeText(group.notices[0]?.payload.label, 80) || '1 notice'
        : pluralize(group.notices.length, 'notice'),
    )
  }
  return parts.join(' · ') || 'Agent activity'
}

function ProgressItem({ event }: { event: GrillEvent }) {
  const label = progressLabel(event)
  if (!label) return null
  const full = progressDetail(event)
  if (!full) return <p role="status" className="font-mono text-xs text-muted">{label}</p>
  // Reasoning often opens with a bold heading ("**Examining webhooks** …"): it titles the item.
  const heading = /^\*\*([^*]{3,100})\*\*\s*/.exec(full)
  const detail = heading ? full.slice(heading[0].length) || full : full
  const title = heading?.[1]?.trim() || label
  return (
    <details open className="font-mono text-xs text-muted">
      <summary role="status" className="cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
        {title}
      </summary>
      <p className="mt-1 whitespace-pre-wrap border-l border-line pl-3">{detail}</p>
    </details>
  )
}

function progressDetail(event: GrillEvent): string | null {
  if (event.payload.stage !== 'thinking') return null
  const detail = event.payload.detail
  if (typeof detail !== 'string') return null
  return detail.replace(/\p{Cc}/gu, ' ').trim().slice(0, 2000) || null
}

interface PlanEntry {
  text: string
  status: 'pending' | 'in_progress' | 'completed'
}

function planEntries(event: GrillEvent): PlanEntry[] {
  const items = event.payload.items
  if (!Array.isArray(items)) return []
  return items.flatMap((item): PlanEntry[] => {
    if (!item || typeof item !== 'object') return []
    const { text, status } = item as Record<string, unknown>
    if (typeof text !== 'string' || !text.trim()) return []
    return [{
      text: text.slice(0, 200),
      status: status === 'completed' || status === 'in_progress' ? status : 'pending',
    }]
  })
}

function PlanItem({ event }: { event: GrillEvent }) {
  const entries = planEntries(event)
  if (!entries.length) return null
  const done = entries.filter((entry) => entry.status === 'completed').length
  return (
    <div className="font-mono text-xs text-muted">
      <p>Plan · {done}/{entries.length} done</p>
      <ul className="mt-1 flex flex-col gap-0.5">
        {entries.map((entry, index) => (
          <li key={index} className={entry.status === 'in_progress' ? 'text-ink' : undefined}>
            <span aria-hidden>
              {entry.status === 'completed' ? '✓' : entry.status === 'in_progress' ? '›' : '○'}
            </span>{' '}
            <span className={entry.status === 'completed' ? 'line-through' : undefined}>{entry.text}</span>
            <span className="sr-only">
              {entry.status === 'completed' ? ' (done)' : entry.status === 'in_progress' ? ' (in progress)' : ' (pending)'}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function noticeText(value: unknown, limit = 240): string {
  return typeof value === 'string' ? value.replace(/\p{Cc}/gu, ' ').trim().slice(0, limit) : ''
}

export function StreamingReply({ event }: { event: GrillEvent }) {
  const raw = typeof event.payload.text === 'string' ? event.payload.text : ''
  // A question is sent as a fenced JSON block: show it as a question when it is whole, not as JSON.
  const fence = raw.indexOf('```grill-question')
  const text = fence >= 0 ? raw.slice(0, fence).trimEnd() : raw
  return (
    <div className="flex w-full justify-start">
      <article
        aria-label="Agent message (writing)"
        aria-busy="true"
        className="w-fit min-w-0 max-w-[80%] rounded-sm border border-line bg-card p-3"
      >
        <h2 className="mb-2 font-mono text-caption font-semibold tracking-wider text-muted uppercase">
          Agent
        </h2>
        {text && <p className="whitespace-pre-wrap text-sm">{text}</p>}
        {fence >= 0 && <p className="font-mono text-xs text-muted">Preparing a question…</p>}
      </article>
    </div>
  )
}

export function NoticeItem({ event }: { event: GrillEvent }) {
  const label = noticeText(event.payload.label)
  if (!label) return null
  const detail = noticeText(event.payload.detail)
  const severity = event.payload.severity
  const prefix = severity === 'error' ? 'Error' : severity === 'warning' ? 'Warning' : null
  return (
    <p
      className={`font-mono text-xs ${severity === 'error' ? 'text-critical-ink' : severity === 'warning' ? 'text-ink' : 'text-muted'}`}
    >
      {prefix && <span className="sr-only">{prefix}: </span>}
      <span aria-hidden>{severity === 'info' ? '·' : '!'}</span> {label}
      {detail && <span className="text-muted"> · {detail}</span>}
    </p>
  )
}

function TaskList({ tasks }: { tasks: GrillEvent[] }) {
  return (
    <ul className="flex flex-col gap-0.5 font-mono text-xs text-muted" aria-label="Background tasks">
      {tasks.map((task) => {
        const state = task.payload.state
        const detail = noticeText(task.payload.detail, 300)
        const uses = task.payload.tool_uses
        const duration = task.payload.duration_ms
        return (
          <li key={String(task.payload.task_id)} className={state === 'failed' ? 'text-critical-ink' : undefined}>
            <span aria-hidden>
              {state === 'completed' ? '✓' : state === 'failed' ? '✕' : state === 'stopped' ? '■' : '›'}
            </span>{' '}
            {noticeText(task.payload.label, 200)}
            <span className="sr-only">
              {` (${state === 'completed' ? 'done' : state === 'failed' ? 'failed' : state === 'stopped' ? 'stopped' : 'running'})`}
            </span>
            {typeof uses === 'number' && uses > 0 ? ` · ${pluralize(uses, 'tool call')}` : ''}
            {typeof duration === 'number' && duration >= 0 ? ` · ${formatActivityDuration(duration)}` : ''}
            {detail && <span> · {detail}</span>}
          </li>
        )
      })}
    </ul>
  )
}

interface ChangedFile {
  path: string
  action: 'created' | 'edited'
}

export function filesChanged(event: GrillEvent): ChangedFile[] {
  const items = event.payload.items
  if (!Array.isArray(items)) return []
  return items.flatMap((item): ChangedFile[] => {
    if (!item || typeof item !== 'object') return []
    const { path, action } = item as Record<string, unknown>
    if (typeof path !== 'string' || !path.trim()) return []
    return [{ path: path.slice(0, 300), action: action === 'created' ? 'created' : 'edited' }]
  })
}

const DOCUMENT_PATH = /^\.(intention|stedra\/memory)\//

/** The newest "files changed" event that touched Foundation documents, or null. */
export function latestDocumentChange(events: GrillEvent[]): GrillEvent | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const e = events[i]
    if (e.payload.stage === 'files' && filesChanged(e).some((f) => DOCUMENT_PATH.test(f.path))) return e
  }
  return null
}

export function FilesChanged({
  event,
  onOpen,
  publishHint = false,
}: {
  event: GrillEvent
  onOpen: (path: string) => void
  /** The documents are ready: point at the Publish to main button. */
  publishHint?: boolean
}) {
  const files = filesChanged(event)
  if (!files.length) return null
  return (
    <div className="ml-1 border-l border-line pl-3 font-mono text-xs text-muted">
      <p>Files changed · {files.length}</p>
      <ul className="mt-1 flex flex-col gap-0.5">
        {files.map((file) => (
          <li key={file.path}>
            <button
              type="button"
              className="text-left text-ink underline decoration-line underline-offset-2 hover:decoration-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink"
              onClick={() => onOpen(file.path)}
              aria-label={`Open ${file.path}`}
            >
              {file.path}
            </button>{' '}
            <span>({file.action})</span>
          </li>
        ))}
      </ul>
      {publishHint && (
        <p className="mt-2 text-ink">
          Documents are ready. Click <strong>Publish to main</strong> in the documents panel to merge
          them into main.
        </p>
      )}
    </div>
  )
}

function progressLabel(event: GrillEvent): string | null {
  const stage = event.payload.stage
  if (stage === 'plan') return planEntries(event).length ? 'Plan' : null
  if (stage === 'notice' || stage === 'task') return noticeText(event.payload.label) || null
  if (stage === 'files') return filesChanged(event).length ? 'Files changed' : null
  if (stage === 'thinking') return 'Thinking'
  if (stage === 'intent') {
    if (typeof event.payload.label !== 'string') return null
    const label = event.payload.label.replace(/\p{Cc}/gu, '').trim().slice(0, 120)
    return label || null
  }
  if (stage === 'skill') {
    const label = event.payload.label
    if (label === 'Using skill') return 'Using skill'
    if (typeof label !== 'string') return 'Using skill'
    const skillName = label.startsWith('Using skill: ')
      ? label.slice('Using skill: '.length)
      : label.startsWith('Using ')
        ? label.slice('Using '.length)
        : ''
    return /^[A-Za-z0-9._-]{1,64}$/.test(skillName)
      ? `Using skill: ${skillName}`
      : 'Using skill'
  }
  return null
}

function summarizeActivity(events: GrillEvent[]): string {
  return summarizeActivityEntries(events.flatMap((event) => {
    const entry = normalizeGrillActivity(event)
    return entry ? [entry] : []
  }))
}

function GrillActivityItem({ event }: { event: GrillEvent }) {
  const entry = normalizeGrillActivity(event)
  return entry ? <SharedActivityItem entry={entry} surface="conversation" /> : null
}

function pluralize(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`
}

export function mergeActivityEvents(events: GrillEvent[]): GrillEvent[] {
  const bySeq = new Map<number, GrillEvent>()
  for (const event of events) {
    const activitySeq = event.payload.activity_seq
    const state = event.payload.state
    if (
      event.kind === 'activity' &&
      typeof activitySeq === 'number' &&
      state !== 'running'
    ) {
      const started = bySeq.get(activitySeq)
      if (started?.kind === 'activity') {
        bySeq.set(activitySeq, {
          ...started,
          payload: {
            ...started.payload,
            state,
            ...(typeof event.payload.duration_ms === 'number'
              ? { duration_ms: event.payload.duration_ms }
              : {}),
            ...(event.payload.result ? { result: event.payload.result } : {}),
          },
        })
      } else {
        bySeq.set(event.seq, {
          ...event,
          payload: {
            turn_id: event.payload.turn_id,
            label: 'Agent activity',
            state,
            ...(typeof event.payload.duration_ms === 'number'
              ? { duration_ms: event.payload.duration_ms }
              : {}),
            ...(event.payload.result ? { result: event.payload.result } : {}),
          },
        })
      }
      continue
    }
    bySeq.set(event.seq, event)
  }

  const terminalStates = new Map<string, string>()
  for (const event of events) {
    if (event.kind !== 'status' || typeof event.payload.turn_id !== 'string') continue
    const state = event.payload.state
    if (state === 'completed') terminalStates.set(event.payload.turn_id, 'done')
    if (state === 'failed' || state === 'needs_reconciliation') {
      terminalStates.set(event.payload.turn_id, 'failed')
    }
    if (state === 'stopped') terminalStates.set(event.payload.turn_id, 'stopped')
  }
  for (const [seq, event] of bySeq) {
    if (
      event.kind !== 'activity' ||
      event.payload.state !== 'running' ||
      typeof event.payload.turn_id !== 'string'
    ) {
      continue
    }
    const terminalState = terminalStates.get(event.payload.turn_id)
    if (terminalState) {
      bySeq.set(seq, { ...event, payload: { ...event.payload, state: terminalState } })
    }
  }
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq)
}

export function WorkingTime({ startedAt }: { startedAt: string }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(interval)
  }, [])
  const started = Date.parse(startedAt)
  const elapsed = Number.isFinite(started) ? Math.max(0, now - started) : 0
  return (
    <p role="timer" aria-label="Agent working time" className="font-mono text-xs text-muted">
      Working · {formatElapsed(elapsed)}
    </p>
  )
}

function formatElapsed(milliseconds: number): string {
  const seconds = Math.floor(milliseconds / 1000)
  const minutes = Math.floor(seconds / 60)
  return minutes > 0 ? `${minutes}m ${seconds % 60}s` : `${seconds}s`
}

function formatActivityDuration(milliseconds: number): string {
  if (milliseconds < 1000) return `${Math.round(milliseconds)}ms`
  if (milliseconds < 10_000) return `${(milliseconds / 1000).toFixed(1)}s`
  return formatElapsed(milliseconds)
}
