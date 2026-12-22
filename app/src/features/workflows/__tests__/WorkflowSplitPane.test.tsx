import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/ui'
import { WorkflowSplitPane } from '../WorkflowSplitPane'

function renderPane(mode: 'split' | 'yaml' = 'split') {
  return render(
    <TooltipProvider>
      <WorkflowSplitPane mode={mode} graph={<div>Graph</div>} editor={<div>YAML</div>} inspector={<div>Inspector</div>} />
    </TooltipProvider>,
  )
}

afterEach(() => { localStorage.clear(); vi.restoreAllMocks() })

describe('WorkflowSplitPane', () => {
  it('resizes both dividers by keyboard and pointer and remembers their widths', async () => {
    const user = userEvent.setup()
    const first = renderPane()
    const graph = screen.getByRole('separator', { name: 'Resize Graph preview panel' })
    const inspector = screen.getByRole('separator', { name: 'Resize Step inspector panel' })
    graph.focus()
    await user.keyboard('{ArrowRight}')
    expect(graph).toHaveAttribute('aria-valuenow', '316')
    fireEvent.pointerDown(graph, { button: 0, pointerId: 1, clientX: 100 })
    fireEvent.pointerMove(graph, { pointerId: 1, clientX: 136 })
    fireEvent.pointerUp(graph, { pointerId: 1 })
    expect(graph).toHaveAttribute('aria-valuenow', '352')
    inspector.focus()
    await user.keyboard('{ArrowLeft}')
    expect(inspector).toHaveAttribute('aria-valuenow', '316')
    fireEvent.pointerDown(inspector, { button: 0, pointerId: 2, clientX: 400 })
    fireEvent.pointerMove(inspector, { pointerId: 2, clientX: 350 })
    fireEvent.pointerUp(inspector, { pointerId: 2 })
    expect(inspector).toHaveAttribute('aria-valuenow', '366')
    first.unmount()
    renderPane()
    expect(screen.getByRole('separator', { name: 'Resize Graph preview panel' })).toHaveAttribute('aria-valuenow', '352')
    expect(screen.getByRole('separator', { name: 'Resize Step inspector panel' })).toHaveAttribute('aria-valuenow', '366')
  })

  it('hides the inspector and its divider while keeping a keyboard-operable toggle in YAML view', async () => {
    const user = userEvent.setup()
    renderPane('yaml')
    expect(screen.queryByRole('separator', { name: 'Resize Graph preview panel' })).not.toBeInTheDocument()
    const hide = screen.getByRole('button', { name: 'Hide step inspector' })
    expect(hide).toHaveAttribute('aria-expanded', 'true')
    await user.click(hide)
    expect(screen.getByText('Inspector')).not.toBeVisible()
    expect(screen.queryByRole('separator', { name: 'Resize Step inspector panel' })).not.toBeInTheDocument()
    const show = screen.getByRole('button', { name: 'Show step inspector' })
    expect(show).toHaveAttribute('aria-expanded', 'false')
    await user.click(show)
    expect(screen.getByText('Inspector')).toBeInTheDocument()
  })

  it('keeps the Features-style rail toggle at the top while hiding and restoring the inspector', async () => {
    const user = userEvent.setup()
    const { container } = renderPane()
    const layout = container.firstElementChild as HTMLElement
    const hide = screen.getByRole('button', { name: 'Hide step inspector' })
    expect(hide).toHaveClass('h-20', 'w-6', 'before:border-control-edge')
    expect(hide.parentElement).toHaveClass('lg:justify-start')
    expect(layout).toHaveClass('pointer-coarse:[--workflow-divider-width:44px]')
    await user.click(hide)
    const show = screen.getByRole('button', { name: 'Show step inspector' })
    expect(show).toHaveClass('h-20', 'w-6', 'before:bg-ink')
    expect(show.parentElement).toHaveClass('lg:justify-start')
    expect(layout).toHaveClass('lg:grid-cols-[minmax(0,var(--workflow-graph-width))_12px_minmax(0,1fr)_var(--workflow-divider-width)]')
    expect(screen.getByText('Inspector')).not.toBeVisible()
    expect(screen.queryByRole('separator', { name: 'Resize Step inspector panel' })).not.toBeInTheDocument()
    await user.click(show)
    expect(screen.getByText('Inspector')).toBeVisible()
    expect(screen.getByRole('separator', { name: 'Resize Step inspector panel' })).toBeInTheDocument()
  })

  it('keeps the editor usable when the available width shrinks', async () => {
    const user = userEvent.setup()
    localStorage.setItem('stedra.workflows.graph-width', '720')
    localStorage.setItem('stedra.workflows.inspector-width', '720')
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(976)
    renderPane()
    const graph = screen.getByRole('separator', { name: 'Resize Graph preview panel' })
    const inspector = screen.getByRole('separator', { name: 'Resize Step inspector panel' })
    expect(inspector).toHaveAttribute('aria-valuenow', '320')
    expect(graph).toHaveAttribute('aria-valuenow', '280')
    expect(graph).toHaveAttribute('aria-valuemax', '280')
    await user.click(screen.getByRole('button', { name: 'Hide step inspector' }))
    expect(graph).toHaveAttribute('aria-valuenow', '600')
    expect(graph).toHaveAttribute('aria-valuemax', '600')
  })
})
