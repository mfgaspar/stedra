import { render, screen } from '@testing-library/react'
import type { CardStatus, StepCard } from '../pipeline'
import { Stepper } from '../Stepper'

const statuses: CardStatus[] = ['completed', 'failed', 'paused', 'running', 'pending', 'skipped', 'aborted']

const surfaces: Record<CardStatus, string> = {
  completed: 'bg-positive-tint/50',
  failed: 'bg-critical-surface/50',
  paused: 'bg-attention-tint/50',
  running: 'bg-info-tint/50',
  pending: 'bg-neutral-tint/50',
  skipped: 'bg-neutral-tint/50',
  aborted: 'bg-neutral-tint/50',
}

function makeCard(status: CardStatus): StepCard {
  return {
    id: status,
    name: status,
    description: null,
    type: 'command',
    command: null,
    status,
    execs: [],
    model: null,
    engine: null,
    durationMs: null,
    costUsd: 0,
    iterations: null,
    maxIterations: null,
    gate: null,
    loop: null,
  }
}

function renderStepper(waitingStep: string | null = null) {
  const cards = statuses.map(makeCard)
  return render(
    <Stepper
      groups={[{ label: '1. stage', ids: cards.map((card) => card.id), cards }]}
      selectedId={null}
      waitingStep={waitingStep}
    />,
  )
}

describe('Stepper', () => {
  it.each(statuses)('uses the soft %s status surface', (status) => {
    renderStepper()

    expect(screen.getByRole('button', { name: `${status}, ${status}` })).toHaveClass(surfaces[status])
  })

  it('keeps the stage group transparent', () => {
    renderStepper()

    expect(screen.getByRole('region', { name: '1. stage' }).className).not.toMatch(/\bbg-/)
  })

  it('uses the attention surface for an explicitly waiting step', () => {
    renderStepper('completed')

    expect(screen.getByRole('button', { name: 'completed, completed' })).toHaveClass('bg-attention-tint/50')
  })
})
