import { useState } from 'react'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import {
  useCreateIntegration,
  useDeleteIntegration,
  useRepoIntegrations,
  useTestIntegration,
  useUpdateIntegration,
} from '@/api/queries'
import type { IntegrationKind, IntegrationRequest, RepoIntegration } from '@/api/types'
import {
  Badge,
  Button,
  Dialog,
  DialogContent,
  DialogFooter,
  ErrorNote,
  Panel,
  Skeleton,
  Tip,
  toast,
} from '@/ui'
import { Notice } from './MembersPanel'
import { IntegrationForm } from './IntegrationForm'
import { IntegrationProviderMark } from './IntegrationProviderMark'

const KIND_LABEL: Record<IntegrationKind, string> = {
  jira: 'Jira',
  azure_devops: 'Azure DevOps',
  github: 'GitHub',
  webhook: 'Webhook',
}

function connectionFacts(integration: RepoIntegration) {
  switch (integration.kind) {
    case 'jira': {
      const config = integration.config
      return [
        ['Base URL', config.base_url],
        ['Project key', config.project_key],
        ...(config.account_email ? [['Account email', config.account_email]] : []),
        ...(config.jql_filter ? [['JQL filter', config.jql_filter]] : []),
        ['Bug issue types', config.bug_issue_types?.join(', ') ?? 'Bug'],
      ]
    }
    case 'azure_devops': {
      const config = integration.config
      return [
        ['Organization', config.organization],
        ['Project', config.project],
        ...(config.wiql_query ? [['WIQL query', config.wiql_query]] : []),
        ['Bug work item types', config.bug_work_item_types?.join(', ') ?? 'Bug'],
      ]
    }
    case 'github': {
      const config = integration.config
      return [
        ['Owner', config.owner],
        ['Repository', config.repo],
        ['Issue state', config.state === 'closed' ? 'Closed' : config.state === 'all' ? 'Open and closed' : 'Open'],
        ['Bug labels', config.bug_labels?.join(', ') ?? 'bug'],
      ]
    }
    case 'webhook': {
      const config = integration.config
      return [
        ['URL', config.url],
        ['Items path', config.items_path],
        ['Source key field', config.fields.source_key],
        ['Title field', config.fields.title],
        ['Type field', config.fields.type],
        ['Spec field', config.fields.spec],
        ...(config.fields.engine ? [['Engine field', config.fields.engine]] : []),
        ...(config.fields.source_url ? [['Source URL field', config.fields.source_url]] : []),
      ]
    }
  }
}

function IntegrationCard({
  integration,
  repo,
  disabled,
  reason,
}: {
  integration: RepoIntegration
  repo: string
  disabled: boolean
  reason: string | null
}) {
  const [editing, setEditing] = useState(false)
  const [confirmingRemove, setConfirmingRemove] = useState(false)
  const update = useUpdateIntegration(repo)
  const remove = useDeleteIntegration(repo)
  const test = useTestIntegration(repo)

  const save = (body: IntegrationRequest) =>
    update.mutate(
      { id: integration.id, body },
      {
        onSuccess: () => {
          setEditing(false)
          toast({ variant: 'success', title: `Updated ${integration.name}` })
        },
      },
    )
  const removeConnection = () =>
    remove.mutate(integration.id, {
      onSuccess: () => {
        setConfirmingRemove(false)
        toast({ variant: 'success', title: `Removed ${integration.name}` })
      },
    })

  return (
    <>
      <Panel
        title={
          <span className="flex min-w-0 items-center gap-2">
            <IntegrationProviderMark kind={integration.kind} />
            <span className="truncate">{integration.name}</span>
          </span>
        }
        actions={
          editing ? (
            <Badge variant="outline">{KIND_LABEL[integration.kind]}</Badge>
          ) : (
            <>
              <Badge variant="outline">{KIND_LABEL[integration.kind]}</Badge>
              <Tip content={disabled ? (reason ?? undefined) : undefined}>
                <Button
                  variant="secondary"
                  disabled={disabled}
                  loading={test.isPending}
                  aria-label={`Test ${integration.name}`}
                  onClick={() => {
                    test.reset()
                    test.mutate(integration.id)
                  }}
                >
                  Test
                </Button>
              </Tip>
              <Tip content={disabled ? (reason ?? undefined) : undefined}>
                <Button
                  variant="tertiary"
                  disabled={disabled}
                  aria-label={`Edit ${integration.name}`}
                  onClick={() => {
                    update.reset()
                    setEditing(true)
                  }}
                >
                  Edit
                </Button>
              </Tip>
              <Tip content={disabled ? (reason ?? undefined) : undefined}>
                <Button
                  variant="danger"
                  disabled={disabled}
                  aria-label={`Remove ${integration.name}`}
                  onClick={() => {
                    remove.reset()
                    setConfirmingRemove(true)
                  }}
                >
                  Remove
                </Button>
              </Tip>
            </>
          )
        }
      >
        {editing ? (
          <IntegrationForm
            integration={integration}
            disabled={disabled}
            pending={update.isPending}
            error={update.error}
            onSave={save}
            onCancel={() => setEditing(false)}
          />
        ) : (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={integration.complete ? 'positive' : 'attention'}>
                {integration.complete ? 'Ready to import' : 'Incomplete'}
              </Badge>
              {!integration.complete && (
                <p className="text-sm text-muted">
                  Check the provider settings and confirm the referenced secret is available on the server.
                </p>
              )}
            </div>
            <dl className="grid min-w-0 gap-x-6 gap-y-3 sm:grid-cols-2">
              {connectionFacts(integration).map(([label, value]) => (
                <div key={label} className="min-w-0">
                  <dt className="font-mono text-xs font-semibold text-muted">{label}</dt>
                  <dd className="mt-1 min-w-0 [overflow-wrap:anywhere] text-sm text-ink">{value}</dd>
                </div>
              ))}
              <div className="min-w-0">
                <dt className="font-mono text-xs font-semibold text-muted">Secret environment variable</dt>
                <dd className="mt-1 min-w-0 [overflow-wrap:anywhere] font-mono text-sm text-ink">
                  {integration.secret_env ?? 'No reference configured'}
                </dd>
              </div>
            </dl>
            {test.data?.ok && <p role="status" className="text-sm text-positive-ink">Connection test succeeded.</p>}
            {test.data && !test.data.ok && <ErrorNote>Connection test failed: {test.data.error}</ErrorNote>}
            {test.isError && <ErrorNote>{errorMessage(test.error)}</ErrorNote>}
            {remove.isError && <ErrorNote>{errorMessage(remove.error)}</ErrorNote>}
          </div>
        )}
      </Panel>
      <Dialog open={confirmingRemove} onOpenChange={setConfirmingRemove}>
        <DialogContent
          title={`Remove ${integration.name}?`}
          description="This removes the project connection. Imported work items and their source history are kept."
        >
          {remove.isError && <ErrorNote>{errorMessage(remove.error)}</ErrorNote>}
          <DialogFooter>
            <Button variant="secondary" disabled={remove.isPending} onClick={() => setConfirmingRemove(false)}>
              Cancel
            </Button>
            <Button variant="danger" loading={remove.isPending} onClick={removeConnection}>
              Remove
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

export function IntegrationsPanel({ repo }: { repo: string }) {
  const integrations = useRepoIntegrations(repo)
  const { can } = useCan()
  const access = can('repo_settings', repo)
  const disabled = !access.allowed
  const create = useCreateIntegration(repo)
  const [adding, setAdding] = useState(false)

  const saveNew = (body: IntegrationRequest) =>
    create.mutate(body, {
      onSuccess: () => {
        setAdding(false)
        toast({ variant: 'success', title: 'Added the project integration' })
      },
    })

  return (
    <div className="flex flex-col gap-4">
      {disabled && access.reason && <Notice>{access.reason}</Notice>}
      {!adding && (
        <div className="flex justify-end">
          <Tip content={disabled ? (access.reason ?? undefined) : undefined}>
            <Button
              variant="primary"
              disabled={disabled}
              onClick={() => {
                create.reset()
                setAdding(true)
              }}
            >
              Add integration
            </Button>
          </Tip>
        </div>
      )}
      {adding && (
        <Panel title="Add integration">
          <IntegrationForm
            disabled={disabled}
            pending={create.isPending}
            error={create.error}
            onSave={saveNew}
            onCancel={() => setAdding(false)}
          />
        </Panel>
      )}
      <Panel title="Project integrations">
        <p className="mb-4 max-w-2xl text-sm text-muted">
          Configure project-owned connections for importing work. Each connection is managed separately.
        </p>
        {integrations.isPending ? (
          <div role="status" className="flex items-center gap-3 text-sm text-muted">
            <Skeleton className="h-5 w-32" />
            <span>Loading project integrations…</span>
          </div>
        ) : integrations.isError ? (
          <div className="flex flex-col items-start gap-3">
            <ErrorNote>Couldn&apos;t load project integrations: {errorMessage(integrations.error)}</ErrorNote>
            <Button variant="secondary" onClick={() => void integrations.refetch()}>
              Retry
            </Button>
          </div>
        ) : integrations.data.length === 0 ? (
          <p className="text-sm text-muted">No project integrations configured.</p>
        ) : (
          <div className="flex flex-col gap-4">
            {integrations.data.map((integration) => (
              <IntegrationCard
                key={integration.id}
                integration={integration}
                repo={repo}
                disabled={disabled}
                reason={access.reason}
              />
            ))}
          </div>
        )}
      </Panel>
    </div>
  )
}
