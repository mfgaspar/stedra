import { MagnifyingGlassIcon, ReloadIcon } from '@radix-ui/react-icons'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import { engineChoices } from '@/api/engines'
import {
  useBacklog,
  useBacklogProviders,
  useImportWorkItems,
  useImportedBacklogKeys,
  useReviewImportItem,
  useRepoSettings,
  useWorkflows,
} from '@/api/queries'
import type {
  BacklogItem,
  BacklogProvider,
  Engine,
  ImportReviewRequest,
  ImportItemSettings,
  StartMode,
} from '@/api/types'
import { projectPath } from '@/shell/format'
import { useIsMobile } from '@/shell/useIsMobile'
import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Panel,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  Skeleton,
  Sheet,
  SheetContent,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tip,
  ToggleGroup,
  ToggleGroupItem,
  Tr,
} from '@/ui'
import { MarkdownContent } from '@/ui/MarkdownContent'
import { BacklogItemSettings } from './BacklogItemSettings'
import { WorkItemDraft, type DraftProposal } from './WorkItemDraft'
import { NOT_CONNECTED, noBacklog, START_MODES, TYPE_META } from './meta'

const ENGINES = engineChoices('auto (project default)')

type ReviewState =
  | { status: 'checking' }
  | { status: 'imported' }
  | { status: 'ready_for_confirmation' }
  | { status: 'needs_discussion'; reason: string }
  | { status: 'failed'; reason: string }

function needsChatReview(state: ReviewState | undefined): boolean {
  return state?.status === 'ready_for_confirmation' || state?.status === 'needs_discussion'
}

function requestId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (character) => {
    const random = Math.random() * 16
    const value = character === 'x' ? random : (random % 4) + 8
    return Math.floor(value).toString(16)
  })
}

/** The Import tab: the repo's upstream backlog (sample data when the server has it on), multi-select, import to the queue. */
export function ImportPanel({ repo }: { repo: string }) {
  const isMobile = useIsMobile()
  const navigate = useNavigate()
  const { can } = useCan()
  const access = can('work', repo)
  const [provider, setProvider] = useState<BacklogProvider>('')
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<Set<string>>(() => new Set())
  const [startMode, setStartMode] = useState<StartMode>('manual')
  const [engineOverride, setEngineOverride] = useState<Engine | null>(null)
  const [itemSettings, setItemSettings] = useState<Record<string, ImportItemSettings>>({})
  const [expanded, setExpanded] = useState<string | null>(null)
  const [reviewStates, setReviewStates] = useState<Record<string, ReviewState>>({})
  const [reviewing, setReviewing] = useState(false)
  const [announcement, setAnnouncement] = useState('')
  const [clarificationKey, setClarificationKey] = useState<string | null>(null)
  const [importingKey, setImportingKey] = useState<string | null>(null)
  const reviewRequests = useRef(new Map<string, ImportReviewRequest>())
  const reviewingRef = useRef(false)
  const providers = useBacklogProviders(repo)
  const projectSettings = useRepoSettings(repo)
  const providerOptions = useMemo(() => providers.data ?? [], [providers.data])
  useEffect(() => {
    if (!providerOptions.some((source) => source.id === provider)) {
      setProvider(providerOptions[0]?.id ?? '')
    }
  }, [provider, providerOptions])
  const backlog = useBacklog(repo, provider)
  const importedBacklog = useImportedBacklogKeys(repo, provider)
  const workflows = useWorkflows(repo)
  const importItems = useImportWorkItems(repo, { silent: true })
  const reviewItem = useReviewImportItem(repo)
  const uid = useId()

  const providerMeta = providers.data?.find((p) => p.id === provider)
  const providerTitle = providerMeta?.name ?? provider
  const items = useMemo(() => backlog.data?.items ?? [], [backlog.data])
  const defaultsFor = (item: BacklogItem) => ({
    workflow:
      item.type === 'bug'
        ? projectSettings.data?.bug_workflow ?? TYPE_META.bug.workflow
        : projectSettings.data?.feature_workflow ?? TYPE_META.feature.workflow,
    engine: projectSettings.data?.default_engine ?? ('auto' as const),
  })
  const defaultEngine = projectSettings.data?.default_engine ?? 'auto'
  const batchEngine = engineOverride ?? defaultEngine
  function changeBatchEngine(engine: string) {
    const choice = ENGINES.find((candidate) => candidate.value === engine)
    if (!choice) return
    setEngineOverride(choice.value === defaultEngine ? null : choice.value)
  }
  const importedKeys = useMemo(() => new Set(importedBacklog.data ?? []), [importedBacklog.data])
  const reviewStateFor = (key: string): ReviewState | undefined =>
    importedKeys.has(key) ? { status: 'imported' } : reviewStates[key]
  const activeDetail = items.find((item) => item.source_key === (clarificationKey ?? expanded))
  const clarificationActive = clarificationKey ? activeDetail : undefined
  const activeReview = clarificationActive ? reviewStateFor(clarificationActive.source_key) : undefined
  const activeReason = activeReview?.status === 'needs_discussion' ? activeReview.reason : ''
  const initialPrompt =
    activeReview?.status === 'ready_for_confirmation'
      ? `Review upstream issue ${clarificationActive?.source_key}. The readiness assessment found no blocking gaps. Help the user inspect or refine the title and specification before creation. If no important decision is missing, provide a concrete proposal for confirmation; otherwise ask exactly one focused question at a time. Do not claim the issue has been imported.`
      : `Clarify imported issue ${clarificationActive?.source_key}. The readiness assessment identified these gaps: ${activeReason}

Ask exactly one focused question about the highest-impact missing decision. Do not combine separate decisions or repeat the assessment reason. If a secure, context-grounded default is clear, present it as the recommended option with a brief rationale and a concise alternative. Ask about remaining gaps only after the user answers.`
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return items
    return items.filter((i) => i.source_key.toLowerCase().includes(q) || i.title.toLowerCase().includes(q))
  }, [items, query])

  const visibleSelected = visible.filter((i) => selected.has(i.source_key)).length
  const allState: boolean | 'indeterminate' =
    visible.length > 0 && visibleSelected === visible.length ? true : visibleSelected > 0 ? 'indeterminate' : false

  function toggle(key: string) {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  function toggleAll() {
    setSelected((prev) => {
      const next = new Set(prev)
      if (allState === true) visible.forEach((i) => next.delete(i.source_key))
      else visible.forEach((i) => next.add(i.source_key))
      return next
    })
  }

  function switchProvider(p: BacklogProvider) {
    if (reviewingRef.current || importingKey !== null) return
    setProvider(p)
    setSelected(new Set())
    setItemSettings({})
    setExpanded(null)
    setClarificationKey(null)
    setReviewStates({})
    reviewRequests.current.clear()
    setAnnouncement('')
  }

  function makeReviewRequest(item: BacklogItem): ImportReviewRequest {
    const settings = itemSettings[item.source_key]
    return {
      provider,
      item,
      start_mode: startMode,
      defer_import: true,
      ...(settings?.workflow ? { workflow: settings.workflow } : {}),
      ...(engineOverride ? { engine: engineOverride } : {}),
      request_id: requestId(),
    }
  }

  async function reviewOne(key: string, body: ImportReviewRequest) {
    setReviewStates((previous) => ({ ...previous, [key]: { status: 'checking' } }))
    try {
      const result = await reviewItem.mutateAsync(body)
      const nextState: ReviewState =
        result.status === 'imported'
          ? { status: 'imported' }
          : result.status === 'needs_discussion'
            ? { status: 'needs_discussion', reason: result.reason }
            : { status: 'ready_for_confirmation' }
      setReviewStates((previous) => ({ ...previous, [key]: nextState }))
      setAnnouncement(
        result.status === 'imported'
          ? `${key} imported and ready in the queue.`
          : result.status === 'needs_discussion'
            ? `${key} needs discussion: ${result.reason}`
            : `${key} ready for chat review.`,
      )
    } catch (reason) {
      const message = errorMessage(reason)
      setReviewStates((previous) => ({ ...previous, [key]: { status: 'failed', reason: message } }))
      setAnnouncement(`Review failed for ${key}. Retry is available. ${message}`)
    }
  }

  async function runReview() {
    if (reviewingRef.current || importedBacklog.isPending || importedBacklog.isError) return
    const tasks = items
      .filter((item) => selected.has(item.source_key) && !reviewStateFor(item.source_key))
      .map((item) => {
        const body = makeReviewRequest(item)
        reviewRequests.current.set(item.source_key, body)
        return { key: item.source_key, body }
      })
    if (tasks.length === 0) return

    reviewingRef.current = true
    setReviewing(true)
    setAnnouncement(`Checking ${tasks.length} selected ${tasks.length === 1 ? 'issue' : 'issues'}.`)
    let next = 0
    const worker = async () => {
      while (next < tasks.length) {
        const task = tasks[next++]
        await reviewOne(task.key, task.body)
      }
    }
    try {
      await Promise.all(Array.from({ length: Math.min(3, tasks.length) }, worker))
    } finally {
      reviewingRef.current = false
      setReviewing(false)
    }
  }

  async function retryReview(key: string) {
    if (reviewingRef.current || importedBacklog.isPending || importedBacklog.isError) return
    const body = reviewRequests.current.get(key)
    if (!body) return
    reviewingRef.current = true
    setReviewing(true)
    try {
      await reviewOne(key, body)
    } finally {
      reviewingRef.current = false
      setReviewing(false)
    }
  }

  function startClarification() {
    const first = items.find((item) => needsChatReview(reviewStates[item.source_key]))
    if (!first) return
    setClarificationKey(first.source_key)
    setExpanded(first.source_key)
    setAnnouncement(`Reviewing ${first.source_key} in chat.`)
  }

  function skipClarification(key: string) {
    const currentIndex = items.findIndex((item) => item.source_key === key)
    const next = items
      .slice(currentIndex + 1)
      .find((item) => needsChatReview(reviewStates[item.source_key]))
    setClarificationKey(next?.source_key ?? null)
    setExpanded(next?.source_key ?? null)
  }

  async function confirmImport(key: string, proposal: DraftProposal) {
    if (importedBacklog.isPending || importedBacklog.isError) {
      throw new Error('Imported issue status is unavailable. Refresh it before importing.')
    }
    const body = reviewRequests.current.get(key)
    if (!body?.request_id) throw new Error('The review request is unavailable. Review this issue again.')
    const itemSettings: ImportItemSettings = {
      ...(body.workflow ? { workflow: body.workflow } : {}),
      ...(body.engine ? { engine: body.engine } : {}),
    }
    setImportingKey(key)
    try {
      await importItems.mutateAsync({
        provider: body.provider,
        source_keys: [key],
        start_mode: body.start_mode,
        ...(Object.keys(itemSettings).length ? { item_settings: { [key]: itemSettings } } : {}),
        overrides: { [key]: proposal },
        request_id: body.request_id,
      })
      setReviewStates((previous) => ({ ...previous, [key]: { status: 'imported' } }))
      setAnnouncement(`${key} imported and ready in the queue.`)
      skipClarification(key)
    } finally {
      setImportingKey(null)
    }
  }

  const reviewableCount =
    importedBacklog.isPending || importedBacklog.isError
      ? 0
      : items.filter((item) => selected.has(item.source_key) && !reviewStateFor(item.source_key)).length
  const chatReviewCount = items.filter((item) => needsChatReview(reviewStateFor(item.source_key))).length
  const importBlocked = !access.allowed ? access.reason : null
  const reviewDisabledReason = importedBacklog.isPending
    ? 'Loading imported issue status'
    : importedBacklog.isError
      ? 'Imported issue status is unavailable'
      : reviewableCount === 0
        ? 'Select unreviewed issues to check'
        : undefined

  if (providers.isError) {
    return (
      <ErrorNote>
        Couldn&apos;t load project integrations: {errorMessage(providers.error)}
      </ErrorNote>
    )
  }
  if (projectSettings.isError) {
    return (
      <div className="flex flex-col gap-3">
        <ErrorNote>
          Project defaults unavailable: {errorMessage(projectSettings.error)} Imports can&apos;t be prepared
          until project settings load.
        </ErrorNote>
      </div>
    )
  }
  if (providers.isPending || projectSettings.isPending) {
    return (
      <div role="status" aria-label="Loading project integrations">
        <Skeleton className="h-24 w-full" />
      </div>
    )
  }
  if (providerOptions.length === 0) {
    return (
      <EmptyState
        title="No project integrations configured"
        description="Add a complete backlog connection in project settings to import issues."
        action={
          <Button variant="secondary" onClick={() => navigate(projectPath(repo, 'settings?tab=integrations'))}>
            Manage integrations
          </Button>
        }
      />
    )
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-4">
        {isMobile ? (
          <Field label="Upstream tracker" className="w-full">
            <Select value={provider} onValueChange={switchProvider} disabled={reviewing || importingKey !== null}>
              <SelectTrigger />
              <SelectContent>
                {providerOptions.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
        ) : (
          <ToggleGroup
            aria-label="Upstream tracker"
            value={provider}
            disabled={reviewing || importingKey !== null}
            onValueChange={(v) => switchProvider(v as BacklogProvider)}
          >
            {providerOptions.map((p) => (
              <ToggleGroupItem key={p.id} value={p.id}>
                {p.name}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        )}
        <div className="relative w-full sm:w-72">
          <MagnifyingGlassIcon aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
          <Input
            type="search"
            aria-label="Search issues"
            placeholder="Search by key or title"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="pl-9"
          />
        </div>
      </div>

      {importedBacklog.isError && (
        <ErrorNote>
          Couldn&apos;t load imported issue status: {errorMessage(importedBacklog.error)} Use Refresh to try again.
        </ErrorNote>
      )}
      <Panel
          flush
          title={
            <span data-testid="board">
              {providerTitle} · {backlog.data?.board ?? '…'}
            </span>
          }
          actions={
            <>
              {backlog.data && (
                <Badge variant="neutral">{backlog.data.connected ? 'Connected' : 'Not connected'}</Badge>
              )}
              <Button
                size="sm"
                variant="tertiary"
                onClick={() => {
                  void backlog.refetch()
                  void importedBacklog.refetch()
                }}
                loading={
                  (backlog.isFetching && !backlog.isPending) ||
                  (importedBacklog.isFetching && !importedBacklog.isPending)
                }
              >
                <ReloadIcon aria-hidden />
                Refresh
              </Button>
            </>
          }
        >
          {backlog.isPending ? (
            <div role="status" aria-label="Loading the backlog" className="flex flex-col gap-2 p-4">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-10 w-full" />
              ))}
            </div>
          ) : backlog.isError ? (
            <div className="flex flex-col items-start gap-3 p-4">
              <p className="font-mono text-sm text-critical-ink">{errorMessage(backlog.error)}</p>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  void backlog.refetch()
                  void importedBacklog.refetch()
                }}
              >
                Try again
              </Button>
            </div>
          ) : noBacklog(backlog.data) ? (
            <div className="p-4">
              <EmptyState
                title={NOT_CONNECTED.title}
                description={NOT_CONNECTED.description(providerMeta?.name ?? provider)}
              />
            </div>
          ) : visible.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title={items.length === 0 ? 'The board has no issues' : 'No issues match'}
                description={items.length === 0 ? undefined : `Nothing on the board matches “${query.trim()}”.`}
              />
            </div>
          ) : isMobile ? (
            <div className="p-3">
              <div className="mb-3 flex items-center justify-between gap-3">
                <p className="font-mono text-xs text-muted">{visible.length} issues</p>
                <Checkbox aria-label="Select all" checked={allState} onCheckedChange={toggleAll} />
              </div>
              <ul aria-label="Upstream issues" className="flex flex-col gap-2">
                {visible.map((i) => {
                  const on = selected.has(i.source_key)
                  const isExpanded = expanded === i.source_key
                  const review = reviewStateFor(i.source_key)
                  return (
                    <li
                      key={i.source_key}
                      className={`rounded-sm border border-line p-3 ${on ? 'bg-paper' : 'bg-card'}`}
                    >
                      <div className="flex items-start gap-3">
                        <Checkbox
                          aria-label={`Select ${i.source_key}`}
                          checked={on}
                          onCheckedChange={() => toggle(i.source_key)}
                        />
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono text-xs font-semibold">{i.source_key}</span>
                            <Badge variant={i.type === 'bug' ? 'outline' : 'neutral'}>
                              {TYPE_META[i.type].label}
                            </Badge>
                          </div>
                          <div className="mt-2 flex min-w-0 items-start gap-2">
                            <p className="min-w-0 flex-1 break-words text-sm font-semibold">{i.title}</p>
                            <Button
                              className="shrink-0"
                              size="sm"
                              variant="tertiary"
                              aria-expanded={isExpanded}
                              aria-label={`${isExpanded ? 'Hide' : 'Show'} details for ${i.source_key}`}
                              onClick={() => setExpanded(isExpanded ? null : i.source_key)}
                            >
                              {isExpanded ? 'Hide details' : 'Show details'}
                            </Button>
                          </div>
                          <div className="mt-3">
                            <BacklogItemSettings
                              item={i}
                              settings={itemSettings[i.source_key]}
                              defaults={defaultsFor(i)}
                              workflows={workflows.data}
                              showWorkflowLabel={false}
                              showEngine={false}
                              disabled={
                                reviewing ||
                                !!reviewStateFor(i.source_key) ||
                                projectSettings.isPending ||
                                projectSettings.isError
                              }
                              onChange={(settings) =>
                                setItemSettings((current) => ({ ...current, [i.source_key]: settings }))
                              }
                            />
                          </div>
                          {review && (
                            <div className="mt-2 flex flex-col items-start gap-1 text-xs">
                              <span
                                className={
                                  review.status === 'imported'
                                    ? 'text-positive-ink'
                                    : review.status === 'failed'
                                      ? 'text-critical-ink'
                                      : review.status === 'needs_discussion' ||
                                          review.status === 'ready_for_confirmation'
                                        ? 'text-attention-ink'
                                        : 'text-muted'
                                }
                              >
                                {review.status === 'checking'
                                  ? 'Checking…'
                                  : review.status === 'imported'
                                    ? 'Imported'
                                    : review.status === 'failed'
                                      ? `Review failed: ${review.reason}`
                                      : review.status === 'needs_discussion'
                                        ? `Needs discussion: ${review.reason}`
                                        : 'Ready for chat review'}
                              </span>
                              {review.status === 'failed' && (
                                <Tip content={importBlocked}>
                                  <Button
                                    size="sm"
                                    variant="tertiary"
                                    disabled={
                                      reviewing ||
                                      !access.allowed ||
                                      importedBacklog.isPending ||
                                      importedBacklog.isError
                                    }
                                    onClick={() => void retryReview(i.source_key)}
                                  >
                                    Retry review for {i.source_key}
                                  </Button>
                                </Tip>
                              )}
                              {needsChatReview(review) && (
                                <p className="text-xs text-muted">Continue on desktop</p>
                              )}
                            </div>
                          )}
                          {!review && importedBacklog.isPending && (
                            <span className="mt-2 block text-xs text-muted">Loading import status…</span>
                          )}
                          {!review && importedBacklog.isError && (
                            <span className="mt-2 block text-xs text-critical-ink">Status unavailable</span>
                          )}
                        </div>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </div>
          ) : (
            <Table className="table-fixed">
              <THead>
                <tr>
                  <Th className="w-10">
                    <Checkbox
                      aria-label="Select all"
                      checked={allState}
                      onCheckedChange={toggleAll}
                    />
                  </Th>
                  <Th className="w-24">Source Key</Th>
                  <Th className="w-56">Title</Th>
                  <Th className="w-20">Type</Th>
                  <Th className="w-48">Workflow</Th>
                  <Th className="w-80">Review status</Th>
                </tr>
              </THead>
              <TBody>
                {visible.map((i) => {
                  const on = selected.has(i.source_key)
                  const isExpanded = expanded === i.source_key
                  const review = reviewStateFor(i.source_key)
                  return (
                    <Tr
                      key={i.source_key}
                      interactive
                      aria-selected={on}
                      className={on ? 'bg-paper' : undefined}
                      onClick={() => toggle(i.source_key)}
                    >
                      <Td onClick={(e) => e.stopPropagation()}>
                        <Checkbox
                          aria-label={`Select ${i.source_key}`}
                          checked={on}
                          onCheckedChange={() => toggle(i.source_key)}
                        />
                      </Td>
                      <Td className="font-mono text-xs font-semibold whitespace-nowrap">{i.source_key}</Td>
                      <Td className="whitespace-normal break-words">
                        <div className="flex min-w-0 items-center gap-2">
                          <span className="min-w-0 flex-1 break-words">{i.title}</span>
                          <Button
                            className="shrink-0"
                            size="sm"
                            variant="tertiary"
                            aria-expanded={isExpanded}
                            aria-label={`${isExpanded ? 'Hide' : 'Show'} details for ${i.source_key}`}
                            onClick={(e) => {
                              e.stopPropagation()
                              setExpanded(isExpanded ? null : i.source_key)
                            }}
                          >
                            {isExpanded ? 'Hide details' : 'Show details'}
                          </Button>
                        </div>
                      </Td>
                      <Td>
                        <Badge variant={i.type === 'bug' ? 'outline' : 'neutral'}>{TYPE_META[i.type].label}</Badge>
                      </Td>
                      <Td onClick={(event) => event.stopPropagation()}>
                        <BacklogItemSettings
                          item={i}
                          settings={itemSettings[i.source_key]}
                          defaults={defaultsFor(i)}
                          workflows={workflows.data}
                          showWorkflowLabel={false}
                          showEngine={false}
                          disabled={
                            reviewing ||
                            !!review ||
                            projectSettings.isPending ||
                            projectSettings.isError
                          }
                          onChange={(settings) =>
                            setItemSettings((current) => ({ ...current, [i.source_key]: settings }))
                          }
                        />
                      </Td>
                      <Td className="whitespace-normal break-words" onClick={(event) => event.stopPropagation()}>
                        {review?.status === 'checking' ? (
                          <span className="text-sm text-muted">Checking…</span>
                        ) : review?.status === 'imported' ? (
                          <span className="text-sm text-positive-ink">Imported</span>
                        ) : review?.status === 'ready_for_confirmation' ? (
                          <span className="text-sm text-attention-ink">Ready for review</span>
                        ) : review?.status === 'needs_discussion' ? (
                          <div className="flex flex-col gap-1">
                            <span className="text-sm text-attention-ink">Needs discussion</span>
                            <span className="max-w-full text-xs break-words text-muted">{review.reason}</span>
                          </div>
                        ) : review?.status === 'failed' ? (
                          <div className="flex flex-col items-start gap-1">
                            <span className="text-sm text-critical-ink">Review failed</span>
                            <span className="max-w-full text-xs break-words text-muted">{review.reason}</span>
                            <Tip content={importBlocked}>
                              <Button
                                size="sm"
                                variant="tertiary"
                                disabled={
                                  reviewing ||
                                  !access.allowed ||
                                  importedBacklog.isPending ||
                                  importedBacklog.isError
                                }
                                onClick={() => void retryReview(i.source_key)}
                              >
                                Retry review for {i.source_key}
                              </Button>
                            </Tip>
                          </div>
                        ) : importedBacklog.isPending ? (
                          <span className="text-sm text-muted">Loading import status…</span>
                        ) : importedBacklog.isError ? (
                          <span className="text-sm text-critical-ink">Status unavailable</span>
                        ) : (
                          <span className="text-sm text-muted">Not reviewed</span>
                        )}
                      </Td>
                    </Tr>
                  )
                })}
              </TBody>
            </Table>
          )}
        </Panel>
      <Sheet
        open={activeDetail !== undefined}
        onOpenChange={(open) => {
          if (!open && !importingKey) {
            setExpanded(null)
            setClarificationKey(null)
          }
        }}
      >
        {activeDetail && (
          <SheetContent
            title={activeDetail.title}
            description={`${activeDetail.source_key} · ${TYPE_META[activeDetail.type].label}${
              clarificationActive ? ' · Clarification' : ''
            }`}
            width="min(960px, 92vw)"
          >
            <div className="flex flex-col gap-5 p-5">
              {clarificationActive && (
                <div className="flex flex-col gap-4 border-b border-line pb-5">
                  <div>
                    <p className="font-mono text-xs font-semibold text-muted">
                      Original upstream issue · {clarificationActive.source_key}
                    </p>
                    <p className="mt-1 text-sm font-semibold">{clarificationActive.title}</p>
                    <div className="mt-3">
                      {clarificationActive.spec.trim() ? (
                        <MarkdownContent text={clarificationActive.spec} />
                      ) : (
                        <p className="text-sm text-muted">No description provided.</p>
                      )}
                    </div>
                    {activeReason && <p className="mt-3 text-sm text-attention-ink">{activeReason}</p>}
                  </div>
                  {isMobile ? (
                    <p className="text-sm text-muted">
                      Continue on desktop to clarify and confirm this issue.
                    </p>
                  ) : (
                    <>
                      <WorkItemDraft
                        key={clarificationActive.source_key}
                        repo={repo}
                        type={clarificationActive.type}
                        sourceContext={{ provider, item: clarificationActive }}
                        initialPrompt={initialPrompt}
                        onActivityChange={() => {}}
                        onConfirmed={(proposal) =>
                          proposal ? confirmImport(clarificationActive.source_key, proposal) : undefined
                        }
                      />
                      <Button
                        className="self-start"
                        size="sm"
                        variant="tertiary"
                        disabled={importingKey === clarificationActive.source_key}
                        onClick={() => skipClarification(clarificationActive.source_key)}
                      >
                        Skip this issue
                      </Button>
                    </>
                  )}
                </div>
              )}
              {!clarificationActive && (
                <p className="font-mono text-xs font-semibold text-muted">{activeDetail.source_key}</p>
              )}
              {!clarificationActive && activeDetail.spec.trim() ? (
                <MarkdownContent text={activeDetail.spec} />
              ) : !clarificationActive ? (
                <p className="text-sm text-muted">No description provided.</p>
              ) : null}
            </div>
          </SheetContent>
        )}
      </Sheet>

      {announcement && !clarificationKey && (
        <p role="status" className="text-sm text-muted">
          {announcement}
        </p>
      )}

      <div
        className={
          isMobile
            ? 'flex flex-col gap-3 border-t border-line pt-3'
            : 'flex flex-wrap items-end justify-end gap-4 border-t border-line pt-2'
        }
      >
        <Field label="Coding agent" className={isMobile ? 'w-full' : 'w-full sm:w-80'} id={`import-engine-${uid}`}>
          <Select
            value={batchEngine}
            onValueChange={changeBatchEngine}
            disabled={reviewing || projectSettings.isPending || projectSettings.isError}
          >
            <SelectTrigger />
            <SelectContent>
              {ENGINES.map((engine) => (
                <SelectItem key={engine.value} value={engine.value}>
                  {engine.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Start mode" className={isMobile ? 'w-full' : 'w-full sm:w-80'} id={`import-start-${uid}`}>
          <Select value={startMode} onValueChange={(v) => setStartMode(v as StartMode)} disabled={reviewing}>
            <SelectTrigger />
            <SelectContent>
              {START_MODES.map((m) => (
                <SelectItem key={m.value} value={m.value}>
                  {m.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        {chatReviewCount > 0 &&
          (isMobile ? (
            <p className="text-sm text-muted">
              {chatReviewCount} issue{chatReviewCount === 1 ? '' : 's'} ready for chat review. Continue on desktop.
            </p>
          ) : (
            <Tip content={importBlocked}>
              <Button variant="secondary" disabled={!access.allowed || reviewing} onClick={startClarification}>
                Continue chat review ({chatReviewCount})
              </Button>
            </Tip>
          ))}
        <Tip content={importBlocked ?? reviewDisabledReason}>
          <Button
            variant="primary"
            className={isMobile ? 'w-full' : undefined}
            disabled={
              reviewableCount === 0 ||
              !!importBlocked ||
              reviewing ||
              importedBacklog.isPending ||
              importedBacklog.isError
            }
            loading={reviewing}
            onClick={() => void runReview()}
          >
            Review selected ({reviewableCount})
          </Button>
        </Tip>
      </div>
    </div>
  )
}
