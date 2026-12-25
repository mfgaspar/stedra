import { CodeIcon } from '@radix-ui/react-icons'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { errorMessage } from '@/api/client'
import type { RunDetail, WorkItem, WorkItemDetail } from '@/api/types'
import { medium } from '@/lib/motion'
import { cn } from '@/lib/cn'
import { formatUsd, projectPath } from '@/shell/format'
import { Breadcrumb } from '@/shell/Breadcrumb'
import { Page, Pane, ScreenSkeleton } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import { ChangedFiles } from '@/features/files/ChangedFiles'
import { Badge, Button, EmptyState, Panel, RailToggle, StatusBadge, statusLabel } from '@/ui'
import { tourTarget } from '@/features/advisory/tour/target'
import { Activity } from './Activity'
import { BranchChip, DiffValue, Metric, ReasonCallout } from './parts'
import { ChangeAssessment } from './ChangeAssessment'
import { Evidence } from './Evidence'
import { ExecutionDetails } from './ExecutionDetails'
import { GateBanner, gateContext, useGateDecision } from './GateBanner'
import { ItemActions } from './ItemActions'
import { gatePassed } from './logLines'
import { ExecutedTestsSheet } from './ExecutedTestsSheet'
import { MobileExecution } from './MobileExecution'
import { RunHistory } from './RunHistory'
import type { TestGroup } from './testResults'
import { RunNotices } from './RunNotices'
import { ExecutionSplitPane } from './ExecutionSplitPane'
import { activeCard, allCards } from './pipeline'
import { StepLog } from './StepLog'
import { Stepper } from './Stepper'
import { TraceabilitySheet } from './TraceabilitySheet'
import { useExecution, type Execution } from './useExecution'

const PRIORITY: Record<string, string> = { P0: 'P0 — Critical', P1: 'P1 — High', P2: 'P2 — Normal' }

/** A run waiting for workflow questions that the app cannot answer directly. */
function WaitingElsewhere({ item }: { item: WorkItem }) {
  return (
    <div role="status" className="rounded-sm border border-attention-ink bg-attention-tint px-4 py-3">
      <p className="font-mono text-xs font-bold text-attention-ink uppercase">Waiting · {item.waiting_for?.kind}</p>
      <p className="mt-1 text-sm">
        Update the workflow&apos;s questions file, then resume the run from the CLI.
      </p>
    </div>
  )
}

function Header({
  repo,
  item,
  run,
  passed,
  onTrace,
}: {
  repo: string
  item: WorkItemDetail
  run: RunDetail | undefined
  passed: boolean
  onTrace?: () => void
}) {
  const meta: [string, string][] = [
    ['type', item.type],
    ['priority', PRIORITY[item.priority] ?? item.priority],
    ['agent', item.engine],
    ['start', item.start_mode],
    ['created', `${item.created_by} · ${new Date(item.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}`],
    ...(item.source_key ? ([['source', `${item.source} · ${item.source_key}`]] as [string, string][]) : []),
  ]
  return (
    <header className="flex flex-col gap-4" {...tourTarget('item-header')}>
      <Breadcrumb repo={repo} trail={[{ label: item.key }]} />
      <div className="flex flex-wrap items-start justify-between gap-6">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-bold">{item.key}</span>
            <StatusBadge status={item.archived ? 'archived' : item.status} />
            {item.archived && <span className="text-xs text-muted">Was {statusLabel(item.status)}</span>}
            {passed && <Badge variant="positive">HITL Gate Passed</Badge>}
            <BranchChip item={item} />
          </div>
          <h1 className="text-display font-semibold break-words">{item.title}</h1>
          <dl className="flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs">
            {meta.map(([k, v]) => (
              <div key={k} className="flex gap-1.5">
                <dt className="text-muted">{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div className="flex flex-col items-end gap-4">
          <div className="flex gap-8">
            <Metric label="Total cost">{formatUsd(item.cost_usd)}</Metric>
            <Metric label="Total diff">
              <DiffValue diff={item.diff} />
            </Metric>
          </div>
          <ItemActions
            repo={repo}
            item={item}
            run={run}
            extra={
              onTrace && (
                <Button size="sm" variant="secondary" onClick={onTrace}>
                  <CodeIcon /> View Traceability JSON
                </Button>
              )
            }
          />
        </div>
      </div>
    </header>
  )
}

function Desktop({ repo, x }: { repo: string; x: Execution }) {
  const item = x.item.data!
  const run = x.run.data
  const reduce = useReducedMotion()
  const atGate = item.waiting_for?.kind === 'gate' && x.runId === x.latestRunId
  const waitingStep = atGate ? (item.waiting_for?.step_id ?? null) : null
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [closed, setClosed] = useState(true)
  const [traceOpen, setTraceOpen] = useState(false)
  const [testsGroup, setTestsGroup] = useState<TestGroup | null>(null)
  const [contextVisible, setContextVisible] = useState(true)
  const contextId = useId()
  const logRef = useRef<HTMLDivElement>(null)
  const gateReviewRef = useRef<HTMLDivElement>(null)
  // A clicked step's relevant section comes into view (the stepper can be taller than the window).
  useEffect(() => {
    if (!selectedId) return
    const target = selectedId === waitingStep ? gateReviewRef.current : logRef.current
    target?.scrollIntoView?.({ block: 'start', behavior: reduce ? 'auto' : 'smooth' })
  }, [selectedId, waitingStep, reduce])
  const cards = allCards(x.groups)
  const active = activeCard(x.groups)
  const autoId = !closed && active?.status === 'running' ? active.id : null
  const shownId = selectedId ?? autoId
  const shown = shownId ? (cards.find((c) => c.id === shownId) ?? null) : null
  const stepChanges = shown
    ? shown.execs.flatMap((exec) => {
        const changes = x.changesByExec.get(exec.exec_id)
        return changes ? [changes] : []
      })
    : undefined
  const ctx = useMemo(
    () => gateContext(item, run?.waiting, x.groups, x.events, x.changesByExec, x.workflow.data?.definition, {
      eventsLoading: x.eventsLoading,
      eventsError: x.eventsError,
      changesLoading: x.changes.isPending,
      changesError: x.changes.error,
    }),
    [
      item, run?.waiting, x.groups, x.events, x.changesByExec, x.workflow.data?.definition,
      x.eventsLoading, x.eventsError, x.changes.isPending, x.changes.error,
    ],
  )
  const decision = useGateDecision(repo, item.key, x.stream.reconnect, x.runId)
  const completed = item.status === 'completed' && !!item.scores
  const passed = gatePassed(x.events, item.audit)
  return (
    <Page fill className="flex flex-col gap-5 desk:overflow-y-auto 2xl:desk:overflow-hidden">
      <Header
        repo={repo}
        item={item}
        run={x.latestRun.data}
        passed={passed}
        onTrace={x.runId ? () => setTraceOpen(true) : undefined}
      />
      <RunHistory x={x} />
      <RunNotices events={x.runNoticeEvents} />
      <ExecutionSplitPane
        repo={repo}
        contextVisible={contextVisible}
        contextToggle={
          <RailToggle
            visible={contextVisible}
            label="work item context"
            controls={contextId}
            onToggle={() => setContextVisible((visible) => !visible)}
          />
        }
        pipeline={
          <Panel
            title="Pipeline"
            className="flex min-w-0 flex-col desk:max-h-[40vh] desk:min-h-0 lg:desk:max-h-none"
            bodyClassName="desk:min-h-0 desk:flex-1 desk:overflow-y-auto p-3"
            actions={
              item.progress ? (
                <span className="font-mono text-xs text-muted tabular-nums">
                  step {item.progress.step} of {item.progress.of}
                </span>
              ) : undefined
            }
          >
            {x.run.isPending && item.run_id ? (
              <p className="font-mono text-xs text-muted">Loading the run…</p>
            ) : cards.length === 0 ? (
              <p className="font-mono text-xs text-muted">Not started: the pipeline appears once the run starts.</p>
            ) : (
              <Stepper
                groups={x.groups}
                selectedId={shown?.id ?? null}
                waitingStep={waitingStep}
                hasWorkflowDefinition={x.hasWorkflowDefinition}
                onSelect={(c) => {
                  setSelectedId(c.id)
                  setClosed(false)
                }}
              />
            )}
          </Panel>
        }
        content={
          <Pane className="flex flex-col gap-5 desk:pr-1">
            {!atGate && <ReasonCallout item={item} />}
            {atGate && (
              <div ref={gateReviewRef} className="scroll-mt-4">
                <GateBanner ctx={ctx} decision={decision} repo={repo} itemKey={item.key} />
              </div>
            )}
            {item.waiting_for && item.waiting_for.kind !== 'gate' && <WaitingElsewhere item={item} />}
            <div ref={logRef} className="scroll-mt-4">
              <AnimatePresence initial={false} mode="popLayout">
                {shown && shown.status !== 'paused' ? (
                  <motion.div
                    key={shown.id}
                    initial={reduce ? false : { opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={reduce ? undefined : { opacity: 0, y: 8 }}
                    transition={medium}
                  >
                    <StepLog
                      card={shown}
                      events={x.events}
                      live={x.live && x.stream.live}
                      loading={x.eventsLoading}
                      onClose={() => {
                        setSelectedId(null)
                        setClosed(true)
                      }}
                    />
                  </motion.div>
                ) : !shown ? (
                  cards.length > 0 && (
                    <p
                      key="hint"
                      className="rounded-sm border border-dashed border-line px-4 py-6 text-center font-mono text-xs text-muted"
                    >
                      Select a step in the pipeline to see its log.
                    </p>
                  )
                ) : null}
              </AnimatePresence>
            </div>
            {shown && (
              <ChangedFiles
                repo={repo}
                itemKey={item.key}
                live={x.live}
                step={{
                  id: shown.id,
                  executions: stepChanges ?? [],
                  loading: x.changes.isPending,
                  error: x.changes.error,
                }}
              />
            )}
            <ExecutionDetails
              run={x.run.data}
              cards={cards}
              step={shown}
              loading={!!x.runId && x.run.isPending}
              error={x.run.isError ? x.run.error : undefined}
            />
          </Pane>
        }
        context={
          <aside
            id={contextId}
            aria-label="Work item context"
            hidden={!contextVisible}
            className={cn(
              'min-w-0 flex-col gap-5 lg:col-span-2 2xl:col-span-1 2xl:desk:min-h-0 2xl:desk:overflow-y-auto 2xl:desk:pr-1',
              contextVisible ? 'flex' : 'hidden',
            )}
          >
            {item.branch && (
              <ChangeAssessment
                assessment={x.assessment.data}
                loading={x.assessment.isPending}
                error={x.assessment.error}
                reviewScores={x.run.data?.review_scores}
              />
            )}
            {completed && item.scores && (
              <aside aria-label="Verification evidence">
                <Evidence scores={item.scores} onViewTests={setTestsGroup} />
              </aside>
            )}
            <Activity audit={item.audit ?? []} />
            <ChangedFiles repo={repo} itemKey={item.key} live={x.live} />
          </aside>
        }
      />

      {x.runId && (
        <TraceabilitySheet open={traceOpen} onOpenChange={setTraceOpen} runId={x.runId} events={x.events} />
      )}
      <ExecutedTestsSheet
        open={testsGroup !== null}
        onOpenChange={(open) => { if (!open) setTestsGroup(null) }}
        runId={x.runId}
        events={x.events}
        stepExecIds={x.run.data?.steps
          .filter((step) => ['shell', 'command', 'prompt'].includes(step.type))
          .map((step) => step.exec_id) ?? []}
        group={testsGroup ?? 'unit'}
      />
    </Page>
  )
}

/** Screens 4 and 4b: execution detail (/p/:repo/items/:key). */
export function ExecutionScreen() {
  const { repo = '', key = '' } = useParams()
  const mobile = useIsMobile()
  const x = useExecution(repo, key, { stream: !mobile })

  if (x.item.isPending) return <ScreenSkeleton />
  if (x.item.isError || !x.item.data) {
    return (
      <Page className="max-w-[640px]">
        <EmptyState
          title={`Can't load ${key}`}
          description={errorMessage(x.item.error)}
          action={
            <Button asChild variant="secondary">
              <Link to={projectPath(repo)}>Back to the queue</Link>
            </Button>
          }
        />
      </Page>
    )
  }
  return mobile
    ? <MobileExecution repo={repo} x={x} />
    : <Desktop key={`${repo}:${key}:${x.runId}`} repo={repo} x={x} />
}

export default ExecutionScreen
