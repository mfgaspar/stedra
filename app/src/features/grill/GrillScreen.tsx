import { ArrowDownIcon } from '@radix-ui/react-icons'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useCan } from '@/api/access'
import { useActiveGrill, useChangeGrillPreset, useGrillEvents, useGrillPresets, useSendGrillMessage } from './api'
import { GrillComposer } from './GrillComposer'
import {
  GrillDocuments,
  type GrillGuidance,
} from './GrillDocuments'
import type {
  GrillCoverageMode,
  GrillEvent,
  GrillPreset,
  GrillSessionView,
} from '@/api/types'
import { errorMessage } from '@/api/client'
import { Breadcrumb } from '@/shell/Breadcrumb'
import { Page } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import {
  ActivityGroup,
  ConversationEntry,
  EventItem,
  filesChanged,
  FilesChanged,
  groupActivityEvents,
  insertOptimisticMessages,
  latestDocumentChange,
  matchesOptimisticMessage,
  mergeActivityEvents,
  NoticeItem,
  OptimisticMessage,
  OptimisticMessageItem,
  StreamingReply,
  WorkingTime,
} from './GrillTranscript'
import { GrillSplitPane } from './GrillSplitPane'
import { parseGrillMessage } from './GrillQuestions'
import {
  Badge,
  Button,
  Field,
  Panel,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  RadioGroup,
  RadioGroupItem,
  Skeleton,
  ErrorNote,
} from '@/ui'

function questionFromAnswerText(text: string): string | null {
  return /^Question: ([\s\S]*?)\nAnswer:/.exec(text)?.[1] ?? null
}

export default function GrillScreen() {
  const repo = useParams().repo ?? ''
  const mobile = useIsMobile()
  const { can } = useCan()
  const work = can('work', repo)
  const active = useActiveGrill(repo)
  const presets = useGrillPresets(repo)
  const changePreset = useChangeGrillPreset(repo)
  const sendMessageMutation = useSendGrillMessage(repo)
  const [createdView, setCreatedView] = useState<GrillSessionView | null>(null)
  const [newSession, setNewSession] = useState(false)
  const [preset, setPreset] = useState<GrillPreset>('shipped-defaults')
  const [customSelection, setCustomSelection] = useState<boolean | null>(null)
  const [customPaths, setCustomPaths] = useState<string[] | null>(null)
  const [guidanceDraft, setGuidanceDraft] = useState<string[] | null>(null)
  const [guidanceOpen, setGuidanceOpen] = useState(false)
  const [mobileDocumentsOpen, setMobileDocumentsOpen] = useState(false)
  const [coverageMode, setCoverageMode] = useState<GrillCoverageMode>('optional')
  const [startPending, setStartPending] = useState(false)
  const [presetError, setPresetError] = useState<string | null>(null)
  const [guidanceError, setGuidanceError] = useState<string | null>(null)
  const [optimisticMessages, setOptimisticMessages] = useState<OptimisticMessage[]>([])
  const [conversationAtLatest, setConversationAtLatest] = useState(true)
  const followingLatest = useRef(true)
  const [unreadAgentMessages, setUnreadAgentMessages] = useState(false)
  const conversationLog = useRef<HTMLDivElement>(null)
  const seenAgentMessages = useRef<{
    sessionId: string | null
    baselineSeq: number
    seqs: Set<number>
  }>({
    sessionId: null,
    baselineSeq: 0,
    seqs: new Set(),
  })
  const activeView = active.data
  useEffect(() => {
    if (createdView?.session && activeView?.session?.id === createdView.session.id) {
      setCreatedView(null)
    }
  }, [activeView, createdView])

  const view = createdView ?? (newSession ? null : activeView)
  const session = view?.session ?? null
  const activeMessageScope = JSON.stringify([repo, session?.id ?? null])
  const [submittedQuestionState, setSubmittedQuestionState] = useState<{
    scope: string
    questions: ReadonlySet<string>
  } | null>(null)
  const locallySubmittedQuestions =
    submittedQuestionState?.scope === activeMessageScope
      ? submittedQuestionState.questions
      : new Set<string>()
  const selectedCoverageMode = session?.coverage_mode ?? coverageMode
  const selectedCoverageLabel = selectedCoverageMode === 'mandatory' ? 'Mandatory' : 'Optional'
  const eventStream = useGrillEvents(repo, session?.id ?? null)
  const events = useMemo(() => {
    const bySeq = new Map<number, GrillEvent>()
    // once the stream left earlier events out, those of the first load would leave a gap
    const first = eventStream.trimmed ? eventStream.events[0].seq : 0
    const loaded = (view?.events ?? []).filter((event) => event.seq >= first)
    for (const event of [...loaded, ...eventStream.events]) bySeq.set(event.seq, event)
    return [...bySeq.values()].sort((a, b) => a.seq - b.seq)
  }, [eventStream.events, eventStream.trimmed, view?.events])
  const submittedAnswerEvents = useMemo(
    () =>
      events.flatMap((event) => {
        if (
          event.kind !== 'message' ||
          (event.payload.role !== 'user' &&
            !(event.payload.role === undefined && event.by !== null)) ||
          typeof event.payload.text !== 'string'
        ) return []
        const question = questionFromAnswerText(event.payload.text)
        return question === null ? [] : [{ question, seq: event.seq }]
      }),
    [events],
  )
  const displayEvents = useMemo(() => mergeActivityEvents(events), [events])
  const turns = view?.turns ?? []
  const selectedPreset = session?.preset ?? preset
  const selectedPresetDetails = presets.data?.find((item) => item.id === selectedPreset)
  const customActive =
    customSelection ?? (session?.custom_document_paths !== null && session?.custom_document_paths !== undefined)
  const appliedCustomPaths = customPaths ?? session?.custom_document_paths ?? null
  const catalogPaths = useMemo(
    () => presets.data?.find((item) => item.id === 'all')?.included_documents ?? [],
    [presets.data],
  )
  const selectedDocumentPaths = useMemo(
    () =>
      customActive
        ? appliedCustomPaths ?? selectedPresetDetails?.included_documents ?? []
        : selectedPresetDetails?.included_documents ?? [],
    [appliedCustomPaths, customActive, selectedPresetDetails?.included_documents],
  )
  const guidance = useMemo<GrillGuidance | null>(
    () =>
      guidanceOpen
        ? {
            presetLabel: customActive ? 'Custom' : selectedPresetDetails?.label ?? 'Document guidance',
            coverageMode: session?.coverage_mode ?? coverageMode,
            catalogPaths: catalogPaths.map((path) => `.intention/${path}`),
            selectedPaths: (customActive
              ? guidanceDraft ?? appliedCustomPaths ?? selectedPresetDetails?.included_documents ?? []
              : selectedDocumentPaths).map((path) =>
              path.startsWith('.intention/') ? path : `.intention/${path}`,
            ),
            editable: customActive && session?.status !== 'archived',
          }
        : null,
    [
      catalogPaths,
      coverageMode,
      customActive,
      guidanceOpen,
      guidanceDraft,
      appliedCustomPaths,
      selectedDocumentPaths,
      selectedPresetDetails?.included_documents,
      selectedPresetDetails?.label,
      session?.coverage_mode,
      session?.status,
    ],
  )
  const [requestedDocument, setRequestedDocument] = useState<string | null>(null)
  const openDocument = (path: string) => {
    setRequestedDocument(path)
    setGuidanceOpen(false)
  }
  const activeTurn = turns.find((turn) => turn.status === 'running' || turn.status === 'queued')
  const turnActive = !!activeTurn
  const publishEvent = useMemo(() => latestDocumentChange(events), [events])
  // What the agent last did to each file: a document it created and then edited is no longer "new".
  const documentActions = useMemo(() => {
    const actions: Record<string, 'created' | 'edited'> = {}
    for (const event of events) {
      if (event.payload.stage !== 'files') continue
      for (const file of filesChanged(event)) actions[file.path] = file.action
    }
    return actions
  }, [events])
  const latestTurn = turns.reduce(
    (latest, turn) => !latest || turn.seq > latest.seq ? turn : latest,
    turns[0],
  )
  // The agent's last turn finished normally: the moment to point at Publish to main.
  const turnDone = !turnActive && latestTurn?.status === 'completed'

  const latestConversationMessage = [...events].reverse().find((event) => event.kind === 'message')
  const latestMessageText = latestConversationMessage?.payload.text
  const latestAgentHasQuestion =
    latestConversationMessage?.payload.role === 'assistant' &&
    typeof latestMessageText === 'string' &&
    parseGrillMessage(latestMessageText).parts.some((part) => part.kind === 'question')
  const latestTurnSuppressesStatus =
    latestTurn?.status === 'failed' ||
    latestTurn?.status === 'stopped' ||
    latestTurn?.status === 'needs_reconciliation'
  const hasPendingEcho = optimisticMessages.some(
    (message) => message.scope === activeMessageScope && message.status === 'sending',
  )
  const conversationStatus =
    session?.status !== 'active' || latestTurnSuppressesStatus
      ? null
      : activeTurn || hasPendingEcho
        ? 'working'
        : latestAgentHasQuestion
          ? 'waiting'
          : latestTurn?.status === 'completed' &&
              latestConversationMessage?.payload.role === 'assistant'
            ? 'done'
            : null
  const conversationEntries = useMemo(
    () =>
      insertOptimisticMessages(
        groupActivityEvents(
          displayEvents,
          activeTurn?.id ?? null,
          new Set(turns.filter((turn) => !['queued', 'running'].includes(turn.status)).map((turn) => turn.id)),
        ),
        optimisticMessages.filter((message) => message.scope === activeMessageScope),
      ),
    [activeMessageScope, activeTurn?.id, displayEvents, optimisticMessages, turns],
  )
  const latestActivityGroup = conversationEntries.reduce<ConversationEntry | null>(
    (latest, entry) =>
      entry.kind === 'activity-group' &&
        (latest?.kind !== 'activity-group' || entry.group.latestSeq > latest.group.latestSeq)
        ? entry
        : latest,
    null,
  )
  const latestActivitySeq =
    latestActivityGroup?.kind === 'activity-group' ? latestActivityGroup.group.latestSeq : 0
  const latestAssistantMessage = [...conversationEntries].reverse().find(
    (entry) =>
      entry.kind === 'event' &&
      entry.event.kind === 'message' &&
      entry.event.payload.role === 'assistant',
  )
  const expandedActivityTurnId =
    latestActivityGroup?.kind === 'activity-group'
      ? latestAssistantMessage?.kind === 'event' &&
        latestAssistantMessage.event.seq > latestActivitySeq
        ? null
        : latestActivityGroup.group.turnId
      : activeTurn?.id ?? latestTurn?.id ?? null
  useLayoutEffect(() => {
    const log = conversationLog.current
    if (log) {
      if (followingLatest.current) log.scrollTop = log.scrollHeight
      const atLatest = log.scrollHeight - log.scrollTop - log.clientHeight <= 24
      setConversationAtLatest(atLatest)
    }
  }, [activeTurn?.status, conversationEntries, expandedActivityTurnId])
  useEffect(() => {
    const sessionId = session?.id ?? null
    if (seenAgentMessages.current.sessionId !== sessionId) {
      seenAgentMessages.current = {
        sessionId,
        baselineSeq: (view?.events ?? []).reduce((latest, event) => Math.max(latest, event.seq), 0),
        seqs: new Set(),
      }
      setUnreadAgentMessages(false)
      return
    }

    const tracker = seenAgentMessages.current
    let hasNewAgentMessage = false
    for (const event of events) {
      if (event.kind !== 'message' || event.payload.role !== 'assistant') continue
      if (event.seq > tracker.baselineSeq && !tracker.seqs.has(event.seq)) {
        tracker.seqs.add(event.seq)
        hasNewAgentMessage = true
      }
    }
    if (hasNewAgentMessage && !conversationAtLatest) setUnreadAgentMessages(true)
  }, [conversationAtLatest, events, session?.id, view?.events])
  useEffect(() => {
    if (conversationAtLatest) setUnreadAgentMessages(false)
  }, [conversationAtLatest])
  const questionAnswerDisabled =
    !work.allowed ||
    !session ||
    session.status !== 'active' ||
    // A question can be answered as soon as it is on screen, without waiting for the turn's
    // last bookkeeping: the answer queues behind it.
    (!!activeTurn && !latestAgentHasQuestion) ||
    sendMessageMutation.isPending

  useEffect(() => {
    setOptimisticMessages((current) =>
      current.filter((message) => message.scope === activeMessageScope),
    )
  }, [activeMessageScope])

  useEffect(() => {
    setOptimisticMessages((current) => {
      const consumed = new Set<number>()
      return current.filter((message) => {
        const match = events.find(
          (event) => !consumed.has(event.seq) && matchesOptimisticMessage(message, event),
        )
        if (match) consumed.add(match.seq)
        return !match
      })
    })
  }, [events])

  const sendMessage = (payload: OptimisticMessage['payload'], retryId?: string): Promise<boolean> => {
    if (retryId) {
      setOptimisticMessages((current) =>
        current.map((message) =>
          message.id === retryId
            ? { ...message, status: 'sending', error: undefined }
            : message,
        ),
      )
    } else {
      const afterSeq = events.reduce((latest, event) => Math.max(latest, event.seq), 0)
      setOptimisticMessages((current) => [
        ...current,
        {
          id: payload.key,
          payload,
          afterSeq,
          scope: JSON.stringify([repo, payload.sessionId]),
          status: 'sending',
        },
      ])
    }

    return sendMessageMutation.mutateAsync(payload).then(
      (response) => {
        const turnId =
          response && typeof response === 'object' && 'id' in response &&
          typeof response.id === 'string'
            ? response.id
            : undefined
        if (turnId) {
          setOptimisticMessages((current) =>
            current.map((message) =>
              message.id === (retryId ?? payload.key) ? { ...message, turnId } : message,
            ),
          )
        }
        const answeredQuestion = questionFromAnswerText(payload.text)
        if (answeredQuestion !== null) {
          setSubmittedQuestionState((current) => ({
            scope: activeMessageScope,
            questions: new Set([
              ...(current?.scope === activeMessageScope ? current.questions : []),
              answeredQuestion,
            ]),
          }))
        }
        return true
      },
      (reason: unknown) => {
        setOptimisticMessages((current) =>
          current.map((message) =>
            message.id === (retryId ?? payload.key)
              ? { ...message, status: 'failed', error: errorMessage(reason) }
              : message,
          ),
        )
        return false
      },
    )
  }

  const onQuestionAnswer = (question: string, answer: string): Promise<boolean> => {
    if (questionAnswerDisabled || !session) return Promise.resolve(false)
    return sendMessage({
      sessionId: session.id,
      key: crypto.randomUUID(),
      text: `Question: ${question}\nAnswer: ${answer}`,
      attachments: [],
    })
  }

  const openGuidance = () => {
    setGuidanceError(null)
    if (guidanceDraft === null) {
      setGuidanceDraft(customActive
        ? [...(appliedCustomPaths ?? selectedDocumentPaths)]
        : [...selectedDocumentPaths])
    }
    setGuidanceOpen(true)
  }

  const onPresetChange = async (value: string) => {
    setPresetError(null)
    if (value === 'custom') {
      const currentPaths = customActive
        ? appliedCustomPaths ?? selectedPresetDetails?.included_documents ?? []
        : selectedPresetDetails?.included_documents ?? []
      setGuidanceError(null)
      setCustomSelection(true)
      setGuidanceDraft([...currentPaths])
      setGuidanceOpen(true)
      return
    }
    const next = value as GrillPreset
    if (!session) {
      setPreset(next)
      setCustomSelection(false)
      setCustomPaths(null)
      return
    }
    try {
      await changePreset.mutateAsync({ sessionId: session.id, preset: next })
      setPreset(next)
      setCustomSelection(false)
      setCustomPaths(null)
    } catch (reason) {
      setPresetError(errorMessage(reason))
    }
  }

  const applyGuidance = async () => {
    const paths = (guidanceDraft ?? []).map((path) => path.replace(/^\.intention\//, ''))
    setGuidanceError(null)
    try {
      if (session) {
        await changePreset.mutateAsync({
          sessionId: session.id,
          preset: selectedPreset,
          custom_document_paths: paths,
        })
      }
      setCustomSelection(true)
      setCustomPaths(paths)
    } catch (reason) {
      setGuidanceError(errorMessage(reason))
    }
  }

  return (
    <Page
      fill
      className={`flex min-w-0 flex-col ${mobile
        ? 'h-[calc(100dvh_-_var(--layout-header-height))] gap-3 overflow-y-auto'
        : 'gap-5'}`}
    >
      <header className={`flex flex-wrap items-start justify-between ${mobile ? 'gap-2' : 'gap-4'}`}>
        <div className="flex min-w-0 flex-col gap-1">
          <Breadcrumb repo={repo} trail={[{ label: 'Intention & Foundation' }]} />
          <h1 className={`${mobile ? 'text-heading' : 'text-display'} font-semibold`}>Intention &amp; Foundation</h1>
          <p className={`${mobile ? 'text-xs' : 'text-sm'} max-w-3xl text-muted`}>
            Grill on the project with your configured coding agent. Relevant Foundation documents are drafted as decisions emerge.
          </p>
        </div>
        <details
          open={!mobile}
          className={mobile ? 'w-full rounded-sm border border-line bg-card px-3 py-2' : 'w-full max-w-sm'}
        >
          <summary className={`${mobile ? 'cursor-pointer font-mono text-xs font-semibold' : 'hidden'} focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink`}>
            Document guidance · {customActive ? 'Custom' : selectedPresetDetails?.label ?? 'Loading'} · {selectedCoverageLabel}
          </summary>
          <div className={mobile ? 'pt-3' : ''}>
            <div
              role="group"
              aria-label="Document guidance controls"
              className="flex flex-wrap items-end gap-2"
            >
              <div className="min-w-40 flex-1">
                <Field label="Document guidance">
                  <Select
                    value={customActive ? 'custom' : selectedPreset}
                    disabled={presets.isPending || changePreset.isPending || session?.status === 'archived'}
                    onValueChange={(value) => void onPresetChange(value)}
                  >
                    <SelectTrigger aria-label="Document guidance">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {(presets.data ?? []).map((item) => (
                        <SelectItem key={item.id} value={item.id}>{item.label}</SelectItem>
                      ))}
                      <SelectItem value="custom">Custom</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
              </div>
              <Button
                size="md"
                variant="secondary"
                disabled={presets.isPending || !selectedPresetDetails}
                onClick={openGuidance}
              >
                Review documents
              </Button>
            </div>
            <div className="mt-3 border-t border-line pt-3">
              {session ? (
                <p className="text-xs text-muted">
                  Question coverage is {selectedCoverageLabel} (fixed for this session).
                </p>
              ) : (
                <Field label="Question coverage">
                  <RadioGroup
                    value={coverageMode}
                    orientation="horizontal"
                    disabled={startPending}
                    aria-label="Question coverage"
                    className="grid grid-cols-2 gap-1 rounded-control border border-line p-1"
                    onValueChange={(value) => {
                      if (value === 'optional' || value === 'mandatory') setCoverageMode(value)
                    }}
                  >
                    <RadioGroupItem
                      value="optional"
                      label="Optional"
                      variant="segmented"
                    />
                    <RadioGroupItem
                      value="mandatory"
                      label="Mandatory"
                      variant="segmented"
                    />
                  </RadioGroup>
                </Field>
              )}
            </div>
            {presets.isError && <p role="alert" className="mt-1 text-xs text-critical-ink">Couldn&apos;t load document guidance: {errorMessage(presets.error)}</p>}
            {presetError && <p role="alert" className="mt-1 text-xs text-critical-ink">{presetError}</p>}
          </div>
        </details>
      </header>

      {active.isError ? (
        <ErrorNote>
          Couldn&apos;t load Intention &amp; Foundation: {errorMessage(active.error)}
        </ErrorNote>
      ) : active.isPending && !view ? (
        <div role="status" aria-label="Loading Intention & Foundation" className="flex flex-col gap-3">
          <Skeleton className="h-48 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : (
        <GrillSplitPane
          repo={repo}
          mobileDocumentsOpen={mobileDocumentsOpen}
          onMobileDocumentsOpenChange={setMobileDocumentsOpen}
          conversation={
            <Panel
              title={
                <span className="inline-flex items-center gap-2">
                  <span>Conversation</span>
                  {conversationStatus && (
                    <Badge
                      variant={
                        conversationStatus === 'working'
                          ? 'info'
                          : conversationStatus === 'waiting'
                            ? 'attention'
                            : 'positive'
                      }
                      className="normal-case"
                      role="status"
                      aria-label={
                        conversationStatus === 'working'
                          ? 'Working'
                          : conversationStatus === 'waiting'
                            ? 'Waiting for user'
                            : 'Done'
                      }
                    >
                      {conversationStatus === 'working' && (
                        <span
                          aria-hidden="true"
                          className="h-2 w-2 rounded-full bg-current motion-safe:animate-pulse motion-reduce:animate-none"
                        />
                      )}
                      {conversationStatus === 'working'
                        ? 'Working'
                        : conversationStatus === 'waiting'
                          ? 'Waiting for user'
                          : 'Done'}
                    </Badge>
                  )}
                </span>
              }
              aria-label="Intention & Foundation conversation"
              actions={session && (
                <Button
                  size="sm"
                  variant="tertiary"
                  disabled={!!activeTurn}
                  onClick={() => {
                    setPreset(session.preset)
                    setCustomSelection(false)
                    setCustomPaths(null)
                    setGuidanceDraft(null)
                    setCoverageMode('optional')
                    setStartPending(false)
                    setCreatedView(null)
                    setGuidanceOpen(false)
                    setMobileDocumentsOpen(false)
                    setOptimisticMessages([])
                    followingLatest.current = true
                    setConversationAtLatest(true)
                    setUnreadAgentMessages(false)
                    setNewSession(true)
                  }}
                >
                  New Grill session
                </Button>
              )}
              className={`flex min-w-0 flex-col ${mobile ? 'min-h-0 flex-1' : 'min-h-[420px]'} desk:min-h-0 desk:flex-1`}
              bodyClassName="flex min-h-0 flex-1 flex-col"
              flush
            >
              <div className="flex min-h-0 flex-1 flex-col">
                <div className="relative flex min-h-0 flex-1 flex-col">
                  <div
                    ref={conversationLog}
                    role="log"
                    aria-label="Grill conversation"
                    aria-live="polite"
                    tabIndex={0}
                    onScroll={() => {
                      const log = conversationLog.current
                      if (log) {
                        const atLatest =
                          log.scrollHeight - log.scrollTop - log.clientHeight <= 24
                        followingLatest.current = atLatest
                        setConversationAtLatest(atLatest)
                        if (atLatest) setUnreadAgentMessages(false)
                      }
                    }}
                    className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ink"
                  >
                    {!session && events.length === 0 && (
                      <p className="max-w-prose text-sm text-muted">
                        Start with your project intention. The agent will ask focused questions and update the documents as the project takes shape.
                      </p>
                    )}
                    {eventStream.trimmed && (
                      <Button size="sm" variant="secondary" className="self-center" onClick={eventStream.loadOlder}>
                        Load older
                      </Button>
                    )}
                    {conversationEntries.map((entry) =>
                      entry.kind === 'optimistic-message'
                        ? (
                          <OptimisticMessageItem
                            key={`optimistic-${entry.message.id}`}
                            message={entry.message}
                            onRetry={sendMessage}
                            sendPending={sendMessageMutation.isPending}
                          />
                        )
                        : entry.kind === 'activity-group'
                        ? (
                          <ActivityGroup
                            key={`activity-${entry.group.key}`}
                            group={entry.group}
                            expanded={
                              entry.group.turnId === expandedActivityTurnId &&
                              entry.group.latestSeq === latestActivitySeq
                            }
                          />
                        )
                        : entry.kind === 'notice'
                        ? <NoticeItem key={entry.event.id} event={entry.event} />
                        : entry.kind === 'stream'
                        ? <StreamingReply key={`stream-${entry.event.id}`} event={entry.event} />
                        : entry.kind === 'files'
                        ? (
                          <FilesChanged
                            key={entry.event.id}
                            event={entry.event}
                            onOpen={openDocument}
                            publishHint={entry.event.id === publishEvent?.id && turnDone}
                          />
                        )
                        : (
                          <EventItem
                            key={entry.event.id}
                            event={entry.event}
                            questionAnswerDisabled={questionAnswerDisabled}
                            submittedAnswerEvents={submittedAnswerEvents}
                            locallySubmittedQuestions={locallySubmittedQuestions}
                            onQuestionAnswer={onQuestionAnswer}
                          />
                        ),
                    )}
                    {activeTurn?.status === 'running' && (
                      <WorkingTime startedAt={activeTurn.updated_at} />
                    )}
                    {activeTurn?.status === 'queued' && (
                      <p role="status" className="text-xs text-muted">Waiting for the coding agent…</p>
                    )}
                  </div>
                  {!conversationAtLatest && (
                    <>
                      {unreadAgentMessages && (
                        <span
                          role="status"
                          className="sr-only"
                        >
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
                {eventStream.error && (
                  <div role="alert" className="flex items-center justify-between gap-3 border-t border-line px-4 py-2 text-xs text-critical-ink">
                    <span>Live updates stopped: {eventStream.error}</span>
                    <Button size="sm" variant="tertiary" onClick={eventStream.reconnect}>Reconnect</Button>
                  </div>
                )}
                <GrillComposer
                  repo={repo}
                  session={session}
                  guidance={{
                    preset: selectedPreset,
                    customDocumentPaths: customActive ? appliedCustomPaths : null,
                    coverageMode,
                    pending: !session && customActive && appliedCustomPaths === null,
                  }}
                  onStartPendingChange={setStartPending}
                  turnActive={!!activeTurn}
                  sendPending={sendMessageMutation.isPending}
                  onSendMessage={(input) => sendMessage(input)}
                  onSessionCreated={(created) => {
                    setNewSession(false)
                    setCreatedView(created)
                  }}
                />
              </div>
            </Panel>
          }
          documents={
            <GrillDocuments
              repo={repo}
              session={session}
              guidance={guidance}
              onCloseGuidance={() => setGuidanceOpen(false)}
              onGuidanceChange={(paths) =>
                setGuidanceDraft(paths.map((path) => path.replace(/^\.intention\//, '')))
              }
              onApplyGuidance={applyGuidance}
              applyingGuidance={changePreset.isPending}
              guidanceError={guidanceError}
              requestedPath={requestedDocument}
              onRequestHandled={() => setRequestedDocument(null)}
              publishNudge={publishEvent && turnDone ? publishEvent.id : null}
              unpublished={view?.unpublished === true}
              documentActions={documentActions}
            />
          }
        />
      )}
    </Page>
  )
}
