import { describe, expect, it } from 'vitest'
import type { AuditEntry, RunEvent } from '@/api/types'
import { fixtures } from '@/test/msw/handlers'
import { describeAudit, describeTool, eventToLine, gatePassed, linesFor, messagesFor, relativeTime, runNoticesFor, summarizeInput } from '../logLines'

const events = fixtures.events.events
const base = { seq: 1, ts: '2026-11-27T23:01:43.261720+00:00', run_id: 'r', exec_id: 'e', hook_exec_id: null }

describe('eventToLine', () => {
  it('maps agent messages, tool calls and results', () => {
    expect(eventToLine({ ...base, type: 'engine_event', event: { kind: 'message', text: 'Hello' } })).toMatchObject({
      kind: 'message',
      text: 'Hello',
    })
    expect(
      eventToLine({ ...base, type: 'engine_event', event: { kind: 'tool_call', call_id: 'c', name: 'Read', input: { file_path: 'README.md' } } }),
    ).toMatchObject({ kind: 'tool', text: 'Read README.md' })
    // a good result is not shown; a failed one says so
    expect(
      eventToLine({ ...base, type: 'engine_event', event: { kind: 'tool_result', call_id: 'c', output: 'ok', is_error: false, duration_ms: 3 } }),
    ).toBeNull()
    expect(
      eventToLine({ ...base, type: 'engine_event', event: { kind: 'tool_result', call_id: 'c', output: 'boom', is_error: true, duration_ms: null } }),
    ).toMatchObject({ kind: 'error', text: 'That did not work: boom' })
  })

  it('says what a tool does in plain words', () => {
    expect(describeTool('Bash', { command: 'npm test' })).toBe('Ran npm test')
    expect(describeTool('Edit', { file_path: 'a.ts', old_string: 'x', new_string: 'y' })).toBe('Edited a.ts')
    expect(describeTool('Grep', { pattern: 'foo' })).toBe('Searched for foo')
    expect(describeTool('Frob', {})).toBe('Used Frob')
  })

  it('maps step and gate events to system lines, a failed step to an error', () => {
    expect(
      eventToLine({ ...base, type: 'step_finished', step_id: 'plan', status: 'failed', error: 'exit 1', cost_usd: 0 }),
    ).toMatchObject({ kind: 'error' })
    expect(
      eventToLine({ ...base, type: 'gate_waiting', step_id: 'clarify-gate', message: 'Review', options: ['approve', 'reject'] }),
    ).toMatchObject({ kind: 'system', text: 'Waiting for you: Review (approve or reject)' })
    expect(eventToLine({ ...base, type: 'run_finished', status: 'completed' } as RunEvent)).toBeNull()
  })

  it('keeps run-level notices out of execution-scoped lines', () => {
    const notice: RunEvent = {
      seq: 2,
      ts: base.ts,
      run_id: 'r',
      type: 'notice',
      message: "Configured engine 'claude' is unavailable; using 'copilot'.",
    }

    expect(linesFor([notice], ['e'])).toEqual([])
    expect(runNoticesFor([notice])).toEqual([
      {
        id: 2,
        time: '23:01:43',
        kind: 'system',
        text: "Run notice: Configured engine 'claude' is unavailable; using 'copilot'.",
      },
    ])
  })

  it('summarizes tool input', () => {
    expect(summarizeInput({ pattern: 'def ', path: 'billing' })).toBe('billing pattern=def')
    expect(summarizeInput({ a: 1 })).toBe('{"a":1}')
  })
})

describe('rich activity lines', () => {
  const ev = (seq: number, event: unknown): RunEvent =>
    ({ ...base, seq, type: 'engine_event', event }) as RunEvent
  const call = (seq: number, id: string, name: string, input: unknown) =>
    ev(seq, { kind: 'tool_call', call_id: id, name, input })
  const result = (seq: number, id: string, output: string, is_error = false, duration_ms: number | null = 1200) =>
    ev(seq, { kind: 'tool_result', call_id: id, output, is_error, duration_ms })

  it('shows repeated reasoning once', () => {
    const t = (seq: number) => ev(seq, { kind: 'progress', stage: 'thinking', label: null, detail: 'Same thought' })
    expect(linesFor([t(1), t(2)], ['e']).map((l) => l.text)).toEqual(['Same thought'])
  })

  it('pairs tool outcomes into concise shared activity rows without exposing raw inputs', () => {
    const lines = linesFor(
      [
        call(1, 'a', 'Bash', { command: 'ls' }),
        result(2, 'a', 'x\ny\nz'),
        call(3, 'b', 'Grep', { pattern: 'TODO' }),
        result(4, 'b', 'a.md\nb.md', false, 40),
        call(5, 'c', 'Edit', { file_path: 'a.md', old_string: 'a', new_string: 'b\nc' }),
        result(6, 'c', 'ok'),
        call(7, 'd', 'Bash', { command: 'false' }),
        result(8, 'd', 'Exit code 2\nboom', true),
      ],
      ['e'],
    )
    expect(lines.map((l) => [l.kind, l.text])).toEqual([
      ['tool', 'Completed: Run command · 1.2s'],
      ['tool', 'Completed: Search files · 2 hits · 40ms'],
      ['tool', 'Completed: Edit file · a.md · +2 −1 · 1.2s'],
      ['tool', 'Failed: Run command · Exit status: 2 · 1.2s'],
    ])
    expect(lines.map((line) => line.text).join(' ')).not.toContain('TODO')
    expect(lines.map((line) => line.text).join(' ')).not.toContain('false')
    expect(lines.map((line) => line.text).join(' ')).not.toMatch(/(?:^|\D)exit 2(?:\D|$)/)
  })

  it('shows reasoning, plans, notices and background tasks once', () => {
    const lines = linesFor(
      [
        ev(1, { kind: 'progress', stage: 'thinking', label: null, detail: 'Weighing  two\npresets' }),
        ev(2, { kind: 'progress', stage: 'thinking', label: null, detail: null }),
        ev(3, { kind: 'plan', items: [{ text: 'Read', status: 'completed' }, { text: 'Draft', status: 'in_progress' }] }),
        ev(4, { kind: 'notice', category: 'denied', label: 'Permission denied: Bash', detail: 'rm x', severity: 'warning' }),
        ev(5, { kind: 'notice', category: 'model', label: 'Model: m1', detail: null, severity: 'info' }),
        ev(6, { kind: 'task', task_id: 't', description: 'Survey', state: 'running', summary: null, tool_uses: null, duration_ms: null }),
        ev(7, { kind: 'task', task_id: 't', description: 'Survey', state: 'running', summary: 'Read', tool_uses: 2, duration_ms: 10 }),
        ev(8, { kind: 'task', task_id: 't', description: 'Survey', state: 'completed', summary: 'Found 3', tool_uses: 4, duration_ms: 2500 }),
        ev(9, { kind: 'text_delta', message_id: 'm', text: 'x' }),
      ],
      ['e'],
    )
    expect(lines.map((l) => [l.kind, l.text])).toEqual([
      ['thinking', 'Weighing two presets'],
      ['plan', 'Plan · 1/2 done\n✓ Read\n› Draft'],
      ['notice', 'Permission denied: Bash · rm x'],
      ['system', 'Model: m1'],
      ['task', 'Survey started'],
      ['task', 'Survey finished · 4 tool calls · 2.5s · Found 3'],
    ])
  })
})

describe('linesFor / messagesFor', () => {
  it("keeps only the step's executions", () => {
    const specify = fixtures.runCompleted.steps.find((s) => s.step_id === 'specify')!.exec_id
    const lines = linesFor(events, [specify])
    expect(lines[0].text).toContain('Started specify')
    expect(lines.some((l) => l.text === 'Reading the request and the codebase to scope the feature.')).toBe(true)
    expect(lines.some((l) => l.text.includes('clarify'))).toBe(false)
    const clarify = fixtures.runCompleted.steps.find((s) => s.step_id === 'clarify-run')!.exec_id
    expect(messagesFor(events, [clarify])).toEqual([
      'Found 3 ambiguities worth settling before planning.',
      'Recorded 3 clarifications in the spec. Please review them at the gate.',
    ])
  })
})

describe('audit', () => {
  const entry = (action: string, detail: Record<string, unknown> = {}, result = 'ok'): AuditEntry => ({
    id: 'a',
    ts: '2026-11-27T23:01:50Z',
    actor_id: 'u',
    actor_name: 'Alice',
    action,
    repo_id: null,
    work_item_id: 'CB-1',
    run_id: null,
    detail,
    result,
  })

  it('humanizes actions', () => {
    expect(describeAudit(entry('work_item_gate', { choice: 'approve' }))).toBe('Answered the gate: approve')
    expect(describeAudit(entry('work_item_abort', { reason: 'wrong spec' }))).toBe('Aborted it: wrong spec')
    expect(describeAudit(entry('denied:approve'))).toBe('Was refused: approve')
    expect(describeAudit(entry('work_item_frobnicate'))).toBe('Frobnicate')
    expect(describeAudit(entry('work_item_create', { source: 'jira', source_key: 'ENG-102', import: true }))).toBe(
      'Imported from Jira ENG-102',
    )
    expect(describeAudit(entry('work_item_create', { source: 'azure_devops', source_key: 'AB#7', import: true }))).toBe(
      'Imported from Azure DevOps AB#7',
    )
    expect(describeAudit(entry('work_item_create'))).toBe('Created the work item')
  })

  it('knows when the gate passed', () => {
    expect(gatePassed(events)).toBe(true)
    expect(gatePassed([], [entry('work_item_gate', { choice: 'approve' })])).toBe(true)
    expect(gatePassed([], [entry('work_item_gate', { choice: 'reject' })])).toBe(false)
  })

  it('says how long ago', () => {
    const now = Date.parse('2026-11-27T23:11:50Z')
    expect(relativeTime('2026-11-27T23:11:40Z', now)).toBe('just now')
    expect(relativeTime('2026-11-27T23:01:50Z', now)).toBe('10 min ago')
  })
})
