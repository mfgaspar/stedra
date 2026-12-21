import { PaperPlaneIcon } from '@radix-ui/react-icons'
import { useEffect, useState, type KeyboardEvent } from 'react'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import { useApiMutation } from '@/api/queries'
import type { WorkItemType } from '@/api/types'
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
}

interface DraftTurn {
  reply: string
  proposal: DraftProposal | null
}

interface DraftRequest {
  history: DraftMessage[]
  message: string
  previous_proposal: DraftProposal | null
  attachments: File[]
}

export function WorkItemDraft({
  repo,
  type,
  onConfirmed,
  onActivityChange,
}: {
  repo: string
  type: WorkItemType
  onConfirmed: (proposal: DraftProposal | null) => void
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
        input.attachments.forEach((file) => form.append('files', file, attachmentDisplayName(file)))
        return api.postForm<DraftTurn>(`${path}/turn-with-files`, form)
      }
      return api.post<DraftTurn>(`${path}/turn`, {
        type,
        history: input.history,
        message: input.message,
        previous_proposal: input.previous_proposal,
      })
    },
    { errorTitle: "Couldn't discuss this idea", silent: true },
  )
  const [messages, setMessages] = useState<DraftMessage[]>([])
  const [draft, setDraft] = useState('')
  const [attachments, setAttachments] = useState<File[]>([])
  const [proposal, setProposal] = useState<DraftProposal | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const attachmentAssessment = assessAttachments(attachments)
  const attachmentsValid = attachments.length === 0 || attachmentAssessment.canUpload
  const hasActivity = messages.length > 0 || draft.trim().length > 0 || attachments.length > 0

  useEffect(() => onActivityChange(hasActivity), [hasActivity, onActivityChange])

  const send = async (text: string): Promise<boolean> => {
    const message = text.trim()
    if (!message || turn.isPending || !access.allowed || !attachmentsValid) return false
    const previous = messages
    const history = previous.map(({ role, text }) => ({ role, text }))
    const previousProposal = [...previous].reverse().find((entry) => entry.proposal)?.proposal ?? null
    setError(null)
    setProposal(null)
    setConfirmed(false)
    onConfirmed(null)
    setMessages([...previous, { role: 'user', text: message }])
    try {
      const result = await turn.mutateAsync({
        history,
        message,
        previous_proposal: previousProposal,
        attachments,
      })
      setMessages([
        ...previous,
        { role: 'user', text: message },
        { role: 'assistant', text: result.reply, proposal: result.proposal },
      ])
      setProposal(result.proposal)
      if (text === draft) setDraft('')
      return true
    } catch (reason) {
      setMessages(previous)
      setError(errorMessage(reason))
      return false
    }
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void send(draft)
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-3 lg:col-start-1">
      <Panel title={`Describe your ${type}`} bodyClassName="flex flex-col gap-4">
        <p className="text-sm text-muted">
          Start with a rough idea. We&apos;ll ask a few useful questions before proposing a work item.
          This conversation is lost when you leave this page.
        </p>
        <div
          role="log"
          aria-label="Work item conversation"
          aria-live="polite"
          className="flex max-h-[45vh] min-h-32 flex-col gap-3 overflow-y-auto rounded-sm border border-line p-3"
        >
          {messages.length === 0 && (
            <p className="text-sm text-muted">
              {type === 'feature' ? 'What would you like to build?' : 'What problem would you like to fix?'}
            </p>
          )}
          {messages.map((entry, index) => {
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
                  parts.map((part, partIndex) =>
                    part.kind === 'text' ? (
                      <MarkdownContent key={partIndex} text={part.text} className="text-sm" />
                    ) : (
                      <GrillQuestionCard
                        key={partIndex}
                        question={part.question}
                        disabled={
                          turn.isPending || index !== messages.length - 1 || confirmed || !attachmentsValid
                        }
                        onAnswer={(question, answer) => send(`Question: ${question}\nAnswer: ${answer}`)}
                      />
                    ),
                  )
                )}
              </div>
            )
          })}
          {turn.isPending && <p role="status" className="text-sm text-muted">Thinking about your idea...</p>}
        </div>
        {error && <ErrorNote>{error}</ErrorNote>}
        <Field label="Message" hint="Enter to send; Shift+Enter for a new line.">
          <Textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKeyDown}
            placeholder={type === 'feature' ? 'I want users to be able to...' : 'Something goes wrong when...'}
            rows={3}
            disabled={!access.allowed || turn.isPending}
          />
        </Field>
        <AttachmentPicker
          files={attachments}
          onChange={setAttachments}
          disabled={!access.allowed || turn.isPending}
        />
        <p className="text-xs text-muted">
          Selected files stay available for follow-up turns until removed or you leave this page.
        </p>
        <Button
          type="button"
          className="self-end"
          variant="secondary"
          disabled={!access.allowed || !draft.trim() || turn.isPending || !attachmentsValid}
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
              disabled={turn.isPending || !access.allowed}
              onClick={() => {
                setConfirmed(true)
                onConfirmed(proposal)
              }}
            >
              Confirm title and specification
            </Button>
          )}
        </Panel>
      )}
    </div>
  )
}
