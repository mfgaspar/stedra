import { describe, expect, it } from 'vitest'
import type { WorkflowDefinition } from '../types'
import {
  type ActionItem,
  type ActionRun,
  gateChoiceLabel,
  gateChoices,
  gateOnReject,
  itemActions,
  isPausedByPerson,
  primaryAction,
} from '../workItemActions'

const RUN = 'run_1'
const item = (over: Partial<ActionItem>): ActionItem => ({
  status: 'pending',
  reason: null,
  waiting_for: null,
  abort_reason: null,
  run_id: null,
  ...over,
})
const run = (status: ActionRun['status'], paused_by: string | null = null): ActionRun => ({ id: RUN, status, paused_by })
const gate = { kind: 'gate', step_id: 'clarify-gate', role: 'tech_lead' as const }
const question = { kind: 'question', step_id: 'clarify', role: 'member' as const }

type Verbs = 'start' | 'pause' | 'resume' | 'retry' | 'abort' | 'edit' | 'delete'
type Row = [name: string, item: Partial<ActionItem>, run: ActionRun | null, primary: [string, string], verbs: Verbs[]]

// Each row mirrors a precondition of src/stedra/workitems/service.py.
const TABLE: Row[] = [
  ['pending', { status: 'pending' }, null, ['start', 'Start'], ['start', 'edit', 'delete']],
  ['queued', { status: 'queued' }, null, ['start', 'Start'], ['start', 'edit', 'delete']],
  ['started', { status: 'started', run_id: RUN }, run('running'), ['pause', 'Pause'], ['pause', 'abort']],
  ['started, run not loaded', { status: 'started', run_id: RUN }, null, ['pause', 'Pause'], ['pause', 'abort']],
  ['gate', { status: 'needs_attention', run_id: RUN, waiting_for: gate }, run('paused'), ['review', 'Review Plan'], ['abort']],
  ['question', { status: 'needs_attention', run_id: RUN, waiting_for: question }, run('paused'), ['view', 'View'], ['abort']],
  [
    'refused start (no run): start again, never retry',
    { status: 'needs_attention', reason: 'No test command', run_id: null },
    null,
    ['start', 'Start'],
    ['start', 'edit', 'delete'],
  ],
  [
    'failed run',
    { status: 'needs_attention', reason: "step 'implement' failed", run_id: RUN },
    run('failed'),
    ['retry', 'Retry'],
    ['retry', 'abort'],
  ],
  [
    'failed run, run not loaded (the item carries run_status)',
    { status: 'needs_attention', reason: "step 'implement' failed", run_id: RUN, run_status: 'failed' },
    null,
    ['retry', 'Retry'],
    ['retry', 'abort'],
  ],
  [
    'paused waiting for nothing, run not loaded: no retry (the server would 409)',
    { status: 'needs_attention', run_id: RUN, run_status: 'paused' },
    null,
    ['view', 'View'],
    ['abort'],
  ],
  [
    'restart',
    { status: 'needs_attention', reason: 'interrupted by a server restart', run_id: RUN },
    run('failed'),
    ['retry', 'Retry'],
    ['retry', 'abort'],
  ],
  [
    'paused waiting for nothing, not by a person: no retry, no resume',
    { status: 'needs_attention', run_id: RUN },
    run('paused'),
    ['view', 'View'],
    ['abort'],
  ],
  [
    'paused by a person',
    { status: 'stopped', reason: 'paused by local', run_id: RUN },
    run('paused', 'local'),
    ['resume', 'Resume'],
    ['resume', 'abort'],
  ],
  [
    'paused by a person, run not loaded (case-insensitive)',
    { status: 'stopped', reason: 'Paused by Ana', run_id: RUN },
    null,
    ['resume', 'Resume'],
    ['resume', 'abort'],
  ],
  [
    'aborted',
    { status: 'stopped', reason: 'Superseded', abort_reason: 'Superseded', run_id: RUN },
    run('aborted'),
    ['retry', 'Restart'],
    ['retry'],
  ],
  [
    'aborted, reason reads "paused by …"',
    { status: 'stopped', reason: 'paused by mistake', abort_reason: 'paused by mistake', run_id: RUN },
    null,
    ['view', 'View'],
    [],
  ],
  [
    'aborted run, item says nothing',
    { status: 'stopped', reason: 'paused by local', run_id: RUN },
    run('aborted'),
    ['retry', 'Restart'],
    ['retry'],
  ],
  ['buggy', { status: 'buggy', run_id: RUN }, run('failed'), ['retry', 'Relaunch'], ['retry', 'abort']],
  ['blocked', { status: 'blocked', run_id: RUN }, run('completed'), ['retry', 'Retry verification'], ['retry']],
  ['completed', { status: 'completed', run_id: RUN }, run('completed'), ['view', 'View'], []],
  ['completed, run not loaded', { status: 'completed', run_id: RUN, run_status: 'completed' }, null, ['view', 'View'], []],
]

const VERBS: Verbs[] = ['start', 'pause', 'resume', 'retry', 'abort', 'edit', 'delete']

describe('itemActions', () => {
  it.each(TABLE)('%s', (_, over, r, [kind, label], verbs) => {
    const a = itemActions(item(over), { run: r })
    expect(a.primary).toMatchObject({ kind, label })
    expect(VERBS.filter((v) => a[v])).toEqual(verbs)
  })

  it('distinguishes verification retry from a relaunch or failed run', () => {
    expect(itemActions(item({ status: 'buggy', run_id: RUN })).retryLabel).toBe('Relaunch')
    expect(itemActions(item({ status: 'blocked', run_id: RUN })).retryLabel).toBe('Retry verification')
    expect(itemActions(item({ status: 'needs_attention', run_id: RUN })).retryLabel).toBe('Retry')
  })

  it('ignores a run that is not the latest one', () => {
    const other = { ...run('aborted'), id: 'run_old' }
    expect(isPausedByPerson(item({ status: 'stopped', reason: 'paused by local', run_id: RUN }), other)).toBe(true)
  })

  it('uses the mobile labels', () => {
    expect(primaryAction(item({ status: 'started', run_id: RUN }), { mobile: true }).label).toBe('Pause Run')
    expect(primaryAction(item({ status: 'needs_attention', run_id: RUN, waiting_for: gate }), { mobile: true })).toMatchObject({
      kind: 'answer',
      label: 'Review Clarifications',
    })
    // Questions and messages can't be answered in the app: it only offers View.
    expect(primaryAction(item({ status: 'needs_attention', run_id: RUN, waiting_for: question }), { mobile: true })).toEqual({
      kind: 'view',
      label: 'View',
      needs: null,
    })
  })

  it('needs the work role for verbs only', () => {
    expect(primaryAction(item({ status: 'pending' })).needs).toBe('work')
    expect(primaryAction(item({ status: 'completed', run_id: RUN })).needs).toBeNull()
    expect(primaryAction(item({ status: 'needs_attention', run_id: RUN, waiting_for: gate })).needs).toBeNull()
  })
})

describe('gateChoices', () => {
  it.each<[string[] | null, string, string | null]>([
    [['approve', 'reject'], 'approve', 'reject'],
    [['reject', 'accept'], 'accept', 'reject'],
    [['install', 'reject'], 'install', 'reject'],
    [['Approve & plan', 'Abort'], 'Approve & plan', 'Abort'],
    [['yes', 'no'], 'yes', 'no'],
    [['a', 'b', 'c'], 'a', 'c'],
    [['only'], 'only', null],
    [null, 'approve', 'reject'],
  ])('%j', (options, approve, reject) => {
    expect(gateChoices(options)).toEqual({ approve, reject })
  })

  it('labels the usual choices', () => {
    expect(gateChoiceLabel('approve')).toBe('Approve & Plan')
    expect(gateChoiceLabel('reject')).toBe('Reject (Abort)')
    expect(gateChoiceLabel('install')).toBe('install')
  })
})

describe('gateOnReject', () => {
  const def = {
    steps: [
      { id: 'plan', type: 'command' },
      {
        id: 'loop',
        type: 'do-while',
        steps: [{ id: 'inner-gate', type: 'gate', options: ['approve', 'reject'], message: '', on_reject: 'skip' }],
      },
      { id: 'clarify-gate', type: 'gate', options: ['approve', 'reject'], message: '', on_reject: 'abort' },
    ],
  } as unknown as WorkflowDefinition
  it('finds the gate step, nested too', () => {
    expect(gateOnReject(def, 'clarify-gate')).toBe('abort')
    expect(gateOnReject(def, 'inner-gate')).toBe('skip')
    expect(gateOnReject(def, 'plan')).toBeNull()
    expect(gateOnReject(undefined, 'clarify-gate')).toBeNull()
  })
})
