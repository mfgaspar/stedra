import { engineChoices } from '@/api/engines'
import { useState, type FormEvent } from 'react'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import { usePutRepoSettings, useRepoSettings, useWorkflows } from '@/api/queries'
import type { Engine, RepoSettings, RepoSettingsBody, WorkflowSummary } from '@/api/types'
import { Button, Field, Input, Panel, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Skeleton, Tip, toast } from '@/ui'
import { Notice } from './MembersPanel'

const ENGINES = engineChoices('auto (Server default)')

interface Draft {
  test_command: string
  allowed_tools: string
  default_engine: Engine
  feature_workflow: string
  bug_workflow: string
}

/** Out of the box, and on servers that don't have the setting yet. */
export const DEFAULT_WORKFLOW = { feature: 'automated', bug: 'bugfix' } as const

const toDraft = (s: RepoSettings): Draft => ({
  test_command: s.test_command ?? '',
  allowed_tools: s.allowed_tools ?? '',
  default_engine: s.default_engine,
  feature_workflow: s.feature_workflow ?? DEFAULT_WORKFLOW.feature,
  bug_workflow: s.bug_workflow ?? DEFAULT_WORKFLOW.bug,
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
  const [draft, setDraft] = useState<Draft>(() => toDraft(saved))
  const body = changedFields(saved, draft)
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
          {perType && (
            <>
              <WorkflowField
                label="Feature workflow"
                hint="What a new feature runs. Each work item can still pick another."
                value={draft.feature_workflow}
                workflows={workflows.data}
                disabled={disabled || workflows.isPending}
                onChange={(v) => setDraft({ ...draft, feature_workflow: v })}
              />
              <WorkflowField
                label="Bug workflow"
                hint="What a new bug runs. Each work item can still pick another."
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
            <Button variant="ghost" disabled={disabled || !dirty} onClick={() => setDraft(toDraft(saved))}>
              Reset
            </Button>
            {dirty && <span className="font-mono text-xs text-muted">Changes: {Object.keys(body).join(', ')}</span>}
          </div>
        </form>
      </Panel>
    </div>
  )
}

/** The workflows a work item can run: the server's and this project's own (`.compose/workflows`). */
function WorkflowField({
  label,
  hint,
  value,
  workflows,
  disabled,
  onChange,
}: {
  label: string
  hint: string
  value: string
  workflows: WorkflowSummary[] | undefined
  disabled: boolean
  onChange: (id: string) => void
}) {
  const choices = (workflows ?? []).filter((w) => w.work_item !== false && !w.shadowed && !w.error)
  // Keep the saved one listed even if it no longer loads, so the field shows it.
  const listed = choices.some((w) => w.id === value) ? choices : [{ id: value, name: value, source: '' } as WorkflowSummary, ...choices]
  const current = listed.find((w) => w.id === value)
  return (
    <Field label={label} hint={current?.description?.trim() || hint}>
      <Select value={value} onValueChange={onChange} disabled={disabled}>
        <SelectTrigger className="w-[420px] max-w-full" aria-label={label}>
          <span className="flex min-w-0 items-center gap-2">
            <span className="truncate">{current?.name ?? value}</span>
            <span className="shrink-0 font-mono text-xs text-muted">({value})</span>
          </span>
        </SelectTrigger>
        <SelectContent>
          {listed.map((w) => (
            <SelectItem key={w.id} value={w.id}>
              {w.name ?? w.id}{' '}
              <span className="font-mono text-xs text-muted">
                ({w.id}){w.source === 'repo' ? ' · this project' : ''}
              </span>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </Field>
  )
}
