import type { WorkflowSummary, WorkItemType } from '@/api/types'
import { workflowSupportsItemType } from '@/features/workflows/workItemScope'
import { Field, Select, SelectContent, SelectItem, SelectTrigger } from '@/ui'

export const DEFAULT_WORKFLOW = { feature: 'automated', bug: 'bugfix' } as const

/** The workflows a work item can run: the server's and this project's own (`.compose/workflows`). */
export function WorkflowField({
  label,
  hint,
  type,
  value,
  workflows,
  disabled,
  onChange,
}: {
  label: string
  hint: string
  type: WorkItemType
  value: string
  workflows: WorkflowSummary[] | undefined
  disabled: boolean
  onChange: (id: string) => void
}) {
  const choices = (workflows ?? []).filter(
    (w) =>
      w.work_item !== false &&
      !w.shadowed &&
      !w.error &&
      workflowSupportsItemType(w, type),
  )
  const known = workflows?.find((w) => w.id === value)
  const incompatible = known && !workflowSupportsItemType(known, type)
  const listed =
    choices.some((w) => w.id === value) || incompatible
      ? choices
      : [{ id: value, name: value, source: '' } as WorkflowSummary, ...choices]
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
