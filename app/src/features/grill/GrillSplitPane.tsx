import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { local } from '@/platform/storage'
import { useIsMobile } from '@/shell/useIsMobile'

const DEFAULT_DOCUMENTS_WIDTH = 260
const MIN_DOCUMENTS_WIDTH = 220
const MAX_DOCUMENTS_WIDTH = 420
const DEFAULT_QUESTIONS_WIDTH = 220
const MIN_QUESTIONS_WIDTH = 180
const MAX_QUESTIONS_WIDTH = 420
const KEYBOARD_STEP = 16

function clampDocumentsWidth(width: number) {
  return Math.min(MAX_DOCUMENTS_WIDTH, Math.max(MIN_DOCUMENTS_WIDTH, Math.round(width)))
}

function clampQuestionsWidth(width: number) {
  return Math.min(MAX_QUESTIONS_WIDTH, Math.max(MIN_QUESTIONS_WIDTH, Math.round(width)))
}

function readDocumentsWidth(key: string) {
  const saved = local.get(key)
  if (saved === null || saved.trim() === '') return DEFAULT_DOCUMENTS_WIDTH
  const width = Number(saved)
  return Number.isFinite(width) ? clampDocumentsWidth(width) : DEFAULT_DOCUMENTS_WIDTH
}

function readQuestionsWidth(key: string) {
  const saved = local.get(key)
  if (saved === null || saved.trim() === '') return DEFAULT_QUESTIONS_WIDTH
  const width = Number(saved)
  return Number.isFinite(width) ? clampQuestionsWidth(width) : DEFAULT_QUESTIONS_WIDTH
}

export function GrillSplitPane({
  repo,
  conversation,
  documents,
  questions,
  mobileDocumentsOpen,
  onMobileDocumentsOpenChange,
}: {
  repo: string
  conversation: ReactNode
  documents: ReactNode
  questions?: ReactNode
  mobileDocumentsOpen: boolean
  onMobileDocumentsOpenChange: (open: boolean) => void
}) {
  const mobile = useIsMobile()
  const storageKey = `stedra.grill.documents-width.${repo}`
  const questionsStorageKey = `stedra.grill.questions-width.${repo}`
  const [documentsWidth, setDocumentsWidth] = useState(() => readDocumentsWidth(storageKey))
  const [questionsWidth, setQuestionsWidth] = useState(() => readQuestionsWidth(questionsStorageKey))
  const documentsDrag = useRef<{ startX: number; startWidth: number } | null>(null)
  const questionsDrag = useRef<{ startX: number; startWidth: number } | null>(null)
  const documentsDisclosure = useRef<HTMLDetailsElement>(null)

  useEffect(() => {
    if (mobile && mobileDocumentsOpen) {
      documentsDisclosure.current?.scrollIntoView?.({ block: 'nearest' })
    }
  }, [mobile, mobileDocumentsOpen])

  const resizeTo = (width: number) => {
    const nextWidth = clampDocumentsWidth(width)
    setDocumentsWidth(nextWidth)
    local.set(storageKey, String(nextWidth))
  }

  const resizeQuestionsTo = (width: number) => {
    const nextWidth = clampQuestionsWidth(width)
    setQuestionsWidth(nextWidth)
    local.set(questionsStorageKey, String(nextWidth))
  }

  const startDocumentsDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return
    event.preventDefault()
    documentsDrag.current = { startX: event.clientX, startWidth: documentsWidth }
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  const moveDocumentsDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!documentsDrag.current) return
    resizeTo(documentsDrag.current.startWidth + documentsDrag.current.startX - event.clientX)
  }

  const startQuestionsDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return
    event.preventDefault()
    questionsDrag.current = { startX: event.clientX, startWidth: questionsWidth }
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  const moveQuestionsDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!questionsDrag.current) return
    resizeQuestionsTo(questionsDrag.current.startWidth + event.clientX - questionsDrag.current.startX)
  }

  const stopDrag = (event: ReactPointerEvent<HTMLDivElement>, drag: typeof documentsDrag) => {
    drag.current = null
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
  }

  const handleDocumentsKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      resizeTo(documentsWidth - KEYBOARD_STEP)
    } else if (event.key === 'ArrowRight') {
      event.preventDefault()
      resizeTo(documentsWidth + KEYBOARD_STEP)
    }
  }

  const handleQuestionsKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      resizeQuestionsTo(questionsWidth - KEYBOARD_STEP)
    } else if (event.key === 'ArrowRight') {
      event.preventDefault()
      resizeQuestionsTo(questionsWidth + KEYBOARD_STEP)
    }
  }

  return (
    <div
      className={`grid min-w-0 grid-cols-1 gap-4 ${mobile
        ? questions
          ? 'min-h-0 flex-1 grid-rows-[auto_minmax(0,1fr)_auto] gap-3'
          : 'min-h-0 flex-1 grid-rows-[minmax(0,1fr)_auto] gap-3'
        : ''} desk:min-h-0 desk:flex-1 desk:gap-0 desk:grid-rows-1 ${
        questions
          ? 'desk:grid-cols-[var(--foundation-questions-width)_12px_minmax(0,1fr)_12px_var(--foundation-documents-width)]'
          : 'desk:grid-cols-[minmax(0,1fr)_12px_var(--foundation-documents-width)]'
      }`}
      style={{
        '--foundation-documents-width': `${documentsWidth}px`,
        '--foundation-questions-width': `${questionsWidth}px`,
      } as CSSProperties}
    >
      {questions && (
        <div className="min-w-0 overflow-y-auto rounded-sm border border-line bg-paper desk:min-h-0 desk:rounded-r-none">
          <details className="desk:hidden">
            <summary className="cursor-pointer p-3 font-mono text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
              Questions
            </summary>
            {questions}
          </details>
          <div className="hidden desk:block">{questions}</div>
        </div>
      )}
      {questions && (
        <div
          role="separator"
          aria-label="Resize Questions panel"
          aria-orientation="vertical"
          aria-valuemin={MIN_QUESTIONS_WIDTH}
          aria-valuemax={MAX_QUESTIONS_WIDTH}
          aria-valuenow={questionsWidth}
          aria-valuetext={`${questionsWidth} pixels`}
          tabIndex={0}
          onKeyDown={handleQuestionsKeyDown}
          onPointerDown={startQuestionsDrag}
          onPointerMove={moveQuestionsDrag}
          onPointerUp={(event) => stopDrag(event, questionsDrag)}
          onPointerCancel={(event) => stopDrag(event, questionsDrag)}
          className="group hidden cursor-col-resize touch-none items-center justify-center focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink desk:flex"
        >
          <span
            aria-hidden="true"
            className="h-full w-px bg-line transition-colors group-hover:bg-ink/50 group-focus-visible:bg-ink"
          />
        </div>
      )}
      <div className="flex min-h-0 min-w-0 flex-col desk:min-h-0">{conversation}</div>
      <div
        role="separator"
        aria-label="Resize Documents panel"
        aria-orientation="vertical"
        aria-valuemin={MIN_DOCUMENTS_WIDTH}
        aria-valuemax={MAX_DOCUMENTS_WIDTH}
        aria-valuenow={documentsWidth}
        aria-valuetext={`${documentsWidth} pixels`}
        tabIndex={0}
        onKeyDown={handleDocumentsKeyDown}
        onPointerDown={startDocumentsDrag}
        onPointerMove={moveDocumentsDrag}
        onPointerUp={(event) => stopDrag(event, documentsDrag)}
        onPointerCancel={(event) => stopDrag(event, documentsDrag)}
        className="group hidden cursor-col-resize touch-none items-center justify-center focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink desk:flex"
      >
        <span
          aria-hidden="true"
          className="h-full w-px bg-line transition-colors group-hover:bg-ink/50 group-focus-visible:bg-ink"
        />
      </div>
      <div className="min-w-0 desk:flex desk:min-h-0 desk:flex-col">
        {mobile ? (
          <details
            ref={documentsDisclosure}
            open={mobileDocumentsOpen}
            onToggle={(event) => {
              if (event.currentTarget.open !== mobileDocumentsOpen) {
                onMobileDocumentsOpenChange(event.currentTarget.open)
              }
            }}
            className="rounded-sm border border-line bg-paper"
          >
            <summary className="cursor-pointer p-3 font-mono text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
              Intention &amp; Foundation documents
            </summary>
            <div className="max-h-[50dvh] overflow-y-auto p-2">{documents}</div>
          </details>
        ) : (
          <div className="flex min-w-0 flex-col desk:min-h-0 desk:flex-1">{documents}</div>
        )}
      </div>
    </div>
  )
}
