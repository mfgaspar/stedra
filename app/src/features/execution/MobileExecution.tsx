import { ArrowLeftIcon } from '@radix-ui/react-icons'
import { motion, useReducedMotion } from 'motion/react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChangedFiles } from '@/features/files/ChangedFiles'
import { cn } from '@/lib/cn'
import { medium } from '@/lib/motion'
import { formatUsd, projectPath } from '@/shell/format'
import { Badge, Eyebrow, Field, Panel, STATUS_META, StatusBadge, Textarea, statusLabel } from '@/ui'
import { Activity } from './Activity'
import { ChangeAssessment } from './ChangeAssessment'
import { ExecutedTestsSheet } from './ExecutedTestsSheet'
import { Evidence } from './Evidence'
import { DiffValue, ReasonCallout } from './parts'
import type { TestGroup } from './testResults'
import { GateButtons, gateContext, QaDiff, Resolutions, ReviewDocLink, SkillsReview, useGateDecision } from './GateBanner'
import { ItemActions } from './ItemActions'
import { RunHistory } from './RunHistory'
import { RunNotices } from './RunNotices'
import { formatDuration } from './pipeline'
import type { Execution } from './useExecution'

/** Mobile detail (FR-09.2): back header, Q&A preview, vertical timeline, sticky gate bar. No log. */
export function MobileExecution({ repo, x }: { repo: string; x: Execution }) {
  const item = x.item.data!
  const run = x.run.data
  const reduce = useReducedMotion()
  const atGate = item.waiting_for?.kind === 'gate' && x.runId === x.latestRunId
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
  const [testsGroup, setTestsGroup] = useState<TestGroup | null>(null)

  return (
    <div className={cn('flex flex-col gap-4 px-4 py-4', atGate && 'pb-[calc(6rem+env(safe-area-inset-bottom))]')}>
      <header className="flex items-center gap-3">
        <Link
          to={projectPath(repo)}
          className="inline-flex min-h-11 items-center gap-2 rounded-control font-mono text-sm font-bold"
          aria-label={`Back to ${repo}`}
        >
          <ArrowLeftIcon /> {item.key}
        </Link>
        <StatusBadge status={item.archived ? 'archived' : item.status} />
        {item.archived && <span className="text-xs text-muted">Was {statusLabel(item.status)}</span>}
      </header>
      <h1 className="text-heading font-semibold break-words">{item.title}</h1>
      <RunHistory x={x} />
      <RunNotices events={x.runNoticeEvents} />
      <dl className="grid grid-cols-3 gap-3 font-mono text-xs">
        <div>
          <dt className="text-muted">agent</dt>
          <dd className="font-bold">{item.engine}</dd>
        </div>
        <div>
          <dt className="text-muted">cost</dt>
          <dd className="font-bold tabular-nums">{formatUsd(item.cost_usd)}</dd>
        </div>
        {completed && (
          <div>
            <dt className="text-muted">diff</dt>
            <dd className="font-bold tabular-nums">
              <DiffValue diff={item.diff} />
            </dd>
          </div>
        )}
      </dl>

      {!atGate && <ReasonCallout item={item} />}
      {!atGate && <ItemActions repo={repo} item={item} run={x.latestRun.data} size="md" authoring={false} />}

      {atGate && (
        <section aria-label="Gate review" className="flex flex-col gap-3 rounded-sm border border-attention-ink bg-attention-tint p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Eyebrow as="h2">{ctx.stepId}</Eyebrow>
            {ctx.onReject && <Badge variant="attention">on_reject: {ctx.onReject}</Badge>}
          </div>
          {ctx.stepId === 'skills-gate' ? (
            <>
              <p className="text-sm">Review the suggested skills. Only checked skills will be installed into this worktree.</p>
              <SkillsReview ctx={ctx} decision={decision} />
            </>
          ) : (
            <>
              {ctx.message && <p className="text-sm">{ctx.message}</p>}
              <ReviewDocLink ctx={ctx} repo={repo} itemKey={item.key} />
              <Resolutions ctx={ctx} />
              <QaDiff ctx={ctx} repo={repo} itemKey={item.key} />
            </>
          )}
          <Field label={ctx.stepId === 'skills-gate' ? 'Decision note' : ctx.kind.noteLabel} hint="Optional.">
            <Textarea
              rows={2}
              value={decision.note}
              onChange={(e) => decision.setNote(e.target.value)}
              disabled={!decision.approve.allowed}
              className="bg-card"
            />
          </Field>
        </section>
      )}

      {completed && item.scores && (
        <Evidence scores={item.scores} onViewTests={setTestsGroup} />
      )}
      {item.branch && (
        <ChangeAssessment
          assessment={x.assessment.data}
          loading={x.assessment.isPending}
          error={x.assessment.error}
          reviewScores={x.run.data?.review_scores}
        />
      )}

      <Panel title="Timeline">
        <ol className="relative flex flex-col gap-3 border-l border-line pl-4" aria-label="Pipeline">
          {x.groups.flatMap((g) =>
            g.cards.map((c, i) => (
              <motion.li
                key={c.id}
                data-step={c.id}
                className="relative"
                initial={reduce ? false : { opacity: 0, x: -6 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ ...medium, delay: reduce ? 0 : i * 0.02 }}
              >
                <span
                  aria-hidden
                  className={cn(
                    'absolute top-1.5 -left-[21px] size-2 rounded-[1px]',
                    STATUS_META[c.status].marker,
                  )}
                />
                {i === 0 && <p className="mb-1 font-mono text-caption font-semibold text-muted uppercase">{g.label}</p>}
                <div className={cn('flex items-center justify-between gap-2', ctx.stepId === c.id && atGate && 'font-bold')}>
                  <span className="min-w-0 truncate font-mono text-xs">
                    {c.id}
                    {c.durationMs !== null && <span className="ml-2 text-muted">{formatDuration(c.durationMs)}</span>}
                  </span>
                  <StatusBadge status={c.status} />
                </div>
              </motion.li>
            )),
          )}
        </ol>
      </Panel>

      <ChangedFiles repo={repo} itemKey={item.key} live={x.live} />
      <Activity audit={item.audit ?? []} />

      {atGate && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-card px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
          <GateButtons decision={decision} options={ctx.options} skills={ctx.skills} skillsGate={ctx.stepId === 'skills-gate'} fullWidth />
        </div>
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
    </div>
  )
}
