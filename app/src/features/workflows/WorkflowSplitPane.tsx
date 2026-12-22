import { useEffect, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from 'react'
import { cn } from '@/lib/cn'
import { local } from '@/platform/storage'
import { RailToggle } from '@/ui'

const GRAPH_KEY = 'stedra.workflows.graph-width'
const INSPECTOR_KEY = 'stedra.workflows.inspector-width'
const MIN_GRAPH = 280
const MAX_GRAPH = 720
const MIN_INSPECTOR = 280
const MAX_INSPECTOR = 720
const MIN_EDITOR = 320
const DIVIDER_WIDTH = 44
const STEP = 16

function width(key: string, initial: number, min: number, max: number) {
  const saved = local.get(key)
  const parsed = Number(saved)
  return saved && Number.isFinite(parsed) ? Math.min(max, Math.max(min, Math.round(parsed))) : initial
}

function Divider({
  label,
  value,
  min,
  max,
  direction,
  onResize,
}: {
  label: string
  value: number
  min: number
  max: number
  direction: 1 | -1
  onResize: (next: number) => void
}) {
  const drag = useRef<{ x: number; width: number } | null>(null)
  const stop = (event: PointerEvent<HTMLDivElement>) => {
    drag.current = null
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) event.currentTarget.releasePointerCapture?.(event.pointerId)
  }
  return (
    <div
      role="separator"
      aria-label={label}
      aria-orientation="vertical"
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-valuetext={`${value} pixels`}
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
        event.preventDefault()
        onResize(value + (event.key === 'ArrowRight' ? STEP : -STEP) * direction)
      }}
      onPointerDown={(event) => {
        if (event.button !== 0) return
        event.preventDefault()
        drag.current = { x: event.clientX, width: value }
        event.currentTarget.setPointerCapture?.(event.pointerId)
      }}
      onPointerMove={(event) => {
        if (drag.current) onResize(drag.current.width + (event.clientX - drag.current.x) * direction)
      }}
      onPointerUp={stop}
      onPointerCancel={stop}
      className="group hidden cursor-col-resize touch-none items-center justify-center focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink lg:flex lg:w-full lg:flex-1"
    >
      <span aria-hidden="true" className="h-full w-px bg-line transition-colors group-hover:bg-ink/50 group-focus-visible:bg-ink" />
    </div>
  )
}

export function WorkflowSplitPane({
  mode,
  graph,
  editor,
  inspector,
}: {
  mode: 'split' | 'yaml'
  graph: ReactNode
  editor: ReactNode
  inspector: ReactNode
}) {
  const [graphWidth, setGraphWidth] = useState(() => width(GRAPH_KEY, 300, MIN_GRAPH, MAX_GRAPH))
  const [inspectorWidth, setInspectorWidth] = useState(() => width(INSPECTOR_KEY, 300, MIN_INSPECTOR, MAX_INSPECTOR))
  const [visible, setVisible] = useState(true)
  const container = useRef<HTMLDivElement>(null)
  const [available, setAvailable] = useState<number | null>(null)
  useEffect(() => {
    const measure = () => setAvailable(container.current?.clientWidth || null)
    measure()
    if (typeof ResizeObserver !== 'undefined') {
      const observer = new ResizeObserver(measure)
      if (container.current) observer.observe(container.current)
      return () => observer.disconnect()
    }
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [])
  const split = mode === 'split'
  const inspectorMax = Math.min(MAX_INSPECTOR, available === null
    ? MAX_INSPECTOR
    : available - MIN_EDITOR - (split ? MIN_GRAPH + 12 : 0) - DIVIDER_WIDTH)
  const shownInspectorWidth = Math.min(inspectorWidth, Math.max(MIN_INSPECTOR, inspectorMax))
  const graphMax = Math.min(MAX_GRAPH, available === null
    ? MAX_GRAPH
    : available - MIN_EDITOR - (visible ? shownInspectorWidth : 0) - 12 - DIVIDER_WIDTH)
  const shownGraphWidth = Math.min(graphWidth, Math.max(MIN_GRAPH, graphMax))
  const resizeGraph = (next: number) => {
    const clamped = Math.min(Math.max(MIN_GRAPH, graphMax), Math.max(MIN_GRAPH, Math.round(next)))
    setGraphWidth(clamped)
    local.set(GRAPH_KEY, String(clamped))
  }
  const resizeInspector = (next: number) => {
    const clamped = Math.min(Math.max(MIN_INSPECTOR, inspectorMax), Math.max(MIN_INSPECTOR, Math.round(next)))
    setInspectorWidth(clamped)
    local.set(INSPECTOR_KEY, String(clamped))
  }
  return (
    <div
      ref={container}
      className={cn(
        'grid min-w-0 items-start gap-4 [--workflow-divider-width:24px] pointer-coarse:[--workflow-divider-width:44px] lg:gap-0 lg:desk:min-h-0 lg:desk:flex-1 lg:desk:items-stretch lg:desk:grid-rows-[minmax(0,1fr)]',
        split && visible && 'lg:grid-cols-[minmax(0,var(--workflow-graph-width))_12px_minmax(0,1fr)_var(--workflow-divider-width)_minmax(0,var(--workflow-inspector-width))]',
        split && !visible && 'lg:grid-cols-[minmax(0,var(--workflow-graph-width))_12px_minmax(0,1fr)_var(--workflow-divider-width)]',
        !split && visible && 'lg:grid-cols-[minmax(0,1fr)_var(--workflow-divider-width)_minmax(0,var(--workflow-inspector-width))]',
        !split && !visible && 'lg:grid-cols-[minmax(0,1fr)_var(--workflow-divider-width)]',
      )}
      style={{
        '--workflow-graph-width': `${shownGraphWidth}px`,
        '--workflow-inspector-width': `${shownInspectorWidth}px`,
      } as CSSProperties}
    >
      {split && graph}
      {split && <Divider label="Resize Graph preview panel" value={shownGraphWidth} min={MIN_GRAPH} max={Math.max(MIN_GRAPH, graphMax)} direction={1} onResize={resizeGraph} />}
      {editor}
      <div className="flex justify-end lg:min-h-0 lg:flex-col lg:items-center lg:justify-start">
        <RailToggle
          visible={visible}
          label="step inspector"
          controls="workflow-inspector"
          onToggle={() => setVisible((previous) => !previous)}
        />
        {visible && <Divider label="Resize Step inspector panel" value={shownInspectorWidth} min={MIN_INSPECTOR} max={Math.max(MIN_INSPECTOR, inspectorMax)} direction={-1} onResize={resizeInspector} />}
      </div>
      <div
        id="workflow-inspector"
        hidden={!visible}
        className={cn('min-w-0 flex-col gap-4 lg:min-h-0 lg:overflow-y-auto', visible ? 'flex' : 'hidden')}
      >
        {inspector}
      </div>
    </div>
  )
}
