import { useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { local } from '@/platform/storage'

const STORAGE_KEY = 'stedra.documentation.navigation-width'
const DEFAULT_NAVIGATION_WIDTH = 230
const MIN_NAVIGATION_WIDTH = 180
const MAX_NAVIGATION_WIDTH = 420
const KEYBOARD_STEP = 16

function clampNavigationWidth(width: number) {
  return Math.min(MAX_NAVIGATION_WIDTH, Math.max(MIN_NAVIGATION_WIDTH, Math.round(width)))
}

function readNavigationWidth() {
  const saved = local.get(STORAGE_KEY)
  if (saved === null || saved.trim() === '') return DEFAULT_NAVIGATION_WIDTH
  const width = Number(saved)
  return Number.isFinite(width) ? clampNavigationWidth(width) : DEFAULT_NAVIGATION_WIDTH
}

export function DocumentationSplitPane({
  navigation,
  article,
}: {
  navigation: ReactNode
  article: ReactNode
}) {
  const [navigationWidth, setNavigationWidth] = useState(readNavigationWidth)
  const drag = useRef<{ startX: number; startWidth: number } | null>(null)

  const resizeTo = (width: number) => {
    const nextWidth = clampNavigationWidth(width)
    setNavigationWidth(nextWidth)
    local.set(STORAGE_KEY, String(nextWidth))
  }

  const startDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return
    event.preventDefault()
    drag.current = { startX: event.clientX, startWidth: navigationWidth }
    event.currentTarget.setPointerCapture?.(event.pointerId)
  }

  const moveDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!drag.current) return
    resizeTo(drag.current.startWidth + event.clientX - drag.current.startX)
  }

  const stopDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    drag.current = null
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture?.(event.pointerId)
    }
  }

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      resizeTo(navigationWidth - KEYBOARD_STEP)
    } else if (event.key === 'ArrowRight') {
      event.preventDefault()
      resizeTo(navigationWidth + KEYBOARD_STEP)
    }
  }

  return (
    <div
      className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-[var(--documentation-navigation-width)_16px_minmax(0,1fr)] md:gap-0 desk:min-h-0 desk:flex-1"
      style={{ '--documentation-navigation-width': `${navigationWidth}px` } as CSSProperties}
    >
      {navigation}
      <div
        role="separator"
        aria-label="Resize documentation navigation"
        aria-orientation="vertical"
        aria-valuemin={MIN_NAVIGATION_WIDTH}
        aria-valuemax={MAX_NAVIGATION_WIDTH}
        aria-valuenow={navigationWidth}
        aria-valuetext={`${navigationWidth} pixels`}
        tabIndex={0}
        onKeyDown={handleKeyDown}
        onPointerDown={startDrag}
        onPointerMove={moveDrag}
        onPointerUp={stopDrag}
        onPointerCancel={stopDrag}
        className="group hidden cursor-col-resize touch-none items-center justify-center focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink md:flex"
      >
        <span
          aria-hidden="true"
          className="h-full w-px bg-line transition-colors group-hover:bg-ink/50 group-focus-visible:bg-ink"
        />
      </div>
      {article}
    </div>
  )
}
