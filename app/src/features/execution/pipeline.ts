import type { ExecStatus, RunStep, WorkflowDefinition, WorkflowStage, WorkflowStepDef } from '@/api/types'

/*
 * The pipeline stepper's model: the workflow definition's steps, in order, merged with the
 * run's step executions (a flat list nested only through parent_exec_id). Pure functions,
 * unit-tested in __tests__/pipeline.test.ts.
 */

export type CardStatus = ExecStatus | 'pending'

/** One card of the stepper: a leaf step of the workflow (containers are flattened). */
export interface StepCard {
  /** The step's id in the workflow (unique within it). */
  id: string
  name: string
  description: string | null
  type: string
  /** `stedra-specify` for command steps; null otherwise. */
  command: string | null
  status: CardStatus
  /** Every execution of this step, oldest first (loop iterations, attempts). */
  execs: RunStep[]
  /** Model and engine of the latest execution (or the definition's literal ones). */
  model: string | null
  engine: string | null
  /** Summed over executions; null when nothing ran yet. */
  durationMs: number | null
  costUsd: number
  /** Inside a do-while: how many iterations ran, and the maximum. */
  iterations: number | null
  maxIterations: number | null
  /** Gate steps: options and what a reject does. */
  gate: { options: string[]; onReject: string; message: string } | null
  /** Id of the do-while this step loops in, if any. */
  loop: string | null
}

export interface StepGroup {
  /** `1. specify & clarify`. */
  label: string
  /** Top-level step ids the group covers. */
  ids: string[]
  cards: StepCard[]
}

/**
 * Fallback stages for a definition without `stages:` (older servers): the automated workflow's
 * five, by top-level step id. A definition whose top-level steps match none of these is grouped
 * one stage per top-level step.
 */
export const STAGES: WorkflowStage[] = [
  { name: 'specify & clarify', steps: ['constitution', 'specify', 'clarify'] },
  { name: 'plan & tasks', steps: ['plan', 'skills', 'checklist', 'tasks'] },
  { name: 'analyze', steps: ['analyze'] },
  { name: 'implement', steps: ['implement'] },
  { name: 'converge loop', steps: ['converge-loop', 'converged-check'] },
]

const FINISHED: ExecStatus[] = ['completed', 'failed', 'skipped', 'aborted']

/** A literal value, not a `{{ template }}`. */
function literal(v: string | null | undefined): string | null {
  if (!v) return null
  return v.includes('{{') ? null : v
}

interface Leaf {
  def: WorkflowStepDef
  /** Containers above it, innermost last. */
  parents: WorkflowStepDef[]
  loop: (WorkflowStepDef & { type: 'do-while' }) | null
}

function leaves(def: WorkflowStepDef, parents: WorkflowStepDef[] = [], loop: Leaf['loop'] = null): Leaf[] {
  if (def.type === 'if') {
    const kids = [...(def.then ?? []), ...(def.else ?? [])]
    return kids.flatMap((k) => leaves(k, [...parents, def], loop))
  }
  if (def.type === 'do-while') {
    return def.steps.flatMap((k) => leaves(k, [...parents, def], def))
  }
  return [{ def, parents, loop }]
}

function byStepId(steps: RunStep[]): Map<string, RunStep[]> {
  const m = new Map<string, RunStep[]>()
  for (const s of steps) {
    const list = m.get(s.step_id)
    if (list) list.push(s)
    else m.set(s.step_id, [s])
  }
  return m
}

function cardFrom(
  id: string,
  type: string,
  execs: RunStep[],
  opts: { def?: WorkflowStepDef; parentExecs?: RunStep[]; loop?: Leaf['loop']; runCompleted?: boolean } = {},
): StepCard {
  const { def, parentExecs = [], loop = null, runCompleted = false } = opts
  const latest = execs[execs.length - 1]
  let status: CardStatus
  if (latest) status = latest.status
  else if (runCompleted || parentExecs.some((p) => FINISHED.includes(p.status))) status = 'skipped'
  else status = 'pending'
  const ran = execs.filter((e) => e.duration_ms !== null)
  const defEngine = def && 'engine' in def ? literal(def.engine) : null
  const defModel = def && 'model' in def ? literal(def.model) : null
  const iterations = loop ? new Set(execs.map((e) => e.iteration ?? 1)).size : null
  return {
    id,
    name: def?.name || id,
    description: def?.description || null,
    type,
    command: def?.type === 'command' ? def.command : null,
    status,
    execs,
    model: latest ? latest.model : defModel,
    engine: latest ? latest.engine : defEngine,
    durationMs: ran.length ? ran.reduce((n, e) => n + (e.duration_ms ?? 0), 0) : null,
    costUsd: execs.reduce((n, e) => n + (e.cost_usd ?? 0), 0),
    iterations,
    maxIterations: loop ? loop.max_iterations : null,
    gate:
      def?.type === 'gate' ? { options: def.options, onReject: def.on_reject, message: def.message } : null,
    loop: loop?.id ?? null,
  }
}

/**
 * Group top-level ids into stages, in workflow order. `declared` (the workflow's `stages:`) wins;
 * without it, the built-in five when they match, else one stage per step. A top-level step no
 * stage names gets a stage of its own. `converged-check` alone doesn't count as a match for the
 * built-in five: the bugfix workflows end with one too.
 */
export function stagesFor(topIds: string[], declared?: WorkflowStage[] | null): { label: string; ids: string[] }[] {
  let stages: WorkflowStage[] = []
  if (declared?.length) stages = declared
  else {
    const known = new Set(STAGES.flatMap((s) => s.steps).filter((id) => id !== 'converged-check'))
    if (topIds.some((id) => known.has(id))) stages = STAGES
  }
  const out: { name: string; ids: string[] }[] = []
  for (const id of topIds) {
    const stage = stages.find((s) => s.steps.includes(id))
    const name = stage?.name ?? id
    const existing = stage ? out.find((g) => g.name === name) : undefined
    if (existing) existing.ids.push(id)
    else out.push({ name, ids: [id] })
  }
  return out.map((g, i) => ({ label: `${i + 1}. ${g.name}`, ids: g.ids }))
}

export type StageStatus = 'pending' | 'running' | 'paused' | 'completed' | 'failed' | 'aborted' | 'skipped'

/**
 * Failed steps the run went past (a `continue_on_error` step, or a loop's check that "fails" by
 * finding nothing): some step after it in the pipeline ran. They don't make a stage fail.
 */
export function toleratedFailures(groups: StepGroup[]): Set<string> {
  const cards = allCards(groups)
  const out = new Set<string>()
  cards.forEach((c, i) => {
    if (c.status === 'failed' && cards.slice(i + 1).some((k) => k.execs.length > 0 && k.status !== 'skipped')) out.add(c.id)
  })
  return out
}

/**
 * One status for a whole stage: waiting (paused) or failing first, then running, then done.
 * A stage partly done and partly pending is running (the run is between its steps). Failures in
 * `tolerated` (see toleratedFailures) count as done.
 */
export function stageStatus(group: StepGroup, tolerated: Set<string> = new Set()): StageStatus {
  const st = group.cards.map((c) => (c.status === 'failed' && tolerated.has(c.id) ? 'completed' : c.status))
  if (st.length === 0) return 'pending'
  if (st.includes('paused')) return 'paused'
  if (st.includes('failed')) return 'failed'
  if (st.includes('aborted')) return 'aborted'
  if (st.includes('running')) return 'running'
  if (st.every((s) => s === 'pending')) return 'pending'
  if (st.every((s) => s === 'skipped')) return 'skipped'
  if (st.every((s) => s === 'completed' || s === 'skipped')) return 'completed'
  return 'running'
}

export interface StepProgressSummary {
  executed: number
  missing: number
  failed: number
  total: number
}

/** Counts each workflow leaf once by its current status, not by its execution attempts. */
export function stepProgress(cards: StepCard[]): StepProgressSummary {
  const summary = { executed: 0, missing: 0, failed: 0, total: 0 }
  for (const card of cards) {
    switch (card.status) {
      case 'completed':
      case 'running':
      case 'paused':
      case 'aborted':
      case 'skipped':
        summary.executed++
        break
      case 'pending':
        summary.missing++
        break
      case 'failed':
        summary.failed++
        break
    }
  }
  summary.total = summary.executed + summary.missing + summary.failed
  return summary
}

/** Summed time and cost of a stage's cards, and how many steps ran. */
export function stageTotals(group: StepGroup): { durationMs: number | null; costUsd: number; ran: number } {
  const ran = group.cards.filter((c) => c.durationMs !== null)
  return {
    durationMs: ran.length ? ran.reduce((n, c) => n + (c.durationMs ?? 0), 0) : null,
    costUsd: group.cards.reduce((n, c) => n + c.costUsd, 0),
    ran: group.cards.filter((c) => c.execs.length > 0 && c.status !== 'skipped').length,
  }
}

/**
 * The stepper: groups of cards in workflow order. With a definition, every step shows (also
 * the ones not run yet); without one, the run's executed steps (leaves of the parent tree).
 */
export function buildPipeline(
  definition: WorkflowDefinition | null | undefined,
  runSteps: RunStep[],
  /** The run completed: steps it never ran were skipped (not still pending). */
  runCompleted = false,
): StepGroup[] {
  const execsById = byStepId(runSteps)
  if (definition) {
    const seen = new Set<string>()
    const tops = definition.steps
    const groups = stagesFor(
      tops.map((t) => t.id),
      definition.stages,
    )
    const cardsFor = (top: WorkflowStepDef): StepCard[] =>
      leaves(top).map(({ def, parents, loop }) => {
        seen.add(def.id)
        const parentExecs = parents.flatMap((p) => execsById.get(p.id) ?? [])
        return cardFrom(def.id, def.type, execsById.get(def.id) ?? [], { def, parentExecs, loop, runCompleted })
      })
    const out: StepGroup[] = groups.map((g) => ({
      label: g.label,
      ids: g.ids,
      cards: g.ids.flatMap((id) => {
        const top = tops.find((t) => t.id === id)
        return top ? cardsFor(top) : []
      }),
    }))
    // Steps the run executed that the definition doesn't know (a changed workflow): append.
    const known = new Set<string>()
    const walk = (d: WorkflowStepDef) => {
      known.add(d.id)
      if (d.type === 'if') [...(d.then ?? []), ...(d.else ?? [])].forEach(walk)
      if (d.type === 'do-while') d.steps.forEach(walk)
    }
    tops.forEach(walk)
    const extraLeaves = leafExecs(runSteps).filter((id) => !known.has(id) && !seen.has(id))
    if (extraLeaves.length) {
      out.push({
        label: `${out.length + 1}. other`,
        ids: extraLeaves,
        cards: extraLeaves.map((id) => cardFrom(id, execsById.get(id)![0].type, execsById.get(id)!)),
      })
    }
    return out
  }
  // No definition: top-level executions are the groups, their leaf descendants the cards.
  const tops = runSteps.filter((s) => !s.parent_exec_id)
  const topIds = [...new Set(tops.map((s) => s.step_id))]
  return stagesFor(topIds).map((g) => ({
    label: g.label,
    ids: g.ids,
    cards: g.ids.flatMap((id) => {
      const leafIds = leafExecs(runSteps, id)
      return leafIds.map((lid) => {
        const execs = execsById.get(lid)!
        return cardFrom(lid, execs[0].type, execs)
      })
    }),
  }))
}

const CONTAINERS = ['if', 'do-while']

/** Leaf step ids in execution order (under the top-level step `topId`, or all). */
function leafExecs(runSteps: RunStep[], topId?: string): string[] {
  const byExec = new Map(runSteps.map((s) => [s.exec_id, s]))
  const topOf = (s: RunStep): RunStep => {
    let cur = s
    for (let guard = 0; cur.parent_exec_id && guard < 50; guard++) {
      const p = byExec.get(cur.parent_exec_id)
      if (!p) break
      cur = p
    }
    return cur
  }
  const ids: string[] = []
  for (const s of runSteps) {
    if (topId && topOf(s).step_id !== topId) continue
    const hasKids = runSteps.some((k) => k.parent_exec_id === s.exec_id)
    if (CONTAINERS.includes(s.type) && hasKids) continue
    if (!ids.includes(s.step_id)) ids.push(s.step_id)
  }
  return ids
}

export function allCards(groups: StepGroup[]): StepCard[] {
  return groups.flatMap((g) => g.cards)
}

/** The card to follow by default: the running one, else the paused (gate) one. */
export function activeCard(groups: StepGroup[]): StepCard | null {
  const cards = allCards(groups)
  return cards.find((c) => c.status === 'running') ?? cards.find((c) => c.status === 'paused') ?? null
}

/** The command step right before `stepId` in the stepper (the gate's subject: clarify-run). */
export function previousCommand(groups: StepGroup[], stepId: string): StepCard | null {
  const cards = allCards(groups)
  const i = cards.findIndex((c) => c.id === stepId)
  for (let j = i - 1; j >= 0; j--) if (cards[j].type === 'command' && cards[j].execs.length) return cards[j]
  return null
}

/** `5.2s`, `1m 04s`, `—`. */
export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—'
  if (ms < 1000) return `${ms}ms`
  const s = ms / 1000
  if (s < 60) return `${s.toFixed(1)}s`
  const m = Math.floor(s / 60)
  return `${m}m ${String(Math.round(s % 60)).padStart(2, '0')}s`
}
