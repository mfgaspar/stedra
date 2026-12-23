/** The audited actions (docs/api.md, Audit) with readable labels. */
export const ACTION_LABEL: Record<string, string> = {
  sign_in: 'Signed in',
  add_repo: 'Added a project',
  remove_repo: 'Removed a project',
  server_settings: 'Changed server settings',
  repo_settings: 'Changed project settings',
  member_set: 'Gave a role',
  member_remove: 'Removed a member',
  start_run: 'Started a run',
  resume_run: 'Resumed a run',
  abort_run: 'Aborted a run',
  decide_gate: 'Decided a gate',
  grill_start: 'Started Intention & Foundation',
  grill_change_preset: 'Changed Grill document guidance',
  grill_attachment_upload: 'Attached Grill source material',
  start_build: 'Started a build',
  work_item_create: 'Created a work item',
  work_item_edit: 'Edited a work item',
  work_item_delete: 'Deleted a work item',
  work_item_start: 'Started a work item',
  work_item_pause: 'Paused a work item',
  work_item_resume: 'Resumed a work item',
  work_item_retry: 'Retried a work item',
  work_item_mark_completed: 'Marked a work item completed',
  work_item_abort: 'Aborted a work item',
  work_item_gate: 'Decided a work item gate',
  work_item_import: 'Imported work items',
  execution_fallback: 'Execution fallback',
  document_upload: 'Attached files',
}

/** The refusals the server records today (docs/api.md, Audit). */
export const DENIED_ACTIONS = ['view', 'work', 'approve', 'manage_members', 'repo_settings', 'admin']

const DENIED_LABEL: Record<string, string> = {
  view: 'viewing',
  work: 'changing work',
  approve: 'approving',
  manage_members: 'managing members',
  repo_settings: 'changing repo settings',
  read_repo_audit: 'reading the audit', // older servers refused repo= to non-Superusers
  admin: 'an Admin action',
}

/** Every action the filter offers, in the order docs/api.md lists them. */
export const AUDIT_ACTIONS = [...Object.keys(ACTION_LABEL), ...DENIED_ACTIONS.map((a) => `denied:${a}`)]

export function actionLabel(action: string): string {
  if (action.startsWith('denied:')) {
    const what = action.slice('denied:'.length)
    return `Refused ${DENIED_LABEL[what] ?? what.replace(/_/g, ' ')}`
  }
  return ACTION_LABEL[action] ?? action.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())
}

/** Actors that aren't people. */
export const SYSTEM_ACTORS = ['service', 'local', 'scheduler', 'stedra'] as const

export const SYSTEM_ACTOR_LABEL: Record<string, string> = {
  service: 'API token (service)',
  local: 'Local (no sign-in)',
  scheduler: 'Scheduler',
  stedra: 'Stedra',
}

export const isSystemActor = (id: string) => (SYSTEM_ACTORS as readonly string[]).includes(id)

const rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 365 * 24 * 3600],
  ['month', 30 * 24 * 3600],
  ['week', 7 * 24 * 3600],
  ['day', 24 * 3600],
  ['hour', 3600],
  ['minute', 60],
]

/** "5 minutes ago", "yesterday", "just now". */
export function relativeTime(iso: string, now = Date.now()): string {
  const secs = (new Date(iso).getTime() - now) / 1000
  const abs = Math.abs(secs)
  if (abs < 45) return 'just now'
  for (const [unit, size] of UNITS) {
    if (abs >= size) return rtf.format(Math.round(secs / size), unit)
  }
  return rtf.format(Math.round(secs / 60), 'minute')
}

const absFmt = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'medium' })

/** "Nov 27, 2026, 11:02:36 PM" in the viewer's time zone. */
export const absoluteTime = (iso: string) => absFmt.format(new Date(iso))

/** `run_01M8FKWJNRZS1F2Q6502KDNG78` → `run_…KDNG78`. */
export const shortId = (id: string) => {
  const m = /^([a-z]+_)(.+)$/.exec(id)
  return m && m[2].length > 8 ? `${m[1]}…${m[2].slice(-6)}` : id
}
