import { describe, expect, it } from 'vitest'
import type { RunStep } from '@/api/types'
import { fixtures } from '@/test/msw/handlers'
import {
  activeCard,
  allCards,
  buildPipeline,
  formatDuration,
  previousCommand,
  stagesFor,
  stepProgress,
  stageStatus,
  type StepCard,
  type StepGroup,
} from '../pipeline'

const def = fixtures.workflowAutomated.definition

describe('stagesFor', () => {
  it("groups the automated workflow's top-level steps into the design's five stages", () => {
    expect(stagesFor(def.steps.map((s) => s.id))).toEqual([
      { label: '1. specify & clarify', ids: ['constitution', 'specify', 'clarify'] },
      { label: '2. plan & tasks', ids: ['plan', 'skills', 'checklist', 'tasks'] },
      { label: '3. analyze', ids: ['analyze'] },
      { label: '4. implement', ids: ['implement'] },
      { label: '5. converge loop', ids: ['converge-loop', 'converged-check'] },
    ])
  })

  it("uses the workflow's own stages: in workflow order, a step no stage names on its own", () => {
    const declared = [
      { name: 'triage', steps: ['assess', 'review-assessment'] },
      { name: 'fix', steps: ['fix-loop', 'converged-check'] },
    ]
    expect(stagesFor(['assess', 'review-assessment', 'fix-loop', 'verify-if-passing', 'converged-check'], declared)).toEqual([
      { label: '1. triage', ids: ['assess', 'review-assessment'] },
      { label: '2. fix', ids: ['fix-loop', 'converged-check'] },
      { label: '3. verify-if-passing', ids: ['verify-if-passing'] },
    ])
  })

  it('uses one stage per top-level step for any other workflow (bugfix)', () => {
    // bugfix 2.3: it ends with a converged-check too, which mustn't pull in the five stages
    expect(stagesFor(['assess', 'review-assessment', 'fix-loop', 'verify-if-passing', 'converged-check'])).toEqual([
      { label: '1. assess', ids: ['assess'] },
      { label: '2. review-assessment', ids: ['review-assessment'] },
      { label: '3. fix-loop', ids: ['fix-loop'] },
      { label: '4. verify-if-passing', ids: ['verify-if-passing'] },
      { label: '5. converged-check', ids: ['converged-check'] },
    ])
  })
})

describe('buildPipeline', () => {
  it('lists every step of the definition in order, merged with a completed run', () => {
    const groups = buildPipeline(def, fixtures.runCompleted.steps, true)
    expect(groups.map((g) => g.label)).toHaveLength(5)
    expect(groups[0].cards.map((c) => c.id)).toEqual(['constitution-run', 'specify', 'clarify-run', 'clarify-gate'])
    const byId = Object.fromEntries(allCards(groups).map((c) => [c.id, c]))
    expect(byId['constitution-run'].status).toBe('skipped')
    expect(byId.specify).toMatchObject({ status: 'completed', command: 'stedra-specify', engine: 'claude',
      costUsd: fixtures.runCompleted.steps.filter((s) => s.step_id === 'specify').reduce((n, s) => n + (s.cost_usd ?? 0), 0),
    })
    expect(byId['clarify-gate'].gate).toEqual(expect.objectContaining({ onReject: 'abort', options: ['approve', 'reject'] }))
    expect(byId.converge).toMatchObject({ loop: 'converge-loop', iterations: 1, maxIterations: 3 })
    // never reached in a completed run: skipped, not pending
    expect(byId['skills-install'].status).toBe('skipped')
    expect(groups[4].cards.map((c) => c.id)).toEqual(['converge', 'open-tasks', 'implement-remaining', 'remaining-tasks', 'converged-check'])
  })

  it('carries workflow names and descriptions and falls back to id and command context', () => {
    const namedDefinition = {
      ...def,
      steps: def.steps.map((step) =>
        step.id === 'specify'
          ? { ...step, name: 'Write specification', description: 'Turn the request into a clear spec.' }
          : step,
      ),
    }
    const cards = allCards(buildPipeline(namedDefinition, fixtures.runCompleted.steps))
    expect(cards.find((card) => card.id === 'specify')).toMatchObject({
      name: 'Write specification',
      description: 'Turn the request into a clear spec.',
    })
    expect(cards.find((card) => card.id === 'clarify-run')).toMatchObject({
      name: 'clarify-run',
      description: null,
      command: 'stedra-clarify',
    })
  })

  it('shows the steps not run yet as pending and the waiting gate as paused', () => {
    const groups = buildPipeline(def, fixtures.runGate.steps)
    const byId = Object.fromEntries(allCards(groups).map((c) => [c.id, c]))
    expect(byId['clarify-gate'].status).toBe('paused')
    expect(byId.plan.status).toBe('pending')
    expect(byId['converged-check'].status).toBe('pending')
    expect(activeCard(groups)?.id).toBe('clarify-gate')
    expect(previousCommand(groups, 'clarify-gate')?.id).toBe('clarify-run')
  })

  it('without a definition, groups the executed steps by top-level step', () => {
    const groups = buildPipeline(null, fixtures.runGate.steps)
    expect(groups.map((g) => g.label)).toEqual(['1. specify & clarify'])
    expect(groups[0].cards.map((c) => c.id)).toEqual(['constitution', 'specify', 'clarify-run', 'clarify-gate'])
    expect(groups[0].cards.find((card) => card.id === 'clarify-run')).toMatchObject({
      name: 'clarify-run',
      description: null,
      command: null,
    })
  })

  it('follows the running step', () => {
    const steps: RunStep[] = fixtures.runGate.steps.map((s) =>
      s.step_id === 'clarify-run' ? { ...s, status: 'running' } : s,
    )
    expect(activeCard(buildPipeline(def, steps))?.id).toBe('clarify-run')
  })
})

describe('formatDuration', () => {
  it('formats ms, seconds and minutes', () => {
    expect(formatDuration(null)).toBe('—')
    expect(formatDuration(140)).toBe('140ms')
    expect(formatDuration(5198)).toBe('5.2s')
    expect(formatDuration(64_000)).toBe('1m 04s')
  })
})

describe('stageStatus', () => {
  const group = (...statuses: string[]): StepGroup => ({
    label: '1. x',
    ids: [],
    cards: statuses.map((status, i) => ({ id: `s${i}`, status }) as unknown as StepGroup['cards'][number]),
  })
  it('puts waiting and failing first, then running, then done', () => {
    expect(stageStatus(group('completed', 'paused', 'pending'))).toBe('paused')
    expect(stageStatus(group('completed', 'failed'))).toBe('failed')
    expect(stageStatus(group('completed', 'running'))).toBe('running')
    expect(stageStatus(group('completed', 'pending'))).toBe('running')
    expect(stageStatus(group('pending', 'pending'))).toBe('pending')
    expect(stageStatus(group('skipped', 'skipped'))).toBe('skipped')
    expect(stageStatus(group('completed', 'skipped'))).toBe('completed')
  })
})

describe('stepProgress', () => {
  const template = allCards(buildPipeline(def, []))[0]
  const card = (id: string, status: StepCard['status'], execs: RunStep[] = []): StepCard => ({
    ...template,
    id,
    status,
    execs,
  })

  it('counts skipped steps with completed/executed work, once by latest status', () => {
    const execution = fixtures.runCompleted.steps[0]
    const cards = [
      card('complete', 'completed'),
      card('running', 'running'),
      card('paused', 'paused'),
      card('aborted', 'aborted'),
      card('pending', 'pending'),
      card('skipped', 'skipped'),
      card('failed', 'failed'),
      card('retried', 'completed', [execution, { ...execution, exec_id: 'retry' }]),
    ]

    expect(stepProgress(cards)).toEqual({ executed: 6, missing: 1, failed: 1, total: 8 })
  })

  it('returns zero counts for an empty group', () => {
    expect(stepProgress([])).toEqual({ executed: 0, missing: 0, failed: 0, total: 0 })
  })
})
