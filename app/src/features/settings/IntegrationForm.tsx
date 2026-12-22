import * as RadioGroupPrimitive from '@radix-ui/react-radio-group'
import { useState, type FormEvent } from 'react'
import { errorMessage } from '@/api/client'
import type { IntegrationKind, IntegrationRequest, RepoIntegration } from '@/api/types'
import {
  Button,
  ErrorNote,
  Field,
  Input,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Textarea,
} from '@/ui'
import { IntegrationProviderMark } from './IntegrationProviderMark'

const PROVIDER_OPTIONS: { kind: IntegrationKind; label: string; description: string }[] = [
  { kind: 'jira', label: 'Jira', description: 'Atlassian issues' },
  { kind: 'azure_devops', label: 'Azure DevOps', description: 'Boards work items' },
  { kind: 'github', label: 'GitHub', description: 'Repository issues' },
  { kind: 'webhook', label: 'Webhook', description: 'Custom HTTPS endpoint' },
]

function isIntegrationKind(value: string): value is IntegrationKind {
  return PROVIDER_OPTIONS.some((provider) => provider.kind === value)
}

interface Draft {
  kind: IntegrationKind
  name: string
  secret_env: string
  base_url: string
  project_key: string
  account_email: string
  jql_filter: string
  bug_issue_types: string
  organization: string
  project: string
  wiql_query: string
  bug_work_item_types: string
  owner: string
  repo: string
  state: 'open' | 'closed' | 'all'
  bug_labels: string
  url: string
  items_path: string
  source_key_field: string
  title_field: string
  type_field: string
  spec_field: string
  engine_field: string
  source_url_field: string
}

const csvList = (value: string) => value.split(',').map((part) => part.trim()).filter(Boolean)

function toDraft(integration?: RepoIntegration): Draft {
  const config = integration?.config
  return {
    kind: integration?.kind ?? 'jira',
    name: integration?.name ?? '',
    secret_env: integration?.secret_env ?? '',
    base_url: config && 'base_url' in config ? config.base_url : '',
    project_key: config && 'project_key' in config ? config.project_key : '',
    account_email: config && 'account_email' in config ? config.account_email ?? '' : '',
    jql_filter: config && 'jql_filter' in config ? config.jql_filter ?? '' : '',
    bug_issue_types: config && 'bug_issue_types' in config ? config.bug_issue_types?.join(', ') ?? '' : 'Bug',
    organization: config && 'organization' in config ? config.organization : '',
    project: config && 'organization' in config ? config.project : '',
    wiql_query: config && 'wiql_query' in config ? config.wiql_query ?? '' : '',
    bug_work_item_types:
      config && 'bug_work_item_types' in config ? config.bug_work_item_types?.join(', ') ?? '' : 'Bug',
    owner: config && 'owner' in config ? config.owner : '',
    repo: config && 'owner' in config ? config.repo : '',
    state: config && 'state' in config ? config.state ?? 'open' : 'open',
    bug_labels: config && 'bug_labels' in config ? config.bug_labels?.join(', ') ?? '' : 'bug',
    url: config && 'url' in config ? config.url : '',
    items_path: config && 'items_path' in config ? config.items_path : 'items',
    source_key_field: config && 'fields' in config ? config.fields.source_key : 'id',
    title_field: config && 'fields' in config ? config.fields.title : 'title',
    type_field: config && 'fields' in config ? config.fields.type : 'type',
    spec_field: config && 'fields' in config ? config.fields.spec : 'description',
    engine_field: config && 'fields' in config ? config.fields.engine ?? '' : '',
    source_url_field: config && 'fields' in config ? config.fields.source_url ?? '' : '',
  }
}

function toRequest(draft: Draft): IntegrationRequest {
  const common = { name: draft.name.trim(), secret_env: draft.secret_env.trim() || null }
  switch (draft.kind) {
    case 'jira':
      return {
        ...common,
        kind: draft.kind,
        config: {
          base_url: draft.base_url.trim(),
          project_key: draft.project_key.trim(),
          ...(draft.account_email.trim() ? { account_email: draft.account_email.trim() } : {}),
          ...(draft.jql_filter.trim() ? { jql_filter: draft.jql_filter.trim() } : {}),
          bug_issue_types: csvList(draft.bug_issue_types),
        },
      }
    case 'azure_devops':
      return {
        ...common,
        kind: draft.kind,
        config: {
          organization: draft.organization.trim(),
          project: draft.project.trim(),
          ...(draft.wiql_query.trim() ? { wiql_query: draft.wiql_query.trim() } : {}),
          bug_work_item_types: csvList(draft.bug_work_item_types),
        },
      }
    case 'github':
      return {
        ...common,
        kind: draft.kind,
        config: {
          owner: draft.owner.trim(),
          repo: draft.repo.trim(),
          state: draft.state,
          bug_labels: csvList(draft.bug_labels),
        },
      }
    case 'webhook':
      return {
        ...common,
        kind: draft.kind,
        config: {
          url: draft.url.trim(),
          items_path: draft.items_path.trim(),
          fields: {
            source_key: draft.source_key_field.trim(),
            title: draft.title_field.trim(),
            type: draft.type_field.trim(),
            spec: draft.spec_field.trim(),
            ...(draft.engine_field.trim() ? { engine: draft.engine_field.trim() } : {}),
            ...(draft.source_url_field.trim() ? { source_url: draft.source_url_field.trim() } : {}),
          },
        },
      }
  }
}

export interface IntegrationFormProps {
  integration?: RepoIntegration
  disabled?: boolean
  pending?: boolean
  error?: Error | null
  onSave: (request: IntegrationRequest) => void
  onCancel: () => void
}

export function IntegrationForm({
  integration,
  disabled = false,
  pending = false,
  error,
  onSave,
  onCancel,
}: IntegrationFormProps) {
  const [draft, setDraft] = useState(() => toDraft(integration))
  const selectedProvider = PROVIDER_OPTIONS.find((provider) => provider.kind === draft.kind)
  if (!selectedProvider) throw new Error(`Unknown integration provider: ${draft.kind}`)

  const set = (patch: Partial<Draft>) => setDraft((current) => ({ ...current, ...patch }))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    onSave(toRequest(draft))
  }

  return (
    <form onSubmit={submit} className="flex max-w-3xl flex-col gap-4">
      <fieldset disabled={disabled || pending} className="flex flex-col gap-4 rounded-sm border border-line p-4">
        <legend className="px-1 font-mono text-xs font-semibold text-ink">Connection details</legend>
        <div className="grid min-w-0 items-start gap-4 md:grid-cols-[minmax(11rem,13rem)_minmax(0,1fr)]">
          <Field label="Provider" hint="Choose the system this connection reads from.">
            <RadioGroupPrimitive.Root
              aria-label="Provider"
              orientation="vertical"
              value={draft.kind}
              onValueChange={(kind) => {
                if (!isIntegrationKind(kind)) throw new Error(`Unknown integration provider: ${kind}`)
                set({ kind })
              }}
              className="flex max-h-80 min-w-0 flex-col gap-1 overflow-y-auto pr-1"
            >
              {PROVIDER_OPTIONS.map((provider) => (
                <RadioGroupPrimitive.Item
                  key={provider.kind}
                  value={provider.kind}
                  aria-label={provider.label}
                  className={[
                    'flex min-h-11 w-full min-w-0 cursor-pointer items-center gap-2 rounded-sm border border-control-edge bg-card px-2 text-left text-ink transition-tone',
                    'hover:border-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink',
                    'data-[state=checked]:border-ink data-[state=checked]:ring-1 data-[state=checked]:ring-ink',
                    'disabled:cursor-not-allowed disabled:opacity-60',
                  ].join(' ')}
                >
                  <IntegrationProviderMark kind={provider.kind} />
                  <span className="min-w-0 flex-1 text-sm font-semibold">{provider.label}</span>
                  <span className="inline-flex size-4 shrink-0 items-center justify-center rounded-control border border-control-edge">
                    <RadioGroupPrimitive.Indicator className="block size-2 rounded-[1px] bg-ink" />
                  </span>
                </RadioGroupPrimitive.Item>
              ))}
            </RadioGroupPrimitive.Root>
          </Field>

          <div className="flex min-w-0 flex-col gap-4">
            <div className="flex min-w-0 items-center gap-3 border-b border-line pb-3">
              <IntegrationProviderMark kind={draft.kind} />
              <div className="min-w-0">
                <h3 className="text-sm font-semibold text-ink">{selectedProvider.label}</h3>
                <p className="text-xs text-muted">{selectedProvider.description}</p>
              </div>
            </div>

            <Field label="Connection name" required hint="A recognizable name for this project connection.">
              <Input value={draft.name} onChange={(event) => set({ name: event.target.value })} required />
            </Field>

            {draft.kind === 'jira' && (
              <>
                <Field label="Base URL" required hint="The HTTPS URL of your Jira Cloud site.">
                  <Input type="url" value={draft.base_url} onChange={(event) => set({ base_url: event.target.value })} required />
                </Field>
                <Field label="Project key" required hint="The Jira project key, such as APP.">
                  <Input value={draft.project_key} onChange={(event) => set({ project_key: event.target.value })} required />
                </Field>
                <Field label="Account email" hint="Required with a Jira API token; not needed when the server uses an authenticated Atlassian CLI session.">
                  <Input type="email" value={draft.account_email} onChange={(event) => set({ account_email: event.target.value })} />
                </Field>
                <Field label="JQL filter" hint="Optional JQL condition; results stay scoped to this project. Maximum 2,000 characters.">
                  <Textarea
                    maxLength={2000}
                    rows={3}
                    value={draft.jql_filter}
                    onChange={(event) => set({ jql_filter: event.target.value })}
                  />
                </Field>
                <Field label="Bug issue types" required hint="Comma-separated Jira issue types treated as bugs.">
                  <Input value={draft.bug_issue_types} onChange={(event) => set({ bug_issue_types: event.target.value })} required />
                </Field>
              </>
            )}

            {draft.kind === 'azure_devops' && (
              <>
                <Field label="Organization" required hint="The Azure DevOps organization name.">
                  <Input value={draft.organization} onChange={(event) => set({ organization: event.target.value })} required />
                </Field>
                <Field label="Project" required hint="The Azure DevOps project name.">
                  <Input value={draft.project} onChange={(event) => set({ project: event.target.value })} required />
                </Field>
                <Field label="WIQL query" hint="Optional WIQL condition; results stay scoped to this project and exclude removed items. Maximum 2,000 characters.">
                  <Textarea
                    maxLength={2000}
                    rows={3}
                    value={draft.wiql_query}
                    onChange={(event) => set({ wiql_query: event.target.value })}
                  />
                </Field>
                <Field label="Bug work item types" required hint="Comma-separated work item types treated as bugs.">
                  <Input value={draft.bug_work_item_types} onChange={(event) => set({ bug_work_item_types: event.target.value })} required />
                </Field>
              </>
            )}

            {draft.kind === 'github' && (
              <>
                <Field label="Owner" required hint="The GitHub user or organization that owns the repository.">
                  <Input value={draft.owner} onChange={(event) => set({ owner: event.target.value })} required />
                </Field>
                <Field label="Repository" required hint="The GitHub repository name.">
                  <Input value={draft.repo} onChange={(event) => set({ repo: event.target.value })} required />
                </Field>
                <Field label="Issue state" hint="Choose which GitHub Issues states to include. Pull requests are always excluded.">
                  <Select value={draft.state} onValueChange={(state) => set({ state: state as Draft['state'] })}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="open">Open</SelectItem>
                      <SelectItem value="closed">Closed</SelectItem>
                      <SelectItem value="all">Open and closed</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
                <Field label="Bug labels" required hint="Comma-separated GitHub labels treated as bugs.">
                  <Input value={draft.bug_labels} onChange={(event) => set({ bug_labels: event.target.value })} required />
                </Field>
              </>
            )}

            {draft.kind === 'webhook' && (
              <>
                <Field label="URL" required hint="An HTTPS endpoint that returns the configured list of items.">
                  <Input type="url" value={draft.url} onChange={(event) => set({ url: event.target.value })} required />
                </Field>
                <Field label="Items path" required hint="Path to the array of items in the response.">
                  <Input value={draft.items_path} onChange={(event) => set({ items_path: event.target.value })} required />
                </Field>
                <fieldset className="grid gap-4 rounded-sm border border-line p-4 sm:grid-cols-2">
                  <legend className="px-1 font-mono text-xs font-semibold text-ink">Response field mapping</legend>
                  <Field label="Source key field" required hint="Path to each item's stable source ID.">
                    <Input value={draft.source_key_field} onChange={(event) => set({ source_key_field: event.target.value })} required />
                  </Field>
                  <Field label="Title field" required hint="Path to each item's title.">
                    <Input value={draft.title_field} onChange={(event) => set({ title_field: event.target.value })} required />
                  </Field>
                  <Field label="Type field" required hint="Path to each item's type (feature or bug).">
                    <Input value={draft.type_field} onChange={(event) => set({ type_field: event.target.value })} required />
                  </Field>
                  <Field label="Spec field" required hint="Path to each item's description.">
                    <Input value={draft.spec_field} onChange={(event) => set({ spec_field: event.target.value })} required />
                  </Field>
                  <Field label="Engine field" hint="Optional path to the item's coding engine.">
                    <Input value={draft.engine_field} onChange={(event) => set({ engine_field: event.target.value })} />
                  </Field>
                  <Field label="Source URL field" hint="Optional path to the upstream item URL.">
                    <Input value={draft.source_url_field} onChange={(event) => set({ source_url_field: event.target.value })} />
                  </Field>
                </fieldset>
              </>
            )}

            <Field
              label="Secret environment variable"
              hint="Optional environment-variable reference only. Start with STEDRA_INTEGRATION_ and enter the variable name, not its secret value."
            >
              <Input
                autoComplete="off"
                value={draft.secret_env}
                placeholder="STEDRA_INTEGRATION_GITHUB_TOKEN"
                onChange={(event) => set({ secret_env: event.target.value })}
              />
            </Field>
          </div>
        </div>
      </fieldset>

      {error && <ErrorNote>{errorMessage(error)}</ErrorNote>}

      <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-4">
        <Button type="button" variant="ghost" disabled={pending} onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" disabled={disabled} loading={pending}>
          Save integration
        </Button>
      </div>
    </form>
  )
}
