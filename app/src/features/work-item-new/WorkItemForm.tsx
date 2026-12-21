import { ExclamationTriangleIcon } from '@radix-ui/react-icons'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useCan } from '@/api/access'
import { useCreateWorkItem, useEditWorkItem, useRepoSettings, useWorkflow, useWorkflows } from '@/api/queries'
import type {
  Engine,
  NewWorkItemBody,
  Priority,
  WorkflowSummary,
  WorkItem,
  WorkItemInputs,
  WorkItemType,
} from '@/api/types'
import { useDateRange } from '@/shell/dateRange'
import { projectPath } from '@/shell/format'
import { workflowSupportsItemType } from '@/features/workflows/workItemScope'
import {
  Button,
  Dialog,
  DialogContent,
  DialogFooter,
  Field,
  Input,
  Panel,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  Switch,
  Textarea,
  Tip,
  ToggleGroup,
  ToggleGroupItem,
  toast,
} from '@/ui'
import { WorkItemDraft, type DraftProposal } from './WorkItemDraft'
import {
  ENGINES,
  FALLBACK_INPUTS,
  NO_TEST_COMMAND,
  PIPELINE_INPUTS,
  PRIORITIES,
  TYPE_META,
  type PipelineInput,
} from './meta'

export interface WorkItemFormProps {
  repo: string
  /** Edit mode: the pending item to change (prefills the form; one Save action). */
  item?: WorkItem
}

interface Errors {
  title?: string
  spec?: string
}

/** The Create tab's form, and the edit form for a pending item. */
export function WorkItemForm({ repo, item }: WorkItemFormProps) {
  const navigate = useNavigate()
  const range = useDateRange()
  const { can } = useCan()
  const access = can('work', repo)
  const settings = useRepoSettings(repo)
  const workflows = useWorkflows(repo)
  const create = useCreateWorkItem(repo)
  const edit = useEditWorkItem(repo)
  const editing = !!item

  const [type, setType] = useState<WorkItemType>(item?.type ?? 'feature')
  const [title, setTitle] = useState(item?.title ?? '')
  const [spec, setSpec] = useState(item?.spec ?? '')
  const [confirmedDraft, setConfirmedDraft] = useState<DraftProposal | null>(null)
  const [pendingType, setPendingType] = useState<WorkItemType | null>(null)
  const [draftHasActivity, setDraftHasActivity] = useState(false)
  const [engine, setEngine] = useState<Engine>(item?.engine ?? 'auto')
  const [priority, setPriority] = useState<Priority>(item?.priority ?? 'P2')
  const [inputs, setInputs] = useState<WorkItemInputs>(item?.inputs ?? {})
  /** The project's workflow for a type (Project settings), else the built-in default. */
  const defaultFor = (t: WorkItemType) =>
    (t === 'bug' ? settings.data?.bug_workflow : settings.data?.feature_workflow) ?? TYPE_META[t].workflow
  /** Null: follow the type's default workflow. Undefined: not chosen here yet (an edited item keeps its own). */
  const [chosen, setPicked] = useState<string | null | undefined>(item ? undefined : null)
  const picked = chosen !== undefined ? chosen : item && item.workflow !== defaultFor(item.type) ? item.workflow : null
  const [errors, setErrors] = useState<Errors>({})
  const [pending, setPending] = useState<'create' | 'start' | 'save' | null>(null)

  const meta = TYPE_META[type]
  const typeDefault = defaultFor(type)
  const workflow = picked ?? typeDefault
  const choices = useMemo(
    () => workflowChoices(workflows.data, typeDefault, editing ? picked : null, type),
    [workflows.data, typeDefault, editing, picked, type],
  )
  const workflowName = choices.find((w) => w.id === workflow)?.name ?? (workflow === meta.workflow ? meta.workflowName : workflow)
  const definition = useWorkflow(repo, workflow)
  const declared: PipelineInput[] = useMemo(() => {
    const defined = definition.data?.definition.inputs
    if (!defined) return workflow === meta.workflow ? FALLBACK_INPUTS[type] : []
    return PIPELINE_INPUTS.map((p) => p.key).filter((k) => k in defined)
  }, [definition.data, type, workflow, meta.workflow])

  // The workflow runs the repo's tests (it declares test_command): the server refuses to start it without one.
  const runsTests = definition.data ? 'test_command' in definition.data.definition.inputs : workflow === 'bugfix'
  const noTestCommand = runsTests && settings.isSuccess && !settings.data.test_command?.trim()
  const defaultEngine = settings.data?.default_engine
  const startBlocked = !access.allowed ? access.reason : noTestCommand ? NO_TEST_COMMAND : null

  function validate(): boolean {
    if (!editing) return confirmedDraft !== null
    const next: Errors = {}
    if (!title.trim()) next.title = 'Give it a title'
    if (!spec.trim()) next.spec = 'Describe the work: the specification or acceptance criteria'
    setErrors(next)
    if (next.title) document.getElementById(titleId)?.focus()
    else if (next.spec) document.getElementById(specId)?.focus()
    return !next.title && !next.spec
  }

  function body(): Omit<NewWorkItemBody, 'start'> {
    const sent: WorkItemInputs = {}
    for (const k of declared) sent[k] = !!inputs[k]
    return {
      type,
      title: editing ? title.trim() : confirmedDraft?.title ?? '',
      spec: editing ? spec : confirmedDraft?.spec ?? '',
      priority,
      ...(item ? { start_mode: item.start_mode } : {}),
      engine,
      ...(workflow !== typeDefault || item ? { workflow } : {}),
      ...(declared.length ? { inputs: sent } : {}),
    }
  }

  const itemPath = (key: string) => projectPath(repo, `items/${encodeURIComponent(key)}`)

  async function submit(action: 'create' | 'start') {
    if (!validate()) return
    setPending(action)
    try {
      const created = await create.mutateAsync({
        ...body(),
        queued: false,
        start_mode: 'manual',
        start: action === 'start',
      })
      if (created.start_error) {
        toast({ variant: 'error', title: `${created.key} created, but it didn't start`, description: created.start_error })
        navigate(itemPath(created.key))
        return
      }
      toast({ variant: 'success', title: `${created.key} created` })
      navigate(action === 'start' ? itemPath(created.key) : projectPath(repo) + range.search)
    } catch {
      // The mutation cache toasts the server's detail.
    } finally {
      setPending(null)
    }
  }

  async function save() {
    if (!item || !validate()) return
    setPending('save')
    try {
      await edit.mutateAsync({ key: item.key, body: body() })
      toast({ variant: 'success', title: `${item.key} saved` })
      navigate(itemPath(item.key))
    } catch {
      // Toasted by the mutation cache.
    } finally {
      setPending(null)
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (editing) void save()
    else if (!startBlocked) void submit('start')
  }

  const uid = useId()
  const titleId = `title-${uid}`
  const specId = `spec-${uid}`
  const busy = pending !== null

  function applyTypeChange(next: WorkItemType) {
    setType(next)
    setPicked(null)
    setConfirmedDraft(null)
    setDraftHasActivity(false)
    setPendingType(null)
  }

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-2 lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="flex min-w-0 flex-col gap-2 lg:col-start-1 lg:row-start-1">
        <span id={`type-${uid}`} className="font-mono text-xs font-semibold text-ink">
          Type
        </span>
        <ToggleGroup
          aria-labelledby={`type-${uid}`}
          value={type}
          onValueChange={(v) => {
            if (v !== 'feature' && v !== 'bug') return
            if (v === type) return
            if (editing) {
              setType(v)
              setConfirmedDraft(null)
            } else if (draftHasActivity || chosen !== null) {
              setPendingType(v)
            } else {
              applyTypeChange(v)
            }
          }}
          className="self-start"
        >
          <ToggleGroupItem value="feature">Feature</ToggleGroupItem>
          <ToggleGroupItem value="bug">Bug</ToggleGroupItem>
        </ToggleGroup>
        <TypeHelper type={type} />
        {!editing && (
          <Dialog open={pendingType !== null} onOpenChange={(open) => !open && setPendingType(null)}>
            <DialogContent
              title={`Switch to ${pendingType ? TYPE_META[pendingType].label : 'another type'}?`}
              description={`Switching from ${meta.label} to ${pendingType ? TYPE_META[pendingType].label : 'another type'} will discard the current chat and workflow selection.`}
              size="sm"
            >
              <DialogFooter>
                <Button type="button" variant="secondary" onClick={() => setPendingType(null)}>
                  Cancel
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  onClick={() => {
                    if (!pendingType) return
                    applyTypeChange(pendingType)
                  }}
                >
                  Switch to {pendingType ? TYPE_META[pendingType].label : 'new type'}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        )}
      </div>

      <Field
        className="min-w-0 lg:col-start-1 lg:row-start-2"
        label="Workflow"
        hint={choices.find((w) => w.id === workflow)?.description?.trim() || undefined}
      >
        <Select value={workflow} onValueChange={(v) => setPicked(v === typeDefault ? null : v)}>
          <SelectTrigger>
            <span className="truncate">
              {workflowName} <span className="font-mono text-xs text-muted">({workflow})</span>
            </span>
          </SelectTrigger>
          <SelectContent>
            {choices.map((w) => (
              <SelectItem key={w.id} value={w.id}>
                {w.name} <span className="font-mono text-xs text-muted">({w.id}){w.id === typeDefault ? ' · project default' : ''}</span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>

      {noTestCommand && (
        <div className="min-w-0 lg:col-start-1">
          <NoTestCommandCallout repo={repo} />
        </div>
      )}

      {editing ? <>
      <Field className="min-w-0 lg:col-start-1" label="Title" required error={errors.title} id={titleId}>
        <Input
          value={title}
          onChange={(e) => {
            setTitle(e.target.value)
            if (errors.title) setErrors((x) => ({ ...x, title: undefined }))
          }}
          placeholder={type === 'feature' ? 'Password reset by email' : 'Checkout crashes when the cart is empty'}
          autoComplete="off"
        />
      </Field>

      <Field
        className="min-w-0 lg:col-start-1"
        label="Specification / Acceptance Criteria"
        required
        error={errors.spec}
        id={specId}
        hint="Sent as inputs.spec. Markdown is fine: what to build, the constraints, how to tell it's done."
      >
        <Textarea
          value={spec}
          onChange={(e) => {
            setSpec(e.target.value)
            if (errors.spec) setErrors((x) => ({ ...x, spec: undefined }))
          }}
          rows={6}
          className="h-[clamp(6.5rem,16vh,22rem)] min-h-24 leading-relaxed"
          placeholder={
            type === 'feature'
              ? '## Goal\n\n## Acceptance criteria\n- …'
              : '## Steps to reproduce\n\n## Expected\n\n## Actual'
          }
        />
      </Field>
      </> : (
        <WorkItemDraft
          key={type}
          repo={repo}
          type={type}
          onConfirmed={setConfirmedDraft}
          onActivityChange={setDraftHasActivity}
        />
      )}

      {/* Keep the panel out of grid sizing so its height cannot push later fields down. */}
      <div className="lg:relative lg:col-start-2 lg:row-start-2 lg:h-0">
        <Panel
          className="lg:absolute lg:left-0 lg:top-6 lg:w-full"
          title="Execution parameters"
          bodyClassName="flex flex-col gap-1"
        >
          <Field label="Coding Agent">
            <Select value={engine} onValueChange={(v) => setEngine(v as Engine)}>
              <SelectTrigger />
              <SelectContent>
                {ENGINES.map((e) => (
                  <SelectItem key={e.value} value={e.value}>
                    {e.value === 'auto' && defaultEngine ? `auto (Project default: ${defaultEngine})` : e.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>

          <Field label="Priority">
            <Select value={priority} onValueChange={(v) => setPriority(v as Priority)}>
              <SelectTrigger />
              <SelectContent>
                {PRIORITIES.map((p) => (
                  <SelectItem key={p.value} value={p.value}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>

          <fieldset className="flex flex-col gap-3 border-t border-line pt-4">
            <legend className="sr-only">Pipeline inputs</legend>
            <p aria-hidden className="font-mono text-xs font-semibold text-ink">
              Pipeline inputs
            </p>
            {declared.length === 0 ? (
              <p className="text-xs text-muted">
                The <span className="font-mono">{workflow}</span> workflow takes no switches.
              </p>
            ) : (
              PIPELINE_INPUTS.filter((p) => declared.includes(p.key)).map((p) => (
                <Field key={p.key} inline label={p.key} hint={p.description}>
                  <Switch
                    checked={!!inputs[p.key]}
                    onCheckedChange={(on) => setInputs((x) => ({ ...x, [p.key]: on }))}
                  />
                </Field>
              ))
            )}
          </fieldset>
        </Panel>
      </div>

      <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-2 lg:col-span-2">
        {editing ? (
          <Tip content={access.allowed ? undefined : (access.reason ?? undefined)}>
            <Button type="submit" variant="primary" loading={pending === 'save'} disabled={!access.allowed || busy}>
              Save changes
            </Button>
          </Tip>
        ) : (
          <>
            <Tip content={access.allowed ? undefined : (access.reason ?? undefined)}>
              <Button
                variant="secondary"
                loading={pending === 'create'}
                disabled={!access.allowed || busy || !confirmedDraft}
                onClick={() => void submit('create')}
              >
                Add only
              </Button>
            </Tip>
            <Tip content={startBlocked ?? undefined}>
              <Button type="submit" variant="primary" loading={pending === 'start'} disabled={!!startBlocked || busy || !confirmedDraft}>
                Add and start
              </Button>
            </Tip>
          </>
        )}
      </div>
    </form>
  )
}

/** Branch label for the chosen type, crossfading on change. */
function TypeHelper({ type }: { type: WorkItemType }) {
  const reduce = useReducedMotion()
  const meta = TYPE_META[type]
  return (
    <div aria-live="polite">
      <AnimatePresence mode="wait" initial={false}>
        <motion.p
          key={type}
          data-testid="type-helper"
          initial={reduce ? false : { opacity: 0, y: 2 }}
          animate={{ opacity: 1, y: 0 }}
          exit={reduce ? undefined : { opacity: 0, y: -2 }}
          transition={{ duration: 0.15, ease: [0.4, 0, 0.2, 1] }}
          className="text-xs text-muted"
        >
          Branch label <code className="rounded-sm bg-neutral-tint px-1 font-mono text-ink">{meta.prefix}</code> ·
          branches follow compose&apos;s <span className="font-mono">NNN-name</span> scheme; the prefix is a label.
        </motion.p>
      </AnimatePresence>
    </div>
  )
}

/**
 * Workflows compatible with the selected type. Older servers without type metadata are treated
 * as compatible with both; retain an unavailable selected workflow only when its type is unknown.
 */
export function workflowChoices(
  all: WorkflowSummary[] | undefined,
  fallback: string,
  picked: string | null,
  type: WorkItemType,
): Pick<WorkflowSummary, 'id' | 'name' | 'description'>[] {
  const eligible = (w: WorkflowSummary) =>
    !w.error &&
    (w.work_item ?? w.id === fallback) &&
    workflowSupportsItemType(w, type)
  const listed = (all ?? []).filter(eligible)
  const ids = new Set(listed.map((w) => w.id))
  const out: Pick<WorkflowSummary, 'id' | 'name' | 'description'>[] = [...listed]
  const knownFallback = all?.find((w) => w.id === fallback)
  if (!ids.has(fallback) && (!knownFallback || eligible(knownFallback))) {
    out.unshift({ id: fallback, name: TYPE_META_NAME[fallback] ?? fallback, description: '' })
  }
  const knownPicked = picked && all?.find((w) => w.id === picked)
  if (
    picked &&
    !ids.has(picked) &&
    picked !== fallback &&
    (!knownPicked || eligible(knownPicked))
  ) {
    out.push({ id: picked, name: picked, description: '' })
  }
  return out.sort((a, b) => (a.id === fallback ? -1 : b.id === fallback ? 1 : 0))
}

const TYPE_META_NAME: Record<string, string> = Object.fromEntries(
  Object.values(TYPE_META).map((m) => [m.workflow, m.workflowName]),
)

function NoTestCommandCallout({ repo }: { repo: string }) {
  return (
    <div
      role="note"
      className="flex items-start gap-3 rounded-sm border border-attention-ink/30 bg-attention-tint px-4 py-3 text-sm text-attention-ink"
    >
      <ExclamationTriangleIcon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <p>
        {NO_TEST_COMMAND}.{' '}
        <Link to={projectPath(repo, 'settings')} className="font-mono text-xs font-semibold underline underline-offset-2">
          Repo settings
        </Link>
      </p>
    </div>
  )
}
