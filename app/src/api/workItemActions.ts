/*
 * What a person may do to a work item now, in ONE place: the dashboard rows and the execution
 * screen both read it. It mirrors the server's preconditions
 * (src/stedra/workitems/service.py, statuses from status.py), so the app only offers what
 * the server accepts:
 *
 *   start   no run yet (pending, or a refused auto start: needs_attention without a run)
 *   pause   the run is created or running (started)
 *   resume  the run is paused and a person paused it (stopped "paused by …", not aborted)
 *   retry   buggy or blocked (a new retry run), or needs_attention whose run failed (Retry)
 *   abort   a run exists and is neither completed nor aborted
 *   edit / delete  no run yet
 *
 * A paused run waiting for nothing and paused by nobody (needs_attention, no waiting_for)
 * can't be retried or resumed: only viewed (or aborted). The item's `run_status` tells the
 * two needs_attention cases apart when the run itself isn't loaded (the dashboard).
 */
import type { AccessAction } from './access'
import type { RunBrief, WorkItem, WorkflowDefinition, WorkflowStepDef } from './types'

export type ItemVerb = 'start' | 'pause' | 'resume' | 'retry'

/**
 * What the primary button does:
 * - `start` / `pause` / `resume` / `retry`: POST the verb;
 * - `review`: open the gate review (the dashboard's quick modal);
 * - `answer` / `view`: go to the item page (`answer`: the gate review there, on mobile).
 */
export type PrimaryKind = ItemVerb | 'review' | 'answer' | 'view'

export interface PrimaryAction {
  kind: PrimaryKind
  label: string
  /** The role check the button itself needs (null: anyone may click it). */
  needs: AccessAction | null
}

export type ActionItem = Pick<WorkItem, 'status' | 'reason' | 'waiting_for' | 'abort_reason' | 'run_id'> &
  Partial<Pick<WorkItem, 'run_status' | 'archived'>>
/** The item's latest run, when loaded (more exact than the item alone). */
export type ActionRun = Pick<RunBrief, 'id' | 'status' | 'paused_by'>

export interface ItemActionSet {
  primary: PrimaryAction
  start: boolean
  pause: boolean
  resume: boolean
  retry: boolean
  /** A blocked item reruns verification; buggy relaunches, failed resumes. */
  retryLabel: 'Retry' | 'Relaunch' | 'Retry verification' | 'Restart'
  abort: boolean
  edit: boolean
  delete: boolean
}

/** The run, when it is the item's latest one (a stale or other run says nothing). */
function latest(item: ActionItem, run: ActionRun | null | undefined): ActionRun | null {
  return run && item.run_id && run.id === item.run_id ? run : null
}

/** The latest run's status: from the loaded run, else the item's `run_status`. */
function latestStatus(item: ActionItem, run: ActionRun | null | undefined): RunBrief['status'] | null {
  return latest(item, run)?.status ?? item.run_status ?? null
}

/** No run yet: pending, or an auto start the server refused (`start_error`). */
export function notStarted(item: ActionItem): boolean {
  return !item.run_id && (item.status === 'pending' || item.status === 'queued' || item.status === 'needs_attention')
}

/**
 * Stopped because a person paused it ("paused by local"), not aborted. The run's status and
 * `paused_by` decide when the run is loaded; else the item: no `abort_reason` and a reason
 * starting "paused by".
 */
export function isPausedByPerson(item: ActionItem, run?: ActionRun | null): boolean {
  if (item.status !== 'stopped' || item.abort_reason) return false
  const r = latest(item, run)
  const s = latestStatus(item, run)
  if (s === 'aborted') return false
  if (r?.status === 'paused') return !!r.paused_by
  return /^paused by\b/i.test(item.reason ?? '')
}

/**
 * needs_attention with a run that failed (any reason but unconverged, a restart included):
 * retry resumes it. Not a paused run (a gate, a question, or one paused waiting for nothing):
 * the server refuses retry there.
 */
export function isFailedRun(item: ActionItem, run?: ActionRun | null): boolean {
  if (item.status !== 'needs_attention' || !item.run_id || item.waiting_for) return false
  return latestStatus(item, run) === 'failed'
}

/** A person aborted the item's latest run: it can only be started again as a new run. */
export function isAbortedRun(item: ActionItem, run?: ActionRun | null): boolean {
  return item.status === 'stopped' && !!item.run_id && latestStatus(item, run) === 'aborted'
}

/** service.abort accepts: a run exists and is neither completed nor aborted. */
export function canAbort(item: ActionItem, run?: ActionRun | null): boolean {
  if (!item.run_id) return false
  const s = latestStatus(item, run)
  if (s === 'completed' || s === 'aborted') return false
  switch (item.status) {
    case 'started':
    case 'needs_attention':
    case 'blocked':
    case 'buggy':
      return true
    case 'stopped':
      return isPausedByPerson(item, run)
    default:
      return false
  }
}

/** The one state-specific primary action; mobile labels follow the same state mapping. */
export function primaryAction(
  item: ActionItem,
  { mobile = false, run }: { mobile?: boolean; run?: ActionRun | null } = {},
): PrimaryAction {
  switch (item.status) {
    case 'pending':
    case 'queued':
      return { kind: 'start', label: 'Start', needs: 'work' }
    case 'started':
      return { kind: 'pause', label: mobile ? 'Pause Run' : 'Pause', needs: 'work' }
    case 'needs_attention': {
      const kind = item.waiting_for?.kind
      if (kind === 'gate')
        return mobile
          ? { kind: 'answer', label: 'Review Clarifications', needs: null }
          : { kind: 'review', label: 'Review Plan', needs: null }
      // Questions can't be answered in the app yet: open the item.
      if (kind) return { kind: 'view', label: 'View', needs: null }
      // A refused start: the fix is to start it again (retry would be 409).
      if (!item.run_id) return { kind: 'start', label: 'Start', needs: 'work' }
      if (isFailedRun(item, run)) return { kind: 'retry', label: 'Retry', needs: 'work' }
      return { kind: 'view', label: 'View', needs: null }
    }
    case 'stopped':
      if (isPausedByPerson(item, run)) return { kind: 'resume', label: 'Resume', needs: 'work' }
      return isAbortedRun(item, run)
        ? { kind: 'retry', label: 'Restart', needs: 'work' }
        : { kind: 'view', label: 'View', needs: null }
    case 'buggy':
      return { kind: 'retry', label: 'Relaunch', needs: 'work' }
    case 'blocked':
      return { kind: 'retry', label: 'Retry verification', needs: 'work' }
    default:
      return { kind: 'view', label: 'View', needs: null }
  }
}

/** Every action the item offers now, and the primary one. */
export function itemActions(
  item: ActionItem,
  { mobile = false, run }: { mobile?: boolean; run?: ActionRun | null } = {},
): ItemActionSet {
  if (item.archived) {
    return {
      primary: { kind: 'view', label: 'View', needs: null },
      start: false, pause: false, resume: false, retry: false,
      retryLabel: 'Retry', abort: false, edit: false, delete: false,
    }
  }
  const fresh = notStarted(item)
  return {
    primary: primaryAction(item, { mobile, run }),
    start: fresh,
    pause: item.status === 'started',
    resume: isPausedByPerson(item, run),
    retry: item.status === 'buggy' || item.status === 'blocked' || isFailedRun(item, run) || isAbortedRun(item, run),
    retryLabel:
      item.status === 'buggy' ? 'Relaunch' : item.status === 'blocked' ? 'Retry verification' : item.status === 'stopped' ? 'Restart' : 'Retry',
    abort: canAbort(item, run),
    edit: fresh,
    delete: fresh,
  }
}

/** What an item waits for, in a few words ("Gate clarify-gate", "Questions", or the failure). */
export function waitingText(item: WorkItem): string {
  const w = item.waiting_for
  if (w?.kind === 'gate') return `Gate ${w.step_id ?? ''}`.trim()
  if (w?.kind === 'questions' || w?.kind === 'question') return 'Clarifying questions'
  return item.start_error ?? item.reason ?? 'Needs attention'
}

/** Toast title once a verb succeeded: "CB-4 paused". */
export const DONE: Record<ItemVerb, string> = {
  start: 'started',
  pause: 'paused',
  resume: 'resumed',
  retry: 'relaunched',
}

// ------------------------------------------------------------------ gates

/** Until the run loads, a work item gate offers approve / reject. */
export const DEFAULT_GATE_OPTIONS = ['approve', 'reject']

/**
 * Which of the gate's option strings approve and reject: approve is the one starting
 * approve / accept / yes, else the first; reject the one starting reject / abort / no, else
 * the last one that isn't approve (null when there is only one option).
 */
export function gateChoices(options: readonly string[] | null | undefined): { approve: string; reject: string | null } {
  const list = options?.length ? options : DEFAULT_GATE_OPTIONS
  const approve = list.find((o) => /^(approve|accept|yes)/i.test(o)) ?? list[0]
  const reject =
    list.find((o) => o !== approve && /^(reject|abort|no\b)/i.test(o)) ??
    [...list].reverse().find((o) => o !== approve) ??
    null
  return { approve, reject }
}

/** The button text for a gate choice ("Approve & Plan", "Reject (Abort)", else the option). */
export function gateChoiceLabel(choice: string): string {
  if (/^approve$/i.test(choice)) return 'Approve & Plan'
  if (/^reject$/i.test(choice)) return 'Reject (Abort)'
  return choice
}

/** A step's definition by id, anywhere in the workflow (inside if / do-while too). */
export function findStepDef(definition: WorkflowDefinition | null | undefined, id: string | null | undefined) {
  if (!definition || !id) return null
  const walk = (steps: WorkflowStepDef[] | null | undefined): WorkflowStepDef | null => {
    for (const s of steps ?? []) {
      if (s.id === id) return s
      const inner =
        s.type === 'if' ? walk([...(s.then ?? []), ...(s.else ?? [])]) : s.type === 'do-while' ? walk(s.steps) : null
      if (inner) return inner
    }
    return null
  }
  return walk(definition.steps)
}

/** A gate step's `on_reject` from the workflow definition (null when unknown). */
export function gateOnReject(definition: WorkflowDefinition | null | undefined, stepId: string | null | undefined) {
  const def = findStepDef(definition, stepId)
  return def?.type === 'gate' ? (def.on_reject ?? null) : null
}
