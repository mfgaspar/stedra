import { render, screen, within } from '@testing-library/react'
import type { RunEvent } from '@/api/types'
import { fixtures } from '@/test/msw/handlers'
import { StepLog } from '../StepLog'
import type { StepCard } from '../pipeline'

describe('StepLog', () => {
  it('does not display run-level notices in a step log', () => {
    const execution = fixtures.runCompleted.steps[0]!
    const card: StepCard = {
      id: execution.step_id,
      name: execution.step_id,
      description: null,
      type: execution.type,
      command: null,
      status: execution.status,
      execs: [execution],
      model: execution.model,
      engine: execution.engine,
      durationMs: execution.duration_ms,
      costUsd: execution.cost_usd,
      iterations: null,
      maxIterations: null,
      gate: null,
      loop: null,
    }
    const notice: RunEvent = {
      seq: 99,
      ts: '2026-12-11T12:04:05',
      run_id: fixtures.runCompleted.id,
      type: 'notice',
      message: "Configured engine 'claude' is unavailable; using 'copilot'.",
    }

    render(<StepLog card={card} events={[notice]} live={false} loading={false} onClose={() => {}} />)

    const log = screen.getByRole('log', { name: `Log of ${card.id}` })
    expect(within(log).queryByText(`Run notice: ${notice.message}`)).not.toBeInTheDocument()
  })

  it('renders Markdown only for agent message and reasoning lines', () => {
    const execution = fixtures.runCompleted.steps.find((step) => step.step_id === 'specify')!
    const card: StepCard = {
      id: execution.step_id,
      name: execution.step_id,
      description: null,
      type: execution.type,
      command: null,
      status: execution.status,
      execs: [execution],
      model: execution.model,
      engine: execution.engine,
      durationMs: execution.duration_ms,
      costUsd: execution.cost_usd,
      iterations: null,
      maxIterations: null,
      gate: null,
      loop: null,
    }
    const events: RunEvent[] = [
      {
        seq: 1,
        ts: '2026-12-11T12:04:05',
        run_id: fixtures.runCompleted.id,
        type: 'engine_event',
        exec_id: execution.exec_id,
        hook_exec_id: null,
        event: {
          kind: 'message',
          text: 'Updated **Edge cases**.\n\n| Area | Status |\n| --- | --- |\n| Scope | Clear |\n\n[Guide](https://example.test) <img src=x onerror=alert(1)>',
        },
      },
      {
        seq: 2,
        ts: '2026-12-11T12:04:06',
        run_id: fixtures.runCompleted.id,
        type: 'engine_event',
        exec_id: execution.exec_id,
        hook_exec_id: null,
        event: {
          kind: 'progress',
          stage: 'thinking',
          label: null,
          detail: '**Reasoning** summary',
        },
      },
      {
        seq: 3,
        ts: '2026-12-11T12:04:07',
        run_id: fixtures.runCompleted.id,
        type: 'engine_event',
        exec_id: execution.exec_id,
        hook_exec_id: null,
        event: {
          kind: 'notice',
          category: 'warning',
          label: '**Plain notice**',
          detail: null,
          severity: 'warning',
        },
      },
    ]

    render(<StepLog card={card} events={events} live={false} loading={false} onClose={() => {}} />)

    const log = screen.getByRole('log', { name: `Log of ${card.id}` })
    expect(within(log).getByText('Edge cases', { selector: 'strong' })).toBeInTheDocument()
    expect(within(log).getByRole('table')).toBeInTheDocument()
    expect(within(log).getByText('Reasoning', { selector: 'strong' })).toBeInTheDocument()
    expect(within(log).getByText('Guide')).toBeInTheDocument()
    expect(within(log).queryByRole('link')).not.toBeInTheDocument()
    expect(log.querySelector('img')).not.toBeInTheDocument()
    expect(within(log).getByText('**Plain notice**')).toBeInTheDocument()
    expect(log).toHaveTextContent('Agent:')
    expect(log).toHaveTextContent('Reasoning:')
    expect(within(log).getByText('12:04:05')).toBeVisible()
  })
})
