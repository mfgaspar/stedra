import { DesktopIcon, DotsVerticalIcon } from '@radix-ui/react-icons'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { stringify } from 'yaml'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import { useConn, useDeleteServerWorkflow, usePublishServerWorkflow, useServerWorkflow, useServerWorkflows, validateWorkflow } from '@/api/queries'
import type { ValidatedWorkflow, WorkflowSummary } from '@/api/types'
import { Breadcrumb } from '@/shell/Breadcrumb'
import { Page } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import {
  Badge,
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  EmptyState,
  ErrorNote,
  Eyebrow,
  IconButton,
  Panel,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Skeleton,
  Spinner,
  Tip,
  ToggleGroup,
  ToggleGroupItem,
  toast,
} from '@/ui'
import { findStep, readableDefinition } from './graph'
import { HooksPanel, InputsPanel } from './InputsPanel'
import { StepInspector } from './StepInspector'
import { WorkflowGraph } from './WorkflowGraph'
import { WorkflowSplitPane } from './WorkflowSplitPane'

const YamlEditor = lazy(() => import('./YamlEditor'))

type Mode = 'split' | 'yaml'
const MODES: { value: Mode; label: string }[] = [
  { value: 'split', label: 'Split View' },
  { value: 'yaml', label: 'YAML Editor' },
]

const sourceLabel = (s: string) => (s === 'builtin' ? 'built-in' : 'installed on the server')

/** Server-wide workflow YAML authoring, with a read-only graph preview. */
export function WorkflowsScreen() {
  const isMobile = useIsMobile()
  if (isMobile) {
    return (
      <Page>
        <EmptyState
          icon={<DesktopIcon />}
          title="The workflow builder is on the desktop"
          description="Open it on a wider screen to edit workflow YAML and preview its steps."
        />
      </Page>
    )
  }
  return <WorkflowsDesktop />
}

function WorkflowsDesktop() {
  const [params, setParams] = useSearchParams()
  const { can } = useCan()
  const admin = can('admin')
  const { conn } = useConn()
  const api = conn?.api
  const list = useServerWorkflows()
  const publish = usePublishServerWorkflow()
  const remove = useDeleteServerWorkflow()
  const workflows = list.data ?? []
  const mode: Mode = params.get('mode') === 'yaml' ? 'yaml' : 'split'
  const wanted = params.get('workflow')
  const workflowId =
    wanted ?? workflows.find((w) => w.id === 'automated')?.id ?? workflows.find((w) => !w.error)?.id ?? workflows[0]?.id
  const stepId = params.get('step')
  const detail = useServerWorkflow(workflowId)
  const [draft, setDraft] = useState<{ id: string; text: string; revision: string } | null>(null)
  const [preview, setPreview] = useState<{ id: string; text: string; result: ValidatedWorkflow } | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [previewChecking, setPreviewChecking] = useState(false)
  const [stage, setStage] = useState<'idle' | 'validating' | 'publishing' | 'saved'>('idle')
  const [saveError, setSaveError] = useState<string | null>(null)
  const [pendingWorkflow, setPendingWorkflow] = useState<string | null>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const update = (patch: Record<string, string | null>) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        for (const [k, v] of Object.entries(patch)) {
          if (v === null) next.delete(k)
          else next.set(k, v)
        }
        return next
      },
      { replace: true },
    )

  const definition = detail.data?.definition
  const fallbackYaml = useMemo(() => (definition ? stringify(readableDefinition(definition), { lineWidth: 100 }) : ''), [definition])
  const originalYaml = detail.data?.yaml ?? fallbackYaml
  const yamlText = draft && draft.id === workflowId ? draft.text : originalYaml
  const dirty = !!draft && draft.id === workflowId && draft.text !== originalYaml
  const editable = admin.allowed && detail.data?.yaml !== undefined && detail.data.revision !== undefined
  const previewResult = preview?.id === workflowId ? preview : null
  const previewCurrent = previewResult?.text === yamlText
  const shown = previewResult?.result ?? (detail.data ? {
    definition: detail.data.definition,
    effective_hooks: detail.data.effective_hooks,
  } : null)
  const shownWorkflow = detail.data && shown ? { ...detail.data, ...shown } : null
  const shownDefinition = shown?.definition
  const selected = shownDefinition ? findStep(shownDefinition.steps, stepId) : null
  const summary = workflows.find((w) => w.id === workflowId)
  const busy = stage === 'validating' || stage === 'publishing' || remove.isPending
  const deletable = admin.allowed && detail.data?.source === 'user' && !!detail.data.revision

  useEffect(() => {
    if (!dirty || !editable || !api || !workflowId) {
      return
    }
    const controller = new AbortController()
    const text = yamlText
    const timer = window.setTimeout(async () => {
      setPreviewChecking(true)
      try {
        const result = await validateWorkflow(api, text, controller.signal)
        if (!controller.signal.aborted) {
          setPreview({ id: workflowId, text, result })
          setPreviewError(null)
        }
      } catch (error) {
        if (!controller.signal.aborted) setPreviewError(errorMessage(error))
      } finally {
        if (!controller.signal.aborted) setPreviewChecking(false)
      }
    }, 700)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [api, dirty, editable, workflowId, yamlText])

  const edit = (text: string) => {
    if (!workflowId || !detail.data?.revision) return
    setDraft(text === originalYaml ? null : {
      id: workflowId,
      text,
      revision: draft?.id === workflowId ? draft.revision : detail.data.revision,
    })
    setSaveError(null)
    setPreviewError(null)
    setPreviewChecking(false)
    setStage('idle')
  }

  const selectWorkflow = (id: string) => {
    if (dirty) setPendingWorkflow(id)
    else update({ workflow: id, step: null })
  }

  const save = async () => {
    if (!editable || !dirty || !workflowId || !draft) return
    if (!api) {
      setSaveError('No server connection')
      return
    }
    setSaveError(null)
    setStage('validating')
    try {
      await validateWorkflow(api, draft.text)
      setStage('publishing')
      const saved = await publish.mutateAsync(
        detail.data?.source === 'builtin'
          ? { kind: 'copy', yaml: draft.text, basedOn: workflowId }
          : { kind: 'update', yaml: draft.text, id: workflowId, revision: draft.revision },
      )
      setDraft(null)
      setPreview(null)
      setPreviewError(null)
      setStage('saved')
      toast({ variant: 'success', title: 'Saved successfully', description: `${saved.definition.workflow.name} is published.` })
      if (saved.id !== workflowId) update({ workflow: saved.id, step: null })
    } catch (error) {
      setSaveError(errorMessage(error))
      setStage('idle')
    }
  }

  const deleteWorkflow = async () => {
    if (!deletable || !workflowId || !detail.data?.revision) return
    setDeleteError(null)
    try {
      await remove.mutateAsync({ id: workflowId, revision: detail.data.revision })
      setDeleteOpen(false)
      setDraft(null)
      setPreview(null)
      setPreviewError(null)
      setSaveError(null)
      setStage('idle')
      update({ workflow: workflows.find((w) => w.id !== workflowId && !w.error)?.id ?? null, step: null })
      toast({ variant: 'success', title: 'Workflow deleted', description: `${summary?.name ?? workflowId} was removed from the server.` })
    } catch (error) {
      setDeleteError(errorMessage(error))
    }
  }

  return (
    <Page fill className="flex flex-col gap-4">
      <Breadcrumb trail={[{ label: 'Workflows' }]} />
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1.5">
          <Eyebrow>Admin · Workflow builder</Eyebrow>
          <h1 className="flex flex-wrap items-center gap-3 text-heading font-semibold">
            <span className="truncate">{summary?.name ?? definition?.workflow.name ?? 'Workflows'}</span>
            <Badge variant="outline">{!admin.allowed ? 'Read-only' : detail.data?.source === 'builtin' ? 'Built-in' : 'Installed'}</Badge>
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <WorkflowSelect
            workflows={workflows}
            value={workflowId}
            loading={list.isPending}
            onChange={selectWorkflow}
            disabled={busy}
          />
          <ToggleGroup aria-label="View" value={mode} onValueChange={(m) => update({ mode: m === 'split' ? null : m })}>
            <Tip content="Visual editing isn't ready yet. Use YAML with the graph preview.">
              <ToggleGroupItem value="visual" disabled>Visual Builder</ToggleGroupItem>
            </Tip>
            {MODES.map((m) => (
              <ToggleGroupItem key={m.value} value={m.value}>
                {m.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <Tip content={!admin.allowed ? admin.reason : !editable ? 'This server does not support YAML publishing' : undefined}>
            <Button variant="primary" className="h-11 py-0" disabled={!editable || !dirty || busy} loading={busy} onClick={() => void save()}>
              {detail.data?.source === 'builtin' ? 'Save as new workflow' : 'Save & Publish'}
            </Button>
          </Tip>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton variant="secondary" className="size-11" aria-label="Workflow actions" disabled={busy || !detail.data}>
                <DotsVerticalIcon aria-hidden="true" />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem variant="danger" disabled={!deletable} onSelect={() => { setDeleteError(null); setDeleteOpen(true) }}>
                Delete from server
              </DropdownMenuItem>
              {!deletable && (
                <p className="px-3 py-2 font-mono text-xs text-muted">
                  {detail.data?.source === 'builtin' ? 'Built-in workflows cannot be deleted.' : admin.reason ?? 'This workflow cannot be deleted.'}
                </p>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>

      <div className="flex flex-wrap items-center gap-3 font-mono text-xs text-muted">
        <Link to="/documentation?section=workflows" className="underline underline-offset-2 hover:text-ink">Workflow YAML guide</Link>
        {detail.data?.source === 'builtin' && admin.allowed && (
          <span>To publish a copy, change both workflow.id and workflow.name in YAML.</span>
        )}
        {!admin.allowed && <span>{admin.reason}</span>}
        {admin.allowed && !editable && detail.data && <span>This server does not support YAML publishing.</span>}
        <span role="status" className="ml-auto">
          {stage === 'validating' ? 'Validating workflow…' :
            stage === 'publishing' ? 'Publishing workflow…' :
              stage === 'saved' ? 'Saved successfully' :
                previewChecking ? 'Validating preview…' :
                  dirty ? (previewCurrent && !previewError ? 'Preview matches YAML · Unsaved changes' : 'Last valid preview · Unsaved changes') :
                    'Published workflow'}
        </span>
      </div>
      {(saveError || previewError) && (
        <ErrorNote>
          <span className="block font-semibold">{saveError ? "Couldn't publish workflow" : 'Invalid workflow YAML'}</span>
          <span className="block whitespace-pre-wrap font-mono text-xs">{saveError ?? previewError}</span>
        </ErrorNote>
      )}

      {list.isError ? (
        <Panel title="Can't load the workflows">
          <div className="flex flex-col items-start gap-3">
            <ErrorNote className="font-mono">{errorMessage(list.error)}</ErrorNote>
            <Button variant="secondary" size="sm" loading={list.isFetching} onClick={() => void list.refetch()}>
              Try again
            </Button>
          </div>
        </Panel>
      ) : !workflowId && !list.isPending ? (
        <EmptyState title="No workflows" description="This server has no built-in or installed workflows." />
      ) : detail.isError ? (
        <Panel title="Can't load this workflow">
          <div className="flex flex-col items-start gap-3">
            <ErrorNote className="font-mono">{errorMessage(detail.error)}</ErrorNote>
            <Button variant="secondary" size="sm" loading={detail.isFetching} onClick={() => void detail.refetch()}>
              Try again
            </Button>
          </div>
        </Panel>
      ) : !detail.data || !definition ? (
        <div role="status" aria-label="Loading the workflow" className="grid grid-cols-[1fr_360px] gap-4">
          <Skeleton className="h-[560px]" />
          <Skeleton className="h-[560px]" />
        </div>
      ) : (
        <>
          {summary?.error && (
            <p role="alert" className="rounded-sm bg-critical-surface px-3 py-2 font-mono text-xs text-critical-ink">
              {summary.error}
            </p>
          )}
          <WorkflowSplitPane
            mode={mode}
            graph={shownDefinition && (
              <Panel
                title="Graph preview"
                flush
                className="lg:desk:flex lg:desk:min-h-0 lg:desk:flex-col"
                actions={<span className="font-mono text-xs text-muted">{shownDefinition.steps.length} top-level steps</span>}
                bodyClassName="h-[calc(100dvh-300px)] min-h-[480px] overflow-auto lg:desk:h-auto lg:desk:min-h-0 lg:desk:flex-1"
              >
                <WorkflowGraph
                  steps={shownDefinition.steps}
                  selectedId={selected?.id ?? null}
                  onSelect={(id) => update({ step: id === selected?.id ? null : id })}
                />
              </Panel>
            )}
            editor={<Panel
                title="YAML"
                flush
                className="lg:desk:flex lg:desk:min-h-0 lg:desk:flex-col"
                actions={<span className="font-mono text-xs text-muted">schema {shownDefinition?.schema_version}</span>}
                bodyClassName="h-[calc(100dvh-300px)] min-h-[480px] overflow-hidden rounded-b-sm bg-canvas lg:desk:h-auto lg:desk:min-h-0 lg:desk:flex-1"
              >
                <Suspense
                  fallback={
                    <div className="flex h-full items-center justify-center gap-2 font-mono text-xs text-term-system">
                      <Spinner /> Loading the editor…
                    </div>
                  }
                >
                  <YamlEditor value={yamlText} onChange={edit} readOnly={!editable || busy} highlightId={selected?.id ?? null} />
                </Suspense>
            </Panel>}
            inspector={<>
              {shownWorkflow && <StepInspector step={selected} workflow={shownWorkflow} />}
              {shownDefinition && <InputsPanel inputs={shownDefinition.inputs} />}
              {shown && <HooksPanel hooks={shown.effective_hooks} />}
            </>}
          />
        </>
      )}
      <Dialog open={pendingWorkflow !== null} onOpenChange={(open) => { if (!open) setPendingWorkflow(null) }}>
        <DialogContent title="Discard YAML changes?" description="Switching workflows will discard the unpublished YAML changes.">
          <DialogFooter>
            <DialogClose asChild><Button variant="tertiary">Keep editing</Button></DialogClose>
            <Button variant="primary" onClick={() => {
              if (pendingWorkflow) update({ workflow: pendingWorkflow, step: null })
              setPendingWorkflow(null)
              setDraft(null)
              setPreview(null)
              setPreviewError(null)
              setSaveError(null)
              setStage('idle')
            }}>Discard and switch</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={deleteOpen} onOpenChange={(open) => { if (!open && !remove.isPending) { setDeleteOpen(false); setDeleteError(null) } }}>
        <DialogContent
          title={`Delete ${summary?.name ?? workflowId ?? 'workflow'} from server?`}
          description="This removes the installed workflow from the server. Built-in workflows are never deleted."
        >
          {dirty && <p className="mt-3 text-sm text-muted">Your unpublished YAML changes will be discarded.</p>}
          {deleteError && <ErrorNote>{deleteError}</ErrorNote>}
          <DialogFooter>
            <Button variant="tertiary" disabled={remove.isPending} onClick={() => setDeleteOpen(false)}>Cancel</Button>
            <Button variant="danger" disabled={!deletable} loading={remove.isPending} onClick={() => void deleteWorkflow()}>
              Delete from server
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Page>
  )
}

function WorkflowSelect({
  workflows,
  value,
  loading,
  disabled,
  onChange,
}: {
  workflows: WorkflowSummary[]
  value: string | undefined
  loading: boolean
  disabled: boolean
  onChange: (id: string) => void
}) {
  const current = workflows.find((w) => w.id === value)
  return (
    <Select value={value ?? ''} onValueChange={onChange} disabled={loading || disabled || !workflows.length}>
      <SelectTrigger aria-label="Workflow" className="w-[340px]">
        {current ? (
          <span className="flex min-w-0 items-center gap-2">
            <span className="truncate">{current.name}</span>
            <span className="shrink-0 text-muted">v{current.version}</span>
          </span>
        ) : (
          <SelectValue placeholder={loading ? 'Loading…' : 'Choose a workflow'} />
        )}
      </SelectTrigger>
      <SelectContent>
        {workflows.map((w) => (
          <SelectItem key={w.id} value={w.id} disabled={!!w.error}>
            <span className="flex items-center gap-2">
              <span>{w.name}</span>
              <span className="text-muted">v{w.version}</span>
              <span className="text-muted">· {sourceLabel(w.source)}</span>
              {w.shadowed && <span className="text-muted">· shadowed</span>}
            </span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

export default WorkflowsScreen
