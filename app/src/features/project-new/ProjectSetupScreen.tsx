import { engineChoices } from '@/api/engines'
import * as RadioGroupPrimitive from '@radix-ui/react-radio-group'
import { ArrowLeftIcon, RocketIcon } from '@radix-ui/react-icons'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import {
  useBacklog,
  useBacklogProviders,
  useImportWorkItems,
  usePutRepoSettings,
  useRepoSettings,
  useWorkflow,
  useWorkflows,
} from '@/api/queries'
import type {
  BacklogProvider,
  Engine,
  ImportItemSettings,
  RepoSettings,
  RepoSettingsBody,
  WorkflowStepDef,
  WorkflowSummary,
} from '@/api/types'
import { cn } from '@/lib/cn'
import { projectPath } from '@/shell/format'
import { Page } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
  Eyebrow,
  Field,
  Input,
  Panel,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  Skeleton,
  Table,
  TBody,
  Td,
  Th,
  THead,
  Tip,
  Tr,
  toast,
} from '@/ui'
import { NOT_CONNECTED, noBacklog } from '@/features/work-item-new/meta'
import { BacklogItemSettings } from '@/features/work-item-new/BacklogItemSettings'
import { DEFAULT_WORKFLOW, WorkflowField } from '@/features/settings/WorkflowField'
import { StepTransition, WizardOnMobile, WizardSteps } from './WizardSteps'

export const PROVIDERS: { id: BacklogProvider; name: string; blurb: string }[] = [
  { id: 'jira', name: 'Jira Cloud', blurb: 'Issues from a Jira board' },
  { id: 'azure_devops', name: 'Azure DevOps', blurb: 'Work items from a Boards project' },
  { id: 'github', name: 'GitHub Issues', blurb: 'Issues from a GitHub repository' },
]

const PIPELINES = ['automated', 'bugfix'] as const

const ENGINES = engineChoices('auto (Server default)')

/** Screen 2: backlog sync and configuration (/p/:repo/setup). */
export function ProjectSetupScreen() {
  const mobile = useIsMobile()
  if (mobile) return <WizardOnMobile />
  return <ProjectSetup />
}

interface SettingsDraft {
  default_engine: Engine
  feature_workflow: string
  bug_workflow: string
  test_command: string
  allowed_tools: string
}

const toDraft = (s: RepoSettings): SettingsDraft => ({
  default_engine: s.default_engine,
  feature_workflow: s.feature_workflow ?? DEFAULT_WORKFLOW.feature,
  bug_workflow: s.bug_workflow ?? DEFAULT_WORKFLOW.bug,
  test_command: s.test_command ?? '',
  allowed_tools: s.allowed_tools,
})

/** The fields of `draft` that differ from the saved settings. */
function changes(saved: RepoSettings | undefined, draft: SettingsDraft | null): RepoSettingsBody {
  if (!saved || !draft) return {}
  const body: RepoSettingsBody = {}
  if (draft.default_engine !== saved.default_engine) body.default_engine = draft.default_engine
  const hasWorkflowDefaults = saved.feature_workflow !== undefined
  if (
    hasWorkflowDefaults &&
    draft.feature_workflow !== (saved.feature_workflow ?? DEFAULT_WORKFLOW.feature)
  ) {
    body.feature_workflow = draft.feature_workflow
  }
  if (hasWorkflowDefaults && draft.bug_workflow !== (saved.bug_workflow ?? DEFAULT_WORKFLOW.bug)) {
    body.bug_workflow = draft.bug_workflow
  }
  const test = draft.test_command.trim() || null
  if (test !== (saved.test_command ?? null)) body.test_command = test
  const tools = draft.allowed_tools
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
    .join(',')
  if (tools !== saved.allowed_tools) body.allowed_tools = tools
  return body
}

function ProjectSetup() {
  const { repo = '' } = useParams()
  const navigate = useNavigate()
  const { can } = useCan()
  const [provider, setProvider] = useState<BacklogProvider>('')
  const providers = useBacklogProviders(repo)
  const settings = useRepoSettings(repo)
  const providerOptions =
    providers.data?.filter((source) => settings.data?.backlog_providers?.includes(source.id)) ?? []
  useEffect(() => {
    if (!providerOptions.some((source) => source.id === provider)) {
      setProvider(providerOptions[0]?.id ?? '')
    }
  }, [provider, providerOptions])
  const backlog = useBacklog(repo, provider)
  /** Unchecked keys per provider: everything is checked by default. */
  const [excluded, setExcluded] = useState<Record<string, Set<string>>>({})
  const workflows = useWorkflows(repo)
  const [draft, setDraft] = useState<SettingsDraft | null>(null)
  const [itemSettings, setItemSettings] = useState<Record<string, ImportItemSettings>>({})
  const put = usePutRepoSettings(repo)
  const importItems = useImportWorkItems(repo)

  const current = draft ?? (settings.data ? toDraft(settings.data) : null)
  const diff = changes(settings.data, current)
  const dirty = Object.keys(diff).length > 0
  const hasWorkflowDefaults = settings.data?.feature_workflow !== undefined
  const settingsAccess = can('repo_settings', repo)
  const work = can('work', repo)

  const items = backlog.data?.items ?? []
  const off = excluded[provider] ?? new Set<string>()
  const selectedItems = items.filter((i) => !off.has(i.source_key))
  const selected = selectedItems.map((i) => i.source_key)
  const selectedItemSettings: Record<string, ImportItemSettings> = {}
  for (const item of selectedItems) {
    const settings = itemSettings[JSON.stringify([provider, item.source_key])]
    if (settings && Object.keys(settings).length) selectedItemSettings[item.source_key] = settings
  }
  const providerName = providerOptions.find((p) => p.id === provider)?.name ?? provider

  const toggle = (key: string, on: boolean) =>
    setExcluded((cur) => {
      const next = new Set(cur[provider] ?? [])
      if (on) next.delete(key)
      else next.add(key)
      return { ...cur, [provider]: next }
    })
  const toggleAll = (on: boolean) =>
    setExcluded((cur) => ({ ...cur, [provider]: on ? new Set() : new Set(items.map((i) => i.source_key)) }))

  const saveSettings = async () => {
    await put.mutateAsync(diff)
    setDraft(null)
  }

  const [launching, setLaunching] = useState(false)
  const launch = async () => {
    setLaunching(true)
    try {
      if (dirty && settingsAccess.allowed) await saveSettings()
      let imported = 0
      if (selected.length) {
        const created = await importItems.mutateAsync({
          provider,
          source_keys: selected,
          start_mode: 'manual',
          ...(Object.keys(selectedItemSettings).length ? { item_settings: selectedItemSettings } : {}),
        })
        imported = created.length
      }
      toast({
        variant: 'success',
        title: 'Project factory launched',
        description: imported
          ? `Imported ${imported} work item${imported === 1 ? '' : 's'} from ${providerName}${backlog.data?.sample ? ' (sample data)' : ''}.`
          : 'No items imported: add work items from the dashboard.',
      })
      navigate(projectPath(repo))
    } catch {
      // The hooks toast the server's detail.
    } finally {
      setLaunching(false)
    }
  }

  const launchReason = selected.length && !work.allowed ? work.reason : undefined

  return (
    <Page fill className="desk:overflow-y-auto">
      <StepTransition step="2">
        <div className="flex flex-col gap-8">
          <header className="flex flex-col gap-4">
            <WizardSteps current={2} />
            <div className="flex flex-col gap-2">
              <Eyebrow>{repo}</Eyebrow>
              <h1 className="text-display font-semibold">Backlog sync &amp; configuration.</h1>
              <p className="max-w-2xl text-muted">
                Pick the items to bring in as work items, and how the project’s pipelines run them.
              </p>
            </div>
          </header>

          <div className="grid gap-6 xl:grid-cols-[1fr_420px]">
            {/* Upstream backlog */}
            <section aria-labelledby="backlog-heading" className="flex min-w-0 flex-col gap-4">
              <h2 id="backlog-heading" className="font-mono text-xs font-semibold tracking-wider uppercase">
                Upstream backlog
              </h2>
              {settings.isError ? (
                <p role="alert" className="font-mono text-sm text-critical-ink">
                  Project source settings unavailable: {errorMessage(settings.error)}
                </p>
              ) : providers.isError ? (
                <p role="alert" className="font-mono text-sm text-critical-ink">
                  Server-provisioned sources unavailable: {errorMessage(providers.error)}
                </p>
              ) : settings.isPending || providers.isPending ? (
                <div role="status" aria-label="Loading project backlog sources">
                  <Skeleton className="h-24 w-full" />
                </div>
              ) : providerOptions.length === 0 ? (
                <EmptyState
                  title="No backlog sources enabled"
                  description={
                    providers.data.length
                      ? 'Enable a server-provisioned source in project settings to choose backlog items.'
                      : 'No backlog sources are provisioned by the server.'
                  }
                  action={
                    providers.data.length ? (
                      <Button
                        variant="secondary"
                        onClick={() => navigate(projectPath(repo, 'settings?tab=settings'))}
                      >
                        Configure project sources
                      </Button>
                    ) : undefined
                  }
                />
              ) : (
                <>
                  <RadioGroupPrimitive.Root
                    aria-label="Backlog provider"
                    value={provider}
                    onValueChange={(v) => setProvider(v as BacklogProvider)}
                    className="grid gap-3 md:grid-cols-3"
                  >
                    {providerOptions.map((p) => (
                      <RadioGroupPrimitive.Item
                        key={p.id}
                        value={p.id}
                        aria-label={p.name}
                        className={cn(
                          'flex flex-col items-start gap-1 rounded-sm border bg-card p-4 text-left transition-tone',
                          'border-line hover:border-line-strong data-[state=checked]:border-ink data-[state=checked]:ring-1 data-[state=checked]:ring-ink',
                        )}
                      >
                        <span className="flex w-full items-center justify-between gap-2">
                          <span className="font-mono text-sm font-bold">{p.name}</span>
                          <span
                            aria-hidden
                            className="inline-flex size-4 items-center justify-center rounded-control border border-line-strong"
                          >
                            <RadioGroupPrimitive.Indicator className="block size-2 rounded-[1px] bg-ink" />
                          </span>
                        </span>
                        <span className="text-xs text-muted">
                          {p.kind === 'webhook'
                            ? 'REST API web hook'
                            : p.sample
                              ? 'Sample backlog'
                              : 'Not connected'}
                        </span>
                      </RadioGroupPrimitive.Item>
                    ))}
                  </RadioGroupPrimitive.Root>

                  <Panel
                    title={`${providerName} preview`}
                    flush
                    actions={
                      backlog.data && (
                        <span className="flex items-center gap-2">
                          <Badge variant="neutral">{backlog.data.connected ? 'Connected' : 'Not connected'}</Badge>
                          {backlog.data.sample && (
                            <Tip content={`Sample items — nothing is read from ${providerName}`}>
                              <Badge variant="attention" tabIndex={0}>
                                Sample data
                              </Badge>
                            </Tip>
                          )}
                        </span>
                      )
                    }
                  >
                <div className="grid gap-3 border-b border-line p-4 sm:grid-cols-2">
                  <Field label="Project / Board">
                    <Select value={backlog.data?.board ?? ''} disabled>
                      <SelectTrigger placeholder="—" aria-label="Project / Board" />
                      <SelectContent>
                        {backlog.data && <SelectItem value={backlog.data.board}>{backlog.data.board}</SelectItem>}
                      </SelectContent>
                    </Select>
                  </Field>
                  <p className="self-end text-xs text-muted">
                    {selected.length} of {items.length} selected. Imported items wait as Pending until started.
                  </p>
                </div>
                {backlog.isPending ? (
                  <div className="p-4">
                    <Skeleton className="h-40" />
                  </div>
                ) : backlog.isError ? (
                  <p role="alert" className="p-4 font-mono text-sm text-critical-ink">
                    {errorMessage(backlog.error)}
                  </p>
                ) : noBacklog(backlog.data) ? (
                  <div className="p-4">
                    <EmptyState title={NOT_CONNECTED.title} description={NOT_CONNECTED.description(providerName)} />
                  </div>
                ) : (
                  <Table aria-label="Backlog preview">
                    <THead>
                      <tr>
                        <Th className="w-12">
                          <Checkbox
                            aria-label="Sync all"
                            checked={selected.length === items.length ? true : selected.length ? 'indeterminate' : false}
                            onCheckedChange={(v) => toggleAll(v === true)}
                          />
                        </Th>
                        <Th>Source Key</Th>
                        <Th>Translated Factory Task</Th>
                        <Th>Type</Th>
                        <Th>Workflow &amp; coding agent</Th>
                      </tr>
                    </THead>
                    <TBody>
                      {items.map((i) => (
                        <Tr key={i.source_key}>
                          <Td>
                            <Checkbox
                              aria-label={`Sync ${i.source_key}`}
                              checked={!off.has(i.source_key)}
                              onCheckedChange={(v) => toggle(i.source_key, v === true)}
                            />
                          </Td>
                          <Td className="font-mono text-xs font-semibold whitespace-nowrap">{i.source_key}</Td>
                          <Td>{i.title}</Td>
                          <Td>
                            <Badge variant={i.type === 'bug' ? 'critical' : 'info'}>{i.type === 'bug' ? 'Bug' : 'Feature'}</Badge>
                          </Td>
                          <Td onClick={(event) => event.stopPropagation()}>
                            <BacklogItemSettings
                              item={i}
                              settings={itemSettings[JSON.stringify([provider, i.source_key])]}
                              defaults={{
                                workflow:
                                  i.type === 'bug'
                                    ? current?.bug_workflow ?? DEFAULT_WORKFLOW.bug
                                    : current?.feature_workflow ?? DEFAULT_WORKFLOW.feature,
                                engine: current?.default_engine ?? 'auto',
                              }}
                              workflows={workflows.data}
                              disabled={!current || settings.isError || settings.isPending}
                              onChange={(next) =>
                                setItemSettings((current) => ({
                                  ...current,
                                  [JSON.stringify([provider, i.source_key])]: next,
                                }))
                              }
                            />
                          </Td>
                        </Tr>
                      ))}
                    </TBody>
                  </Table>
                )}
                  </Panel>
                </>
              )}
            </section>

            {/* Configuration */}
            <section aria-labelledby="config-heading" className="flex flex-col gap-4">
              <h2 id="config-heading" className="font-mono text-xs font-semibold tracking-wider uppercase">
                Configuration
              </h2>
              <Pipelines repo={repo} />
              <Panel title="Project settings" bodyClassName="flex flex-col gap-4">
                {settings.isError ? (
                  <p role="alert" className="font-mono text-sm text-critical-ink">
                    Project defaults unavailable: {errorMessage(settings.error)}
                  </p>
                ) : !current ? (
                  <Skeleton className="h-40" />
                ) : (
                  <>
                    <Field label="Default Coding Agent">
                      <Select
                        value={current.default_engine}
                        onValueChange={(v) => setDraft({ ...current, default_engine: v as Engine })}
                        disabled={!settingsAccess.allowed}
                      >
                        <SelectTrigger />
                        <SelectContent>
                          {ENGINES.map((e) => (
                            <SelectItem key={e.value} value={e.value}>
                              {e.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </Field>
                      {hasWorkflowDefaults && (
                        <>
                          <WorkflowField
                            label="Feature workflow"
                            hint="Default workflow for imported and new features."
                            type="feature"
                            value={current.feature_workflow}
                            workflows={workflows.data}
                            disabled={!settingsAccess.allowed || workflows.isPending || workflows.isError}
                            onChange={(feature_workflow) => setDraft({ ...current, feature_workflow })}
                          />
                          <WorkflowField
                            label="Bug workflow"
                            hint="Default workflow for imported and new bugs."
                            type="bug"
                            value={current.bug_workflow}
                            workflows={workflows.data}
                            disabled={!settingsAccess.allowed || workflows.isPending || workflows.isError}
                            onChange={(bug_workflow) => setDraft({ ...current, bug_workflow })}
                          />
                        </>
                      )}
                    <Field label="Test command" hint="Required for bugs: the bugfix pipeline runs it until the tests pass.">
                      <Input
                        value={current.test_command}
                        onChange={(e) => setDraft({ ...current, test_command: e.target.value })}
                        placeholder="npm test"
                        disabled={!settingsAccess.allowed}
                      />
                    </Field>
                    <Field label="Allowed tools" hint="Comma-separated; empty allows the engine’s defaults.">
                      <Input
                        value={current.allowed_tools}
                        onChange={(e) => setDraft({ ...current, allowed_tools: e.target.value })}
                        placeholder="Bash(npm test:*), WebFetch"
                        disabled={!settingsAccess.allowed}
                      />
                    </Field>
                    <p className="text-xs text-muted">Pipeline inputs (with_checklist and the like) and the workflow are set per work item.</p>
                    <div className="flex items-center gap-2">
                      <Tip content={settingsAccess.allowed ? (dirty ? undefined : 'Nothing changed') : settingsAccess.reason}>
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={!settingsAccess.allowed || !dirty}
                          loading={put.isPending && !launching}
                          onClick={() => void saveSettings().catch(() => {})}
                        >
                          Save settings
                        </Button>
                      </Tip>
                      {dirty && <span className="font-mono text-xs text-muted">Unsaved changes</span>}
                    </div>
                  </>
                )}
              </Panel>
            </section>
          </div>

          <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
            <Button variant="secondary" onClick={() => navigate(projectPath(repo, 'foundation'))}>
              <ArrowLeftIcon /> Back to Intention &amp; Foundation
            </Button>
            <Tip content={launchReason}>
              <Button
                variant="primary"
                loading={launching}
                disabled={
                  !!launchReason ||
                  settings.isPending ||
                  providers.isPending ||
                  (!!provider && backlog.isPending)
                }
                onClick={() => void launch()}
              >
                <RocketIcon />
                {selected.length ? `Launch Project Factory (${selected.length})` : 'Launch without importing'}
              </Button>
            </Tip>
          </footer>
        </div>
      </StepTransition>
    </Page>
  )
}

/** `specify → clarify → plan → …`: the top-level steps of a definition (a loop shows its cap). */
export function stepChain(steps: WorkflowStepDef[]): string {
  return steps
    .map((s) => (s.type === 'do-while' ? `${s.id} (max ${s.max_iterations})` : s.id))
    .join(' → ')
}

function Pipelines({ repo }: { repo: string }) {
  const workflows = useWorkflows(repo)
  const list = (workflows.data ?? []).filter((w) => (PIPELINES as readonly string[]).includes(w.id))
  return (
    <Panel title="Pipelines" bodyClassName="flex flex-col gap-3">
      {workflows.isPending ? (
        <Skeleton className="h-24" />
      ) : list.length === 0 ? (
        <p className="text-sm text-muted">No automated or bugfix workflow on this server.</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {list.map((w) => (
            <PipelineRow key={w.id} repo={repo} workflow={w} />
          ))}
        </ul>
      )}
    </Panel>
  )
}

function PipelineRow({ repo, workflow }: { repo: string; workflow: WorkflowSummary }) {
  const def = useWorkflow(repo, workflow.id)
  const chain = def.data ? stepChain(def.data.definition.steps) : null
  return (
    <li className="flex flex-col gap-1 rounded-sm border border-line p-3" aria-label={workflow.name}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm font-bold">{workflow.name}</span>
        <Badge variant="outline">v{workflow.version}</Badge>
        <span className="ml-auto font-mono text-xs text-muted">{workflow.id === 'bugfix' ? 'bugs' : 'features'}</span>
      </div>
      {chain ? (
        <p className="font-mono text-xs break-words text-muted">{chain}</p>
      ) : (
        <p className="text-xs text-muted">{workflow.description.split('. ')[0]}.</p>
      )}
    </li>
  )
}

export default ProjectSetupScreen
