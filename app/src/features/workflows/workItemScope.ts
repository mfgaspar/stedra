import type { WorkflowSummary, WorkItemType } from '@/api/types'

export function workflowSupportsItemType(
  workflow: Pick<WorkflowSummary, 'scope' | 'work_item_types'>,
  type: WorkItemType,
): boolean {
  if (workflow.scope != null) {
    return workflow.scope === 'both' || workflow.scope === type
  }
  return !workflow.work_item_types || workflow.work_item_types.includes(type)
}
