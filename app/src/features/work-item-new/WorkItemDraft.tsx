import { ArrowDownIcon, PaperPlaneIcon } from '@radix-ui/react-icons'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import { useApiMutation } from '@/api/queries'
import type { DraftSourceContext, ImportSourceContext, WorkItemType } from '@/api/types'
import { GrillQuestionCard, parseGrillMessage } from '@/features/grill/GrillQuestions'
import { AttachmentPicker } from '@/features/project-new/AttachmentPicker'
import { assessAttachments, attachmentDisplayName } from '@/features/project-new/attachments'
import { Button, ErrorNote, Field, Panel, Textarea } from '@/ui'
import { MarkdownContent } from '@/ui/MarkdownContent'

export interface DraftProposal {
  title: string
  spec: string
}

interface DraftMessage {
  role: 'user' | 'assistant'
  text: string
  proposal?: DraftProposal | null
  notices?: string[]
  hidden?: boolean
}

interface DraftTurn {
  reply: string
  proposal: DraftProposal | null
  notices?: string[]
}

interface DraftRequest {
  history: DraftMessage[]
  message: string
  previous_proposal: DraftProposal | null
  attachments: File[]
  source_context?: DraftSourceContext
}

export function WorkItemDraft({
  repo,
  type,
  sourceContext,
  initialPrompt,
  onConfirmed,
  onActivityChange,
}: {
  repo: string
  type: WorkItemType
  sourceContext?: ImportSourceContext
  initialPrompt?: string
  onConfirmed: (proposal: DraftProposal | null) => void | Promise<void>
  onActivityChange: (hasActivity: boolean) => void
}) {
  const { can } = useCan()
  const access = can('work', repo)
  const turn = useApiMutation(
    (api, input: DraftRequest) => {
      const path = `/repos/${encodeURIComponent(repo)}/work-item-draft`
      if (input.attachments.length > 0) {
        const form = new FormData()
        form.append('type', type)
        form.append('history', JSON.stringify(input.history))
        form.append('message', input.message)
        if (input.previous_proposal) form.append('previous_proposal', JSON.stringify(input.previous_proposal))
        if (input.source_context) form.append('source_context', JSON.stringify(input.source_context))
        input.attachments.forEach((file) => form.append('files', file, attachmentDisplayName(file)))
        return api.postForm<DraftTurn>(`${path}/turn-with-files`, form)
      }
      return api.post<DraftTurn>(`${path}/turn`, {
        type,
        history: input.history,
        message: input.message,
        previous_proposal: input.previous_proposal,
        ...(input.source_context ? { source_context: input.source_context } : {}),
      })
    },
    { errorTitle: "Couldn't discuss this idea", silent: true },
  )
  const { mutateAsync: runTurn, isPending: turnPending } = turn
  const [messages, setMessages] = useState<DraftMessage[]>([])
  const [conversationAtLatest, setConversationAtLatest] = useState(true)
  const followingLatest = useRef(true)
  const [unreadAgentMessages, setUnreadAgentMessages] = useState(false)
  const conversationLog = useRef<HTMLDivElement>(null)
  const seenAssistantMessages = useRef(0)
  const [draft, setDraft] = useState('')
  const [attachments, setAttachments] = useState<File[]>([])
  const [proposal, setProposal] = useState<DraftProposal | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [confirmationFailed, setConfirmationFailed] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const initialPromptSent = useRef(false)
  const attachmentAssessment = assessAttachments(attachments)
  const attachmentsValid = attachments.length === 0 || attachmentAssessment.canUpload
  const hasActivity = messages.length > 0 || draft.trim().length > 0 || attachments.length > 0

  useEffect(() => onActivityChange(hasActivity), [hasActivity, onActivityChange])

  useLayoutEffect(() => {
    const log = conversationLog.current
    if (!log) return
    if (followingLatest.current) log.scrollTop = log.scrollHeight
    const atLatest = log.scrollHeight - log.scrollTop - log.clientHeight <= 24
    setConversationAtLatest(atLatest)
  }, [messages, turnPending])

  useEffect(() => {
    const assistantMessageCount = messages.filter((entry) => entry.role === 'assistant').length
    const hasNewAssistantMessage = assistantMessageCount > seenAssistantMessages.current
    seenAssistantMessages.current = assistantMessageCount
    if (hasNewAssistantMessage && !followingLatest.current) setUnreadAgentMessages(true)
  }, [messages])

  const send = useCallback(async (text: string, hideUserMessage = false): Promise<boolean> => {
    const message = text.trim()
    if (!message || turnPending || confirming || confirmationFailed || !access.allowed || !attachmentsValid) {
      return false
    }
    const previous = messages
    const history = previous.map(({ role, text }) => ({ role, text }))
    const previousProposal = [...previous].reverse().find((entry) => entry.proposal)?.proposal ?? null
    setError(null)
    setProposal(null)
    setConfirmed(false)
    setConfirmationFailed(false)
    onConfirmed(null)
    const userMessage: DraftMessage = {
      role: 'user',
      text: message,
      ...(hideUserMessage ? { hidden: true } : {}),
    }
    setMessages([...previous, userMessage])
    try {
      const result = await runTurn({
        history,
        message,
        previous_proposal: previousProposal,
        attachments,
        ...(sourceContext
          ? {
              source_context: {
                provider: sourceContext.provider,
                source_key: sourceContext.item.source_key,
                title: sourceContext.item.title,
                type: sourceContext.item.type,
                spec: sourceContext.item.spec,
              },
            }
          : {}),
      })
      setMessages([
        ...previous,
        userMessage,
        {
          role: 'assistant',
          text: result.reply,
          proposal: result.proposal,
          notices: result.notices ?? [],
        },
      ])
      setProposal(result.proposal)
      if (text === draft) setDraft('')
      return true
    } catch (reason) {
      setMessages(previous)
      setError(errorMessage(reason))
      return false
    }
  }, [
    access.allowed,
    attachments,
    attachmentsValid,
    confirming,
    confirmationFailed,
    draft,
    messages,
    onConfirmed,
    sourceContext,
    runTurn,
    turnPending,
  ])

  useEffect(() => {
    if (!initialPrompt || initialPromptSent.current) return
    initialPromptSent.current = true
    void send(initialPrompt, true)
  }, [initialPrompt, send])

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void send(draft)
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-3 lg:col-start-1">
      <Panel
        title={`${sourceContext ? 'Clarify' : 'Describe'} your ${type}`}
        bodyClassName="flex flex-col gap-4"
      >
        <p className="text-sm text-muted">
          {sourceContext
            ? `Clarify upstream issue ${sourceContext.item.source_key}. Its source specification remains visible above the chat.`
            : "Start with a rough idea. We'll ask a few useful questions before proposing a work item."}{' '}
          This conversation is lost when you leave this page.
        </p>
        <div className="relative">
          <div
            ref={conversationLog}
            role="log"
            aria-label="Work item conversation"
            aria-live="polite"
            tabIndex={0}
            onScroll={() => {
              const log = conversationLog.current
              if (!log) return
              const atLatest = log.scrollHeight - log.scrollTop - log.clientHeight <= 24
              followingLatest.current = atLatest
              setConversationAtLatest(atLatest)
              if (atLatest) setUnreadAgentMessages(false)
            }}
            className="flex max-h-[45vh] min-h-32 flex-col gap-3 overflow-y-auto rounded-sm border border-line p-3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ink"
          >
            {messages.length === 0 && (
              <p className="text-sm text-muted">
                {sourceContext
                  ? `Clarify the expected outcome for ${sourceContext.item.source_key}.`
                  : type === 'feature'
                    ? 'What would you like to build?'
                    : 'What problem would you like to fix?'}
              </p>
            )}
            {messages.map((entry, index) => {
              if (entry.hidden) return null
              const parts = entry.role === 'assistant' ? parseGrillMessage(entry.text).parts : []
              return (
                <div
                  key={index}
                  className={`flex max-w-[85%] flex-col gap-2 ${entry.role === 'user' ? 'self-end' : 'self-start'}`}
                >
                  <span className="font-mono text-xs font-semibold text-muted">
                    {entry.role === 'user' ? 'You' : 'Assistant'}
                  </span>
                  {entry.role === 'user' ? (
                    <div className="rounded-sm bg-neutral-tint px-3 py-2 text-sm whitespace-pre-wrap">{entry.text}</div>
                  ) : (
                    <>
                      {entry.notices?.map((notice, noticeIndex) => (
                        <p
                          key={`notice-${noticeIndex}`}
                          role="status"
                          className="rounded-sm border border-attention-ink/30 bg-attention-tint px-3 py-2 text-sm text-attention-ink"
                        >
                          Fallback notice: {notice}
                        </p>
                      ))}
                      {parts.map((part, partIndex) =>
                        part.kind === 'text' ? (
                          <MarkdownContent key={partIndex} text={part.text} className="text-sm" />
                        ) : (
                          <GrillQuestionCard
                            key={partIndex}
                            question={part.question}
                            disabled={
                              turn.isPending ||
                              confirming ||
                              confirmationFailed ||
                              index !== messages.length - 1 ||
                              confirmed ||
                              !attachmentsValid
                            }
                            onAnswer={(question, answer) => send(`Question: ${question}\nAnswer: ${answer}`)}
                          />
                        ),
                      )}
                    </>
                  )}
                </div>
              )
            })}
            {turn.isPending && <p role="status" className="text-sm text-muted">Thinking about your idea...</p>}
          </div>
          {!conversationAtLatest && (
            <>
              {unreadAgentMessages && (
                <span role="status" className="sr-only">
                  New messages
                </span>
              )}
              <Button
                className="absolute bottom-3 left-1/2 z-10 -translate-x-1/2"
                size="sm"
                variant="primary"
                onClick={() => {
                  const log = conversationLog.current
                  if (!log) return
                  log.scrollTop = log.scrollHeight
                  followingLatest.current = true
                  setConversationAtLatest(true)
                  setUnreadAgentMessages(false)
                }}
              >
                <ArrowDownIcon aria-hidden />
                Jump to latest
                {unreadAgentMessages && (
                  <span
                    aria-hidden="true"
                    className="rounded-control bg-attention-ink px-1.5 py-0.5 text-caption text-inverse"
                  >
                    New messages
                  </span>
                )}
              </Button>
            </>
          )}
        </div>
        {error && <ErrorNote>{error}</ErrorNote>}
        <Field label="Message" hint="Enter to send; Shift+Enter for a new line.">
          <Textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKeyDown}
            placeholder={
              sourceContext
                ? `Clarify ${sourceContext.item.source_key}...`
                : type === 'feature'
                  ? 'I want users to be able to...'
                  : 'Something goes wrong when...'
            }
            rows={3}
            disabled={!access.allowed || turn.isPending || confirming || confirmationFailed}
          />
        </Field>
        <AttachmentPicker
          files={attachments}
          onChange={setAttachments}
          disabled={!access.allowed || turn.isPending || confirming || confirmationFailed}
        />
        <p className="text-xs text-muted">
          Selected files stay available for follow-up turns until removed or you leave this page.
        </p>
        <Button
          type="button"
          className="self-end"
          variant="secondary"
          disabled={
            !access.allowed ||
            !draft.trim() ||
            turn.isPending ||
            confirming ||
            confirmationFailed ||
            !attachmentsValid
          }
          loading={turn.isPending}
          onClick={() => void send(draft)}
        >
          <PaperPlaneIcon aria-hidden />
          Send
        </Button>
      </Panel>
      {proposal && (
        <Panel title="Proposed work item" bodyClassName="flex flex-col gap-3">
          <h2 className="text-base font-semibold">{proposal.title}</h2>
          <MarkdownContent text={proposal.spec} />
          {confirmed ? (
            <p role="status" className="text-sm text-positive-ink">Confirmed. Choose how to add this work item.</p>
          ) : (
            <Button
              type="button"
              className="self-start"
              variant="secondary"
              disabled={turn.isPending || confirming || !access.allowed}
              loading={confirming}
              onClick={() => {
                setError(null)
                setConfirmationFailed(false)
                setConfirming(true)
                void Promise.resolve(onConfirmed(proposal))
                  .then(() => setConfirmed(true))
                  .catch((reason: unknown) => {
                    setError(errorMessage(reason))
                    setConfirmationFailed(true)
                  })
                  .finally(() => setConfirming(false))
              }}
            >
              {confirmationFailed ? 'Retry import' : 'Confirm title and specification'}
            </Button>
          )}
        </Panel>
      )}
    </div>
  )
}
