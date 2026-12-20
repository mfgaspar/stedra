import { engineChoices } from '@/api/engines'
import type { BacklogProvider, Engine, Priority, StartMode, WorkItemInputs, WorkItemType } from '@/api/types'

/** What the type toggle binds: the branch label and the workflow the server runs. */
export const TYPE_META: Record<WorkItemType, { label: string; prefix: string; workflow: string; workflowName: string }> = {
  feature: { label: 'Feature', prefix: 'feat/', workflow: 'automated', workflowName: 'Stedra Automated Flow' },
  bug: { label: 'Bug', prefix: 'fix/', workflow: 'bugfix', workflowName: 'Bug fix' },
}

export const ENGINES: { value: Engine; label: string }[] = engineChoices()

export const PRIORITIES: { value: Priority; label: string }[] = [
  { value: 'P0', label: 'P0 — Critical' },
  { value: 'P1', label: 'P1 — High' },
  { value: 'P2', label: 'P2 — Normal' },
]

export const START_MODES: { value: StartMode; label: string; description: string }[] = [
  { value: 'manual', label: 'Manual', description: 'Waits for a person to start it.' },
  {
    value: 'auto',
    label: 'Start automatically when capacity frees up',
    description: 'The scheduler starts it by priority, then age, when a run slot is free.',
  },
]

export type PipelineInput = keyof WorkItemInputs

export const PIPELINE_INPUTS: { key: PipelineInput; description: string }[] = [
  { key: 'with_checklist', description: 'Add a requirements-quality checklist after planning.' },
]

/** The inputs the type's default workflow declares, used until the chosen definition loads. */
export const FALLBACK_INPUTS: Record<WorkItemType, PipelineInput[]> = {
  feature: ['with_checklist'],
  bug: [],
}

export const PROVIDERS: { value: BacklogProvider; label: string; short: string }[] = [
  { value: 'jira', label: 'Jira Cloud', short: 'Jira' },
  { value: 'azure_devops', label: 'Azure DevOps', short: 'Azure DevOps' },
  { value: 'github', label: 'GitHub Issues', short: 'GitHub' },
]

export const NO_TEST_COMMAND = "This repo has no test command; this workflow can't start until a Superuser sets one"

/** What Import says when the server has no backlog to offer (sample data off, no integration). */
export const NOT_CONNECTED = {
  title: 'No backlog integration is connected',
  description: (provider: string) =>
    `Nothing can be read from ${provider} yet. To try importing with made-up issues, start the server with --sample-data.`,
}

/** The server sent no items because it has no source for them (not because the board is empty). */
export const noBacklog = (b: { connected: boolean; items: unknown[] } | undefined) =>
  !!b && !b.connected && b.items.length === 0
