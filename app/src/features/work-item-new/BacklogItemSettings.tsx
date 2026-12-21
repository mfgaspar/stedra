import { engineChoices } from '@/api/engines'
import type { BacklogItem, Engine, ImportItemSettings, WorkflowSummary } from '@/api/types'
import { workflowSupportsItemType } from '@/features/workflows/workItemScope'
import { Field, Select, SelectContent, SelectItem, SelectTrigger } from '@/ui'
import { TYPE_META } from './meta'

const ENGINES = engineChoices('auto (project default)')

export interface BacklogItemDefaults {
  workflow: string
  engine: Engine
}

function itemWorkflowChoices(
  item: BacklogItem,
  workflows: WorkflowSummary[] | undefined,
  defaultWorkflow: string,
) {
  const supportsType = (workflow: WorkflowSummary) => workflowSupportsItemType(workflow, item.type)
  const choices = (workflows ?? [])
    .filter(
      (workflow) =>
        !workflow.error &&
        (workflow.work_item ?? workflow.id === defaultWorkflow) &&
        supportsType(workflow),
    )
    .map(({ id, name, description }) => ({ id, name, description }))
  const knownDefault = workflows?.find((workflow) => workflow.id === defaultWorkflow)
  if (!choices.some((workflow) => workflow.id === defaultWorkflow) && (!knownDefault || supportsType(knownDefault))) {
    const name =
      knownDefault?.name ??
      (defaultWorkflow === TYPE_META[item.type].workflow ? TYPE_META[item.type].workflowName : defaultWorkflow)
    choices.unshift({ id: defaultWorkflow, name, description: '' })
  }
  const knownPicked = item.workflow && workflows?.find((workflow) => workflow.id === item.workflow)
  if (
    item.workflow &&
    !choices.some((workflow) => workflow.id === item.workflow) &&
    (!knownPicked || supportsType(knownPicked))
  ) {
    choices.push({ id: item.workflow, name: item.workflow, description: '' })
  }
  return choices
}

export function resolvedBacklogItemSettings(
  item: BacklogItem,
  settings: ImportItemSettings = {},
  defaults: BacklogItemDefaults = {
    workflow: TYPE_META[item.type].workflow,
    engine: 'auto',
  },
): { workflow: string; engine: Engine } {
  return {
    workflow: settings.workflow ?? defaults.workflow,
    engine: settings.engine ?? defaults.engine,
  }
}

export function BacklogItemSettings({
  item,
  settings = {},
  defaults,
  workflows,
  showWorkflowLabel = true,
  showEngine = true,
  disabled = false,
  onChange,
}: {
  item: BacklogItem
  settings?: ImportItemSettings
  defaults: BacklogItemDefaults
  workflows: WorkflowSummary[] | undefined
  showWorkflowLabel?: boolean
  showEngine?: boolean
  disabled?: boolean
  onChange: (settings: ImportItemSettings) => void
}) {
  const resolved = resolvedBacklogItemSettings(item, settings, defaults)
  const choices = itemWorkflowChoices(item, workflows, defaults.workflow)

  function changeWorkflow(workflow: string) {
    const next = { ...settings }
    if (workflow === defaults.workflow) delete next.workflow
    else next.workflow = workflow
    onChange(next)
  }

  function changeEngine(engine: string) {
    const choice = ENGINES.find((candidate) => candidate.value === engine)
    if (!choice) return
    const next = { ...settings }
    if (choice.value === defaults.engine) delete next.engine
    else next.engine = choice.value
    onChange(next)
  }

  const workflowSelect = (
    <Select value={resolved.workflow} disabled={disabled} onValueChange={changeWorkflow}>
      <SelectTrigger
        aria-label={`Workflow for ${item.source_key}`}
        density="compact"
        className="w-full min-w-0 gap-1 [&>span]:min-w-0 [&>span]:truncate"
      />
      <SelectContent>
        {choices.map((workflow) => (
          <SelectItem key={workflow.id} value={workflow.id}>
            {workflow.name} ({workflow.id})
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )

  return (
    <div className={`grid min-w-0 gap-2 ${showEngine ? 'grid-cols-2' : 'grid-cols-1'}`}>
      {showWorkflowLabel ? (
        <Field label="Workflow" className="min-w-0">
          {workflowSelect}
        </Field>
      ) : (
        <div className="min-w-0">{workflowSelect}</div>
      )}
      {showEngine && (
        <Field label="Coding agent" className="min-w-0">
          <Select
            value={resolved.engine}
            disabled={disabled}
            onValueChange={changeEngine}
          >
            <SelectTrigger
              aria-label={`Coding agent for ${item.source_key}`}
              className="w-full min-w-0 gap-1 px-2 [&>span]:min-w-0 [&>span]:truncate"
            />
            <SelectContent>
              {ENGINES.map((engine) => (
                <SelectItem key={engine.value} value={engine.value}>
                  {engine.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
      )}
    </div>
  )
}
