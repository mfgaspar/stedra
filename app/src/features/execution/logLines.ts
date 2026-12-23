import type { AuditEntry, EngineEventBody, RunEvent } from '@/api/types'
import { normalizeRunActivities } from '@/features/activity/activityModel'
import type { TerminalLine } from '@/ui'

/*
 * Run events → terminal lines for the step log, and audit entries → activity text. Pure,
 * unit-tested in __tests__/logLines.test.ts.
 */

const RESULT_MAX = 400
const SUMMARY_MAX = 120
const IMPORT_SOURCE_LABELS: Record<string, string> = {
  jira: 'Jira',
  azure_devops: 'Azure DevOps',
  github: 'GitHub',
}

export function truncate(text: string, max: number): string {
  const t = text.replace(/\s+$/, '')
  return t.length > max ? `${t.slice(0, max - 1)}…` : t
}

/** `12:04:31` in local time. */
export function clock(ts: string): string {
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
}

const SUMMARY_KEYS = ['file_path', 'path', 'command', 'pattern', 'url', 'query', 'description']

/** A tool input in a few words: its path or command when it has one, compact JSON otherwise. */
export function summarizeInput(input: unknown): string {
  if (input === null || input === undefined) return ''
  if (typeof input === 'string') return truncate(input.replace(/\s+/g, ' '), SUMMARY_MAX)
  if (typeof input === 'object' && !Array.isArray(input)) {
    const obj = input as Record<string, unknown>
    const key = SUMMARY_KEYS.find((k) => typeof obj[k] === 'string' && obj[k])
    if (key) {
      const rest = Object.keys(obj).filter((k) => k !== key && k !== 'content' && k !== 'old_string' && k !== 'new_string')
      const extra = rest.length ? ` ${rest.map((k) => `${k}=${short(obj[k])}`).join(' ')}` : ''
      return truncate(`${String(obj[key])}${extra}`, SUMMARY_MAX)
    }
  }
  try {
    return truncate(JSON.stringify(input), SUMMARY_MAX)
  } catch {
    return ''
  }
}

function short(v: unknown): string {
  const s = typeof v === 'string' ? v : JSON.stringify(v)
  return truncate(s ?? '', 32)
}

function usd(n: number | undefined | null): string {
  return `$${(n ?? 0).toFixed(4).replace(/0{1,2}$/, '')}`
}

/** The input's main string (a path, command, pattern, …), or ''. */
function target(input: unknown): string {
  if (input && typeof input === 'object' && !Array.isArray(input)) {
    const obj = input as Record<string, unknown>
    const key = SUMMARY_KEYS.find((k) => typeof obj[k] === 'string' && obj[k])
    if (key) return truncate(String(obj[key]).replace(/\s+/g, ' '), SUMMARY_MAX)
  }
  const summary = summarizeInput(input)
  return summary === '{}' ? '' : summary
}

/** What a tool call does, in plain words ("Read src/app.ts", "Ran npm test"). */
export function describeTool(name: string, input: unknown): string {
  const what = target(input)
  const key = name.toLowerCase()
  const verbs: Record<string, string> = {
    read: 'Read',
    write: 'Wrote',
    edit: 'Edited',
    multiedit: 'Edited',
    notebookedit: 'Edited',
    bash: 'Ran',
    grep: 'Searched for',
    glob: 'Looked for files matching',
    websearch: 'Searched the web for',
    webfetch: 'Opened',
    task: 'Asked a helper:',
    agent: 'Asked a helper:',
  }
  if (key === 'todowrite') return 'Updated the task list'
  const verb = verbs[key]
  if (verb) return what ? `${verb} ${what}` : verb
  return what ? `Used ${name}: ${what}` : `Used ${name}`
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

const TAIL_LINES = 4
const TAIL_CHARS = 300
const NO_HITS = /^\s*(no (files|matches|results)|0 (files|matches|results))/i

type CallBody = Extract<EngineEventBody, { kind: 'tool_call' }>
type ResultBody = Extract<EngineEventBody, { kind: 'tool_result' }>

/** What the lines of one step need to know across events: a call's result, a task already shown. */
export interface LogContext {
  calls: Map<string, CallBody>
  results: Map<string, ResultBody>
  tasks: Set<string>
}

function category(name: string): 'command' | 'search' | 'change' | 'other' {
  const key = name.toLowerCase().replace(/^.*__/, '')
  if (key === 'bash' || key === 'shell' || key === 'powershell') return 'command'
  if (key === 'grep' || key === 'glob') return 'search'
  if (['write', 'edit', 'multiedit', 'create', 'apply_patch', 'notebookedit'].includes(key)) return 'change'
  return 'other'
}

function seconds(ms: number | null | undefined): string {
  if (typeof ms !== 'number' || ms < 0) return ''
  return ms < 1000 ? `${Math.round(ms)}ms` : `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)}s`
}

function textLines(value: unknown): string[] {
  return typeof value === 'string' ? value.split('\n') : []
}

/** Lines added and removed by an edit or write call, from its own input. */
function changeCounts(input: unknown): { added: number; removed: number } | null {
  if (!input || typeof input !== 'object') return null
  const o = input as Record<string, unknown>
  const edits = [o, ...(Array.isArray(o.edits) ? (o.edits as Record<string, unknown>[]) : [])]
  let added = 0
  let removed = 0
  let found = false
  for (const e of edits) {
    if (!e || typeof e !== 'object') continue
    for (const [oldKey, newKey] of [['old_string', 'new_string'], ['old_str', 'new_str']] as const) {
      if (typeof e[oldKey] === 'string' || typeof e[newKey] === 'string') {
        removed += textLines(e[oldKey]).filter(Boolean).length
        added += textLines(e[newKey]).filter(Boolean).length
        found = true
      }
    }
  }
  if (!found) {
    const body = typeof o.content === 'string' ? o.content : typeof o.file_text === 'string' ? o.file_text : null
    if (body === null) return null
    added = textLines(body).length
  }
  return { added, removed }
}

/** The quiet follow-up under a finished tool call: what a command printed, how many hits a search
 *  had, how much a write changed. Null when there is nothing worth a line. */
function resultText(call: CallBody | undefined, result: ResultBody): string | null {
  if (!call) return null
  const kind = category(call.name)
  const output = String(result.output ?? '')
  if (kind === 'command') {
    const code = /exit code:?\s*(-?\d+)/i.exec(output)?.[1]
    const tail = output
      .split('\n')
      .map((l) => l.trim())
      .filter((l) => l && !/^<shellId: .*>$/.test(l))
      .slice(-TAIL_LINES)
      .join('\n')
    const head = `exit ${code ?? 0}`
    return tail ? `${head}\n${truncate(tail, TAIL_CHARS)}` : head
  }
  if (kind === 'search') {
    const lines = output.split('\n').filter((l) => l.trim())
    const hits = plural(!lines.length || NO_HITS.test(lines[0] ?? '') ? 0 : lines.length, 'hit')
    const what = target(call.input)
    return what ? `${truncate(what, SUMMARY_MAX)} → ${hits}` : hits
  }
  if (kind === 'change') {
    const counts = changeCounts(call.input)
    return counts ? `+${counts.added} −${counts.removed}` : null
  }
  return null
}

function planText(items: Extract<EngineEventBody, { kind: 'plan' }>['items']): string {
  const done = items.filter((i) => i.status === 'completed').length
  const mark = { completed: '✓', in_progress: '›', pending: '○' } as const
  return [`Plan · ${done}/${items.length} done`, ...items.slice(0, 20).map((i) => `${mark[i.status] ?? '○'} ${i.text}`)].join('\n')
}

/**
 * One event as a line in a run or execution feed, or null for events not shown: what the agent
 * says and does in plain words; raw tool output, token counts and timings stay out (a failed
 * tool call still shows what went wrong).
 */
export function eventToLine(e: RunEvent, ctx?: LogContext): TerminalLine | null {
  const base = { id: e.seq, time: clock(e.ts) }
  switch (e.type) {
    case 'engine_event': {
      const ev = e.event
      switch (ev.kind) {
        case 'message':
          return { ...base, kind: 'message', text: ev.text }
        case 'tool_call': {
          const result = ctx?.results.get(ev.call_id)
          const state = result ? [result.is_error ? 'failed' : null, seconds(result.duration_ms) || null] : []
          const suffix = state.filter(Boolean).join(' · ')
          return { ...base, kind: 'tool', text: describeTool(ev.name, ev.input) + (suffix ? ` · ${suffix}` : '') }
        }
        case 'tool_result': {
          if (ev.is_error) {
            return { ...base, kind: 'error', text: `That did not work: ${truncate(String(ev.output ?? ''), RESULT_MAX)}` }
          }
          const text = resultText(ctx?.calls.get(ev.call_id), ev)
          return text ? { ...base, kind: 'result', text } : null
        }
        case 'progress': {
          const text = truncate((ev.detail ?? '').replace(/\s+/g, ' '), 600)
          if (ev.stage === 'skill') return ev.label ? { ...base, kind: 'system', text: `Using skill: ${ev.label}` } : null
          if (ev.stage === 'intent') return ev.label ? { ...base, kind: 'thinking', text: ev.label } : null
          return text ? { ...base, kind: 'thinking', text } : null
        }
        case 'plan':
          return ev.items.length ? { ...base, kind: 'plan', text: planText(ev.items) } : null
        case 'notice': {
          const text = ev.detail ? `${ev.label} · ${ev.detail}` : ev.label
          return { ...base, kind: ev.severity === 'info' ? 'system' : 'notice', text }
        }
        case 'task': {
          const seen = ctx?.tasks
          if (ev.state === 'running') {
            if (seen?.has(ev.task_id)) return null // progress ticks are not new lines
            seen?.add(ev.task_id)
          }
          const word = { running: 'started', completed: 'finished', failed: 'failed', stopped: 'stopped' }[ev.state]
          const facts = [
            ev.tool_uses ? plural(ev.tool_uses, 'tool call') : null,
            seconds(ev.duration_ms) || null,
            ev.summary,
          ].filter(Boolean)
          return { ...base, kind: ev.state === 'failed' ? 'error' : 'task', text: `${truncate(ev.description, SUMMARY_MAX)} ${word}${facts.length ? ` · ${facts.join(' · ')}` : ''}` }
        }
        default:
          return null
      }
    }
    case 'step_started':
      return { ...base, kind: 'system', text: `Started ${e.step_id}` }
    case 'step_finished': {
      const cost = e.cost_usd ? ` · ${usd(e.cost_usd)}` : ''
      if (e.status === 'failed') return { ...base, kind: 'error', text: `${e.step_id} failed${e.error ? `: ${e.error}` : ''}` }
      return { ...base, kind: 'system', text: `Finished ${e.step_id}${e.status === 'completed' ? '' : ` (${e.status})`}${cost}` }
    }
    case 'engine_started':
      return { ...base, kind: 'system', text: `${e.engine}${e.model ? ` (${e.model})` : ''} started working` }
    case 'hook_started':
      return null
    case 'hook_finished':
      return e.status === 'failed' && !e.optional
        ? { ...base, kind: 'error', text: `The ${e.name} check failed${e.error ? `: ${e.error}` : ''}` }
        : null
    case 'changes_recorded':
      return { ...base, kind: 'system', text: `Changed ${plural(e.files, 'file')} (+${e.added} −${e.removed})` }
    case 'gate_waiting':
      return { ...base, kind: 'system', text: `Waiting for you: ${e.message} (${e.options.join(' or ')})` }
    case 'gate_decided':
      return { ...base, kind: 'system', text: `Decision: ${e.choice}` }
    case 'notice':
      return { ...base, kind: 'system', text: `Run notice: ${e.message}` }
    default:
      return null
  }
}

/** Run-scoped notices shown outside step logs. */
export function runNoticesFor(events: RunEvent[]): TerminalLine[] {
  return events.flatMap((event) => {
    if (event.type !== 'notice') return []
    const line = eventToLine(event)
    return line ? [line] : []
  })
}

/** The log lines of the executions `execIds` (a step's iterations and attempts). */
export function linesFor(events: RunEvent[], execIds: string[]): TerminalLine[] {
  const ids = new Set(execIds)
  const out: TerminalLine[] = []
  const ctx: LogContext = { calls: new Map(), results: new Map(), tasks: new Set() }
  const activities = new Map(
    normalizeRunActivities(events, execIds).map((entry) => [entry.id, entry]),
  )
  const toolCallKeys = new Set<string>()
  for (const e of events) {
    if (e.type !== 'engine_event' || typeof e.exec_id !== 'string' || !ids.has(e.exec_id)) continue
    if (e.event.kind === 'tool_call') {
      ctx.calls.set(e.event.call_id, e.event)
      toolCallKeys.add(`${e.exec_id}\u0000${e.event.call_id}`)
    }
    if (e.event.kind === 'tool_result') ctx.results.set(e.event.call_id, e.event)
  }
  for (const e of events) {
    const exec = (e as { exec_id?: unknown }).exec_id
    if (typeof exec !== 'string' || !ids.has(exec)) continue
    if (e.type === 'engine_event' && e.event.kind === 'tool_call') {
      const entry = activities.get(`run-${e.seq}`)
      if (entry) {
        const status = {
          running: 'Working',
          done: 'Completed',
          failed: 'Failed',
          stopped: 'Stopped',
        }[entry.state]
        const duration = entry.durationMs === undefined ? '' : ` · ${seconds(entry.durationMs)}`
        const details = [
          entry.path,
          entry.description,
          entry.result?.summary,
          entry.change ? `+${entry.change.added} −${entry.change.removed}` : null,
        ].filter(Boolean).map((part) => ` · ${part}`).join('')
        out.push({
          id: entry.id,
          time: clock(e.ts),
          kind: 'tool',
          text: `${status}: ${entry.label}${details}${duration}`,
        })
      }
      continue
    }
    if (e.type === 'engine_event' && e.event.kind === 'tool_result') {
      const paired = typeof e.exec_id === 'string' && toolCallKeys.has(`${e.exec_id}\u0000${e.event.call_id}`)
      if (paired) continue
    }
    const line = eventToLine(e, ctx)
    if (!line) continue
    // Copilot reports the same reasoning twice in a row: show it once.
    const prev = out[out.length - 1]
    if (line.kind === 'thinking' && prev?.kind === 'thinking' && prev.text === line.text) continue
    out.push(line)
  }
  return out
}

/** The agent's messages for these executions (the gate's Q&A summary). */
export function messagesFor(events: RunEvent[], execIds: string[]): string[] {
  const ids = new Set(execIds)
  return events.flatMap((e) =>
    e.type === 'engine_event' && ids.has(e.exec_id) && e.event.kind === 'message' ? [e.event.text] : [],
  )
}

/** A gate was approved in this run's events. */
export function gatePassed(events: RunEvent[], audit: AuditEntry[] = []): boolean {
  if (events.some((e) => e.type === 'gate_decided' && e.choice === 'approve')) return true
  return audit.some((a) => a.action === 'work_item_gate' && a.result === 'ok' && a.detail?.choice === 'approve')
}

// ------------------------------------------------------------------ audit

const ACTIONS: Record<string, string> = {
  work_item_create: 'Created the work item',
  work_item_edit: 'Edited the work item',
  work_item_delete: 'Deleted the work item',
  work_item_start: 'Started it',
  work_item_pause: 'Paused it',
  work_item_resume: 'Resumed it',
  work_item_retry: 'Retried it',
  work_item_abort: 'Aborted it',
  work_item_gate: 'Answered the gate',
  work_item_import: 'Imported it',
}

function sentence(action: string): string {
  const s = action.replace(/^work_item_/, '').replace(/_/g, ' ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** `Answered the gate: approve`, `Aborted it: wrong spec`, `Imported from Jira ENG-102`, `Denied: approve`. */
export function describeAudit(entry: AuditEntry): string {
  const d = entry.detail ?? {}
  if (entry.action.startsWith('denied:')) return `Was refused: ${entry.action.slice('denied:'.length)}`
  const base = ACTIONS[entry.action] ?? sentence(entry.action)
  if (entry.action === 'work_item_gate' && typeof d.choice === 'string') return `${base}: ${d.choice}`
  if (entry.action === 'work_item_abort' && typeof d.reason === 'string') return `${base}: ${d.reason}`
  if (entry.action === 'work_item_start' && d.auto) return `${base} (auto start)`
  // An import writes one work_item_create per item: {source, source_key, import: true}.
  if (entry.action === 'work_item_create' && d.import) {
    const provider =
      d.source === 'rest'
        ? 'Web hook'
        : typeof d.source === 'string'
          ? IMPORT_SOURCE_LABELS[d.source] ?? d.source
          : null
    const from = [provider, typeof d.source_key === 'string' ? d.source_key : null].filter(Boolean).join(' ')
    return from ? `Imported from ${from}` : 'Imported it'
  }
  return base
}

/** The note a person left (gate note, abort reason), if any. */
export function auditNote(entry: AuditEntry): string | null {
  const note = entry.detail?.note
  return typeof note === 'string' && note ? note : null
}

/** `just now`, `5 min ago`, `3 h ago`, `2 d ago`. */
export function relativeTime(ts: string, now = Date.now()): string {
  const t = new Date(ts).getTime()
  if (Number.isNaN(t)) return ts
  const s = Math.round((now - t) / 1000)
  if (s < 45) return 'just now'
  const m = Math.round(s / 60)
  if (m < 60) return `${m} min ago`
  const h = Math.round(m / 60)
  if (h < 24) return `${h} h ago`
  return `${Math.round(h / 24)} d ago`
}

export function absoluteTime(ts: string): string {
  const d = new Date(ts)
  return Number.isNaN(d.getTime())
    ? ts
    : d.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'medium' })
}
