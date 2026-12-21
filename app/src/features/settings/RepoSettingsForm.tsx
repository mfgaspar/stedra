import { engineChoices } from '@/api/engines'
import { useEffect, useState, type FormEvent } from 'react'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import {
  useBacklogProviders,
  usePutRepoSettings,
  useRepoSettings,
  useWorkflows,
} from '@/api/queries'
import type { BacklogProvider, Engine, RepoSettings, RepoSettingsBody } from '@/api/types'
import { Button, Checkbox, Field, Input, Panel, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Skeleton, Tip, toast } from '@/ui'
import { Notice } from './MembersPanel'
import { DEFAULT_WORKFLOW, WorkflowField } from './WorkflowField'

const ENGINES = engineChoices('auto (Server default)')

interface Draft {
  test_command: string
  allowed_tools: string
  default_engine: Engine
  feature_workflow: string
  bug_workflow: string
  backlog_providers: BacklogProvider[]
}
const toDraft = (s: RepoSettings): Draft => ({
  test_command: s.test_command ?? '',
  allowed_tools: s.allowed_tools ?? '',
  default_engine: s.default_engine,
  feature_workflow: s.feature_workflow ?? DEFAULT_WORKFLOW.feature,
  bug_workflow: s.bug_workflow ?? DEFAULT_WORKFLOW.bug,
  backlog_providers: s.backlog_providers ?? [],
})

/** Comma-separated, tidied: `Read, Edit ,Bash` → `Read,Edit,Bash`. */
const tidyTools = (s: string) =>
  s
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
    .join(',')

/** Only the fields that changed; an emptied test command is sent as null (clears it). */
export function changedFields(saved: RepoSettings, draft: Draft): RepoSettingsBody {
  const body: RepoSettingsBody = {}
  const cmd = draft.test_command.trim()
  if (cmd !== (saved.test_command ?? '')) body.test_command = cmd || null
  const tools = tidyTools(draft.allowed_tools)
  if (tools !== tidyTools(saved.allowed_tools ?? '')) body.allowed_tools = tools
  if (draft.default_engine !== saved.default_engine) body.default_engine = draft.default_engine
  if (draft.feature_workflow !== (saved.feature_workflow ?? DEFAULT_WORKFLOW.feature)) body.feature_workflow = draft.feature_workflow
  if (draft.bug_workflow !== (saved.bug_workflow ?? DEFAULT_WORKFLOW.bug)) body.bug_workflow = draft.bug_workflow
  if (
    JSON.stringify(draft.backlog_providers) !== JSON.stringify(saved.backlog_providers ?? [])
  ) {
    body.backlog_providers = draft.backlog_providers
  }
  return body
}

export function RepoSettingsForm({ repo }: { repo: string }) {
  const settings = useRepoSettings(repo)
  if (settings.isError) {
    return (
      <Panel title="Project settings">
        <p role="alert" className="font-mono text-sm text-critical-ink">
          {errorMessage(settings.error)}
        </p>
      </Panel>
    )
  }
  if (!settings.data) return <Skeleton className="h-72" />
  // Remount when the saved values change so the form starts from them.
  return <Form key={JSON.stringify(settings.data)} repo={repo} saved={settings.data} />
}

function Form({ repo, saved }: { repo: string; saved: RepoSettings }) {
  const { can } = useCan()
  const allowed = can('repo_settings', repo)
  const put = usePutRepoSettings(repo)
  const backlogProviders = useBacklogProviders(repo)
  const [draft, setDraft] = useState<Draft>(() => toDraft(saved))
  useEffect(() => {
    if (!backlogProviders.data) return
    const available = new Set(backlogProviders.data.map((provider) => provider.id))
    setDraft((current) => {
      const selected = current.backlog_providers.filter((id) => available.has(id))
      return selected.length === current.backlog_providers.length
        ? current
        : { ...current, backlog_providers: selected }
    })
  }, [backlogProviders.data])
  const savedForCatalog = backlogProviders.data
    ? {
        ...saved,
        backlog_providers: (saved.backlog_providers ?? []).filter((id) =>
          backlogProviders.data?.some((provider) => provider.id === id),
        ),
      }
    : saved
  const body = changedFields(savedForCatalog, draft)
  const dirty = Object.keys(body).length > 0
  const disabled = !allowed.allowed
  const workflows = useWorkflows(repo)
  // Older servers don't have the setting: nothing to pick.
  const perType = saved.feature_workflow !== undefined

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!dirty) return
    put.mutate(body, { onSuccess: () => toast({ variant: 'success', title: 'Saved the project settings' }) })
  }

  return (
    <div className="flex flex-col gap-4">
      {disabled && allowed.reason && <Notice>{allowed.reason}</Notice>}
      <Panel title="Project settings">
        <form onSubmit={submit} className="flex max-w-[640px] flex-col gap-5">
          <Field
            label="Test command"
            hint={
              saved.test_command
                ? 'Runs to check a bug fix. Empty it to clear it.'
                : 'Needed before a bug can start: the command that runs the tests.'
            }
          >
            <Input
              value={draft.test_command}
              placeholder="npm test"
              disabled={disabled}
              onChange={(e) => setDraft({ ...draft, test_command: e.target.value })}
            />
          </Field>
          <Field label="Allowed tools" hint="Comma-separated tool names the engine may use in this project's runs. Empty: the engine's defaults.">
            <Input
              value={draft.allowed_tools}
              placeholder="Read,Edit,Bash(npm test:*)"
              disabled={disabled}
              onChange={(e) => setDraft({ ...draft, allowed_tools: e.target.value })}
            />
          </Field>
          <Field label="Default engine" hint="For work items whose engine is auto.">
            <Select
              value={draft.default_engine}
              onValueChange={(v) => setDraft({ ...draft, default_engine: v as Engine })}
              disabled={disabled}
            >
              <SelectTrigger className="w-60">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {ENGINES.map((e) => (
                  <SelectItem key={e.value} value={e.value}>
                    {e.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field
            label="Backlog sources"
            hint="Choose which server-provisioned sources this project can import from. Connections are configured by the server."
          >
            {backlogProviders.isPending ? (
              <p role="status" className="text-sm text-muted">Loading server-provisioned sources…</p>
            ) : backlogProviders.isError ? (
              <p role="alert" className="font-mono text-xs text-critical-ink">
                Couldn&apos;t load backlog sources: {errorMessage(backlogProviders.error)}
              </p>
            ) : backlogProviders.data.length === 0 ? (
              <p className="text-sm text-muted">No backlog sources are provisioned by the server.</p>
            ) : (
              <div role="group" aria-label="Available backlog sources" className="flex flex-col gap-2">
                {backlogProviders.data.map((provider) => (
                  <label
                    key={provider.id}
                    className="flex min-h-11 items-center gap-3 rounded-sm border border-control-edge bg-card px-3"
                  >
                    <Checkbox
                      aria-label={`Enable ${provider.name}`}
                      checked={draft.backlog_providers.includes(provider.id)}
                      disabled={disabled}
                      onCheckedChange={(checked) =>
                        setDraft((current) => ({
                          ...current,
                          backlog_providers: checked
                            ? [...current.backlog_providers, provider.id]
                            : current.backlog_providers.filter((id) => id !== provider.id),
                        }))
                      }
                    />
                    <span className="min-w-0 flex-1 text-sm font-medium">
                      {provider.kind === 'webhook' ? `Web hooks · ${provider.name}` : provider.name}
                    </span>
                    <span className="font-mono text-xs text-muted">
                      {provider.kind === 'webhook' ? 'Web hook' : provider.sample ? 'Sample data' : 'Provider'}
                    </span>
                  </label>
                ))}
              </div>
            )}
          </Field>
          {perType && (
            <>
              <WorkflowField
                label="Feature workflow"
                hint="What a new feature runs. Each work item can still pick another."
                type="feature"
                value={draft.feature_workflow}
                workflows={workflows.data}
                disabled={disabled || workflows.isPending}
                onChange={(v) => setDraft({ ...draft, feature_workflow: v })}
              />
              <WorkflowField
                label="Bug workflow"
                hint="What a new bug runs. Each work item can still pick another."
                type="bug"
                value={draft.bug_workflow}
                workflows={workflows.data}
                disabled={disabled || workflows.isPending}
                onChange={(v) => setDraft({ ...draft, bug_workflow: v })}
              />
            </>
          )}
          {put.isError && (
            <p role="alert" className="rounded-sm bg-critical-surface px-3 py-2 font-mono text-xs text-critical-ink">
              {errorMessage(put.error)}
            </p>
          )}
          <div className="flex items-center gap-3 border-t border-line pt-4">
            <Tip content={disabled ? (allowed.reason ?? undefined) : undefined}>
              <Button type="submit" variant="primary" disabled={disabled || !dirty} loading={put.isPending}>
                Save
              </Button>
            </Tip>
            <Button
              variant="ghost"
              disabled={disabled || !dirty}
              onClick={() => setDraft(toDraft(savedForCatalog))}
            >
              Reset
            </Button>
            {dirty && <span className="font-mono text-xs text-muted">Changes: {Object.keys(body).join(', ')}</span>}
          </div>
        </form>
      </Panel>
    </div>
  )
}
