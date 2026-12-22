import { useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { local } from '@/platform/storage'
import { cn } from '@/lib/cn'

const DEFAULT_PIPELINE_WIDTH = 420
const MIN_PIPELINE_WIDTH = 300
const MAX_PIPELINE_WIDTH = 520
const DEFAULT_CONTEXT_WIDTH = 360
const MIN_CONTEXT_WIDTH = 300
const MAX_CONTEXT_WIDTH = 720
const KEYBOARD_STEP = 16

function clampPipelineWidth(width: number) {
  return Math.min(MAX_PIPELINE_WIDTH, Math.max(MIN_PIPELINE_WIDTH, Math.round(width)))
}

function clampContextWidth(width: number) {
  return Math.min(MAX_CONTEXT_WIDTH, Math.max(MIN_CONTEXT_WIDTH, Math.round(width)))
}

function readWidth(key: string, defaultWidth: number, clamp: (width: number) => number) {
  const saved = local.get(key)
  if (saved === null || saved.trim() === '') return defaultWidth
  const width = Number(saved)
  return Number.isFinite(width) ? clamp(width) : defaultWidth
}

export function ExecutionSplitPane({
  repo,
  pipeline,
  content,
  context,
  contextVisible,
  contextToggle,
}: {
  repo: string
  pipeline: ReactNode
  content: ReactNode
  context: ReactNode
  contextVisible: boolean
  contextToggle: ReactNode
}) {
  const pipelineStorageKey = `stedra.execution.pipeline-width.${repo}`
  const contextStorageKey = `stedra.execution.context-width.${repo}`
  const [pipelineWidth, setPipelineWidth] = useState(() =>
    readWidth(pipelineStorageKey, DEFAULT_PIPELINE_WIDTH, clampPipelineWidth),
  )
  const [contextWidth, setContextWidth] = useState(() =>
    readWidth(contextStorageKey, DEFAULT_CONTEXT_WIDTH, clampContextWidth),
  )
  const pipelineDrag = useRef<{ startX: number; startWidth: number } | null>(null)
  const contextDrag = useRef<{ startX: number; startWidth: number } | null>(null)

  const resizePipelineTo = (width: number) => {
    const nextWidth = clampPipelineWidth(width)
    setPipelineWidth(nextWidth)
    local.set(pipelineStorageKey, String(nextWidth))
  }

  const resizeContextTo = (width: number) => {
    const nextWidth = clampContextWidth(width)
    setContextWidth(nextWidth)
    local.set(contextStorageKey, String(nextWidth))
  }

  const startDrag = (
    event: ReactPointerEvent<HTMLDivElement>,
    drag: typeof pipelineDrag,
    width: number,
  ) => {
    if (event.button !== 0) return
    event.preventDefault()
    drag.current = { startX: event.clientX, startWidth: width }
    event.currentTarget.setPointerCapture?.(event.pointerId)
  }

  const movePipelineDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!pipelineDrag.current) return
    resizePipelineTo(pipelineDrag.current.startWidth + event.clientX - pipelineDrag.current.startX)
  }

  const moveContextDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!contextDrag.current) return
    resizeContextTo(contextDrag.current.startWidth + contextDrag.current.startX - event.clientX)
  }

  const stopDrag = (event: ReactPointerEvent<HTMLDivElement>, drag: typeof pipelineDrag) => {
    drag.current = null
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture?.(event.pointerId)
    }
  }

  const handlePipelineKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      resizePipelineTo(pipelineWidth - KEYBOARD_STEP)
    } else if (event.key === 'ArrowRight') {
      event.preventDefault()
      resizePipelineTo(pipelineWidth + KEYBOARD_STEP)
    }
  }

  const handleContextKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      resizeContextTo(contextWidth + KEYBOARD_STEP)
    } else if (event.key === 'ArrowRight') {
      event.preventDefault()
      resizeContextTo(contextWidth - KEYBOARD_STEP)
    }
  }

  const separatorClassName =
    'group hidden cursor-col-resize touch-none items-center justify-center focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink 2xl:flex'

  return (
    <div
      className={cn(
        'grid min-w-0 gap-5 [--execution-divider-width:24px] pointer-coarse:[--execution-divider-width:44px] lg:grid-cols-[minmax(300px,380px)_minmax(0,1fr)] 2xl:desk:min-h-0 2xl:desk:flex-1 2xl:desk:grid-rows-[minmax(0,1fr)] 2xl:gap-0',
        contextVisible
          ? '2xl:grid-cols-[var(--execution-pipeline-width)_12px_minmax(0,1fr)_var(--execution-divider-width)_var(--execution-context-width)]'
          : '2xl:grid-cols-[var(--execution-pipeline-width)_12px_minmax(0,1fr)_var(--execution-divider-width)]',
      )}
      style={{
        '--execution-pipeline-width': `${pipelineWidth}px`,
        '--execution-context-width': `${contextWidth}px`,
      } as CSSProperties}
    >
      {pipeline}
      <div
        role="separator"
        aria-label="Resize Pipeline panel"
        aria-orientation="vertical"
        aria-valuemin={MIN_PIPELINE_WIDTH}
        aria-valuemax={MAX_PIPELINE_WIDTH}
        aria-valuenow={pipelineWidth}
        aria-valuetext={`${pipelineWidth} pixels`}
        tabIndex={0}
        onKeyDown={handlePipelineKeyDown}
        onPointerDown={(event) => startDrag(event, pipelineDrag, pipelineWidth)}
        onPointerMove={movePipelineDrag}
        onPointerUp={(event) => stopDrag(event, pipelineDrag)}
        onPointerCancel={(event) => stopDrag(event, pipelineDrag)}
        className={separatorClassName}
      >
        <span
          aria-hidden="true"
          className="h-full w-px bg-line transition-colors group-hover:bg-ink/50 group-focus-visible:bg-ink"
        />
      </div>
      {content}
      <div className="flex justify-end lg:col-span-2 2xl:col-span-1 2xl:min-h-0 2xl:flex-col 2xl:items-center 2xl:justify-start">
        {contextToggle}
        {contextVisible && (
          <div
            role="separator"
            aria-label="Resize Work item context panel"
            aria-orientation="vertical"
            aria-valuemin={MIN_CONTEXT_WIDTH}
            aria-valuemax={MAX_CONTEXT_WIDTH}
            aria-valuenow={contextWidth}
            aria-valuetext={`${contextWidth} pixels`}
            tabIndex={0}
            onKeyDown={handleContextKeyDown}
            onPointerDown={(event) => startDrag(event, contextDrag, contextWidth)}
            onPointerMove={moveContextDrag}
            onPointerUp={(event) => stopDrag(event, contextDrag)}
            onPointerCancel={(event) => stopDrag(event, contextDrag)}
            className={cn(separatorClassName, '2xl:w-full 2xl:flex-1')}
          >
            <span
              aria-hidden="true"
              className="h-full w-px bg-line transition-colors group-hover:bg-ink/50 group-focus-visible:bg-ink"
            />
          </div>
        )}
      </div>
      {context}
    </div>
  )
}
