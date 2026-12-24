import { render, screen, within } from '@testing-library/react'
import type { CardStatus, StepCard } from '../pipeline'
import { PipelineProgress } from '../PipelineProgress'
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

function renderStepper(waitingStep: string | null = null, hasWorkflowDefinition = true) {
  const cards = statuses.map(makeCard)
  return render(
    <Stepper
      groups={[{ label: '1. stage', ids: cards.map((card) => card.id), cards }]}
      selectedId={null}
      waitingStep={waitingStep}
      hasWorkflowDefinition={hasWorkflowDefinition}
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

  it('shows executed, missing, and failed counts with matching bar segments', () => {
    const { container } = renderStepper()

    expect(screen.getByRole('group', {
      name: 'Progress for 1. stage: 5 executed, 1 missing, 1 failed',
    })).toBeInTheDocument()
    expect(screen.getByText('5 executed')).toBeInTheDocument()
    expect(screen.getByText('1 missing')).toBeInTheDocument()
    expect(screen.getByText('1 failed')).toBeInTheDocument()
    expect([...container.querySelectorAll('[data-step-status]')].map((segment) => segment.getAttribute('data-step-status')))
      .toEqual(statuses)
    expect(container.querySelector('[data-step-status="completed"]')).toHaveClass('bg-positive-ink')
    expect(container.querySelector('[data-step-status="skipped"]')).toHaveClass('bg-line-strong')
    expect(container.querySelector('[data-step-status="running"]')).toHaveClass('bg-info-ink')
    expect(container.querySelector('[data-step-status="paused"]')).toHaveClass('bg-attention-ink')
    expect(container.querySelector('[data-step-status="pending"]')).toHaveClass('bg-line')
    expect(container.querySelector('[data-step-status="failed"]')).toHaveClass('bg-critical')
    expect(container.querySelector('[data-step-status="aborted"]')).toHaveClass('bg-line-strong')
    expect(container.querySelector('[data-step-status]')?.parentElement).toHaveClass('gap-0.5')
  })

  it('keeps observed cards but hides group progress without a workflow definition', () => {
    const { container } = renderStepper(null, false)

    expect(screen.getByRole('button', { name: 'completed, completed' })).toBeInTheDocument()
    expect(container.querySelector('[data-outcome]')).not.toBeInTheDocument()
  })

  it('does not render a bar for an empty summary', () => {
    const { container } = render(
      <PipelineProgress
        label="Pipeline progress"
        cards={[]}
      />,
    )

    expect(container.firstChild).toBeNull()
  })

  it('hides zero outcome labels but keeps the complete accessible summary', () => {
    render(
      <PipelineProgress
        label="Progress for completed group"
        cards={Array.from({ length: 5 }, (_, index) => ({
          ...makeCard('completed'),
          id: `completed-${index}`,
        }))}
      />,
    )

    expect(screen.getByText('5 executed')).toBeInTheDocument()
    expect(screen.queryByText('0 missing')).not.toBeInTheDocument()
    expect(screen.queryByText('0 failed')).not.toBeInTheDocument()
    expect(screen.getByRole('group', {
      name: 'Progress for completed group: 5 executed, 0 missing, 0 failed',
    })).toBeInTheDocument()
  })

  it.each([
    { durationMs: 1200, costUsd: 0, expected: '1.2s' },
    { durationMs: null, costUsd: 0.02, expected: '$0.02' },
    { durationMs: 1200, costUsd: 0.02, expected: '1.2s · $0.02' },
  ])('shows clean timing metadata for $expected', ({ durationMs, costUsd, expected }) => {
    const card = makeCard('completed')
    card.durationMs = durationMs
    card.costUsd = costUsd
    render(
      <Stepper
        groups={[{ label: '1. stage', ids: [card.id], cards: [card] }]}
        selectedId={null}
        waitingStep={null}
        hasWorkflowDefinition
      />,
    )

    expect(screen.getByText(expected, { exact: true })).toBeInTheDocument()
  })

  it('keeps the stage title and status together in a shrinkable header', () => {
    renderStepper()

    const region = screen.getByRole('region', { name: '1. stage' })
    expect(within(region).getByText('1. stage')).toHaveClass('min-w-0')
    expect(within(region).getByText('Completed')).toHaveClass('shrink-0')
  })
})
