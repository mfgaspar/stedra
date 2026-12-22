import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import { ExecutionSplitPane } from '../ExecutionSplitPane'

const pipelineKey = 'stedra.execution.pipeline-width.billing-engine-v2'
const contextKey = 'stedra.execution.context-width.billing-engine-v2'

function renderPane(repo = 'billing-engine-v2') {
  return render(
    <ExecutionSplitPane
      repo={repo}
      pipeline={<div>Pipeline content</div>}
      content={<div>Main content</div>}
      context={<div>Work item context</div>}
      contextToggle={<button>Toggle context</button>}
      contextVisible
    />,
  )
}

afterEach(() => localStorage.clear())

describe('ExecutionSplitPane', () => {
  it('renders accessible vertical separators with the specified bounds and defaults', () => {
    renderPane()

    const pipeline = screen.getByRole('separator', { name: 'Resize Pipeline panel' })
    const context = screen.getByRole('separator', { name: 'Resize Work item context panel' })

    expect(pipeline).toHaveAttribute('aria-orientation', 'vertical')
    expect(pipeline).toHaveAttribute('aria-valuemin', '300')
    expect(pipeline).toHaveAttribute('aria-valuemax', '520')
    expect(pipeline).toHaveAttribute('aria-valuenow', '420')
    expect(context).toHaveAttribute('aria-orientation', 'vertical')
    expect(context).toHaveAttribute('aria-valuemin', '300')
    expect(context).toHaveAttribute('aria-valuemax', '720')
    expect(context).toHaveAttribute('aria-valuenow', '360')
    expect(pipeline).toHaveClass('hidden', '2xl:flex')
    expect(context).toHaveClass('hidden', '2xl:flex')
  })

  it('resizes both panels by pointer and keyboard and persists their widths per repo', async () => {
    const user = userEvent.setup()
    const firstRender = renderPane()

    const pipeline = screen.getByRole('separator', { name: 'Resize Pipeline panel' })
    const context = screen.getByRole('separator', { name: 'Resize Work item context panel' })

    pipeline.focus()
    await user.keyboard('{ArrowRight}')
    expect(pipeline).toHaveAttribute('aria-valuenow', '436')

    fireEvent.pointerDown(pipeline, { button: 0, clientX: 100, pointerId: 1 })
    fireEvent.pointerMove(pipeline, { clientX: 132, pointerId: 1 })
    fireEvent.pointerUp(pipeline, { pointerId: 1 })
    expect(pipeline).toHaveAttribute('aria-valuenow', '468')
    expect(localStorage.getItem(pipelineKey)).toBe('468')

    context.focus()
    await user.keyboard('{ArrowLeft}')
    expect(context).toHaveAttribute('aria-valuenow', '376')

    fireEvent.pointerDown(context, { button: 0, clientX: 500, pointerId: 2 })
    fireEvent.pointerMove(context, { clientX: 220, pointerId: 2 })
    fireEvent.pointerUp(context, { pointerId: 2 })
    expect(context).toHaveAttribute('aria-valuenow', '656')
    expect(localStorage.getItem(contextKey)).toBe('656')

    firstRender.unmount()
    const otherRepoRender = renderPane('other-repo')
    expect(screen.getByRole('separator', { name: 'Resize Pipeline panel' })).toHaveAttribute('aria-valuenow', '420')
    expect(screen.getByRole('separator', { name: 'Resize Work item context panel' })).toHaveAttribute('aria-valuenow', '360')
    otherRepoRender.unmount()

    renderPane()
    expect(screen.getByRole('separator', { name: 'Resize Pipeline panel' })).toHaveAttribute('aria-valuenow', '468')
    expect(screen.getByRole('separator', { name: 'Resize Work item context panel' })).toHaveAttribute('aria-valuenow', '656')
  })

  it('uses defaults for invalid saved widths and clamps out-of-range values', () => {
    localStorage.setItem(pipelineKey, 'not-a-width')
    localStorage.setItem(contextKey, '999')
    const firstRender = renderPane()
    expect(screen.getByRole('separator', { name: 'Resize Pipeline panel' })).toHaveAttribute('aria-valuenow', '420')
    expect(screen.getByRole('separator', { name: 'Resize Work item context panel' })).toHaveAttribute('aria-valuenow', '720')
    firstRender.unmount()

    localStorage.setItem(pipelineKey, '-1')
    localStorage.setItem(contextKey, '-1')
    renderPane()
    expect(screen.getByRole('separator', { name: 'Resize Pipeline panel' })).toHaveAttribute('aria-valuenow', '300')
    expect(screen.getByRole('separator', { name: 'Resize Work item context panel' })).toHaveAttribute('aria-valuenow', '300')
  })

  it('clamps pointer and keyboard resizing at both bounds', async () => {
    const user = userEvent.setup()
    renderPane()

    const pipeline = screen.getByRole('separator', { name: 'Resize Pipeline panel' })
    const context = screen.getByRole('separator', { name: 'Resize Work item context panel' })

    pipeline.focus()
    for (let step = 0; step < 20; step++) await user.keyboard('{ArrowLeft}')
    expect(pipeline).toHaveAttribute('aria-valuenow', '300')
    for (let step = 0; step < 20; step++) await user.keyboard('{ArrowRight}')
    expect(pipeline).toHaveAttribute('aria-valuenow', '520')

    context.focus()
    for (let step = 0; step < 30; step++) await user.keyboard('{ArrowLeft}')
    expect(context).toHaveAttribute('aria-valuenow', '720')
    for (let step = 0; step < 30; step++) await user.keyboard('{ArrowRight}')
    expect(context).toHaveAttribute('aria-valuenow', '300')
  })
})
