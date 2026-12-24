import { ROLE_LABEL } from '@/api/access'
import type { AuditEntry, Role } from '@/api/types'

/** One line of an entry's detail, in words. */
export interface DetailField {
  key: string
  label: string
  /** A list shows as chips; a long text as a quoted block. */
  value: string | string[]
  kind: 'text' | 'code' | 'quote' | 'list'
}

type Detail = Record<string, unknown>

const str = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v.trim() : typeof v === 'number' ? String(v) : null)
const list = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : [])
const clip = (s: string, n = 80) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s)
const quote = (s: string) => `“${clip(s)}”`
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
const role = (v: unknown) => ROLE_LABEL[v as Role] ?? str(v)
const humanize = (s: string) => s.replace(/[_-]+/g, ' ').replace(/^./, (c) => c.toUpperCase())
/** `clarify-gate` → `Clarify gate`; `approve` → `Approve`. */
const step = (v: unknown) => (str(v) ? humanize(str(v)!) : null)

const join = (...parts: (string | null | false | undefined)[]) => parts.filter(Boolean).join(' · ') || null

/** Field names, in words. Unknown fields fall back to their name, humanized. */
const FIELD_LABEL: Record<string, string> = {
  admin: 'Signed in as',
  source: 'Source',
  source_key: 'Source key',
  kind: 'Fallback kind',
  engine: 'Engine',
  requested: 'Requested',
  effective: 'Effective',
  import: 'Imported',
  provider: 'Imported from',
  source_keys: 'Items',
  name: 'Project',
  delete_clone: 'Clone deleted',
  capacity: 'Items running at once',
  test_command: 'Test command',
  allowed_tools: 'Tools an agent may use',
  default_engine: 'Default engine',
  feature_workflow: 'Feature workflow',
  bug_workflow: 'Bug workflow',
  user_id: 'Person',
  email: 'Email',
  role: 'Role',
  member: 'Member',
  workflow: 'Workflow',
  choice: 'Choice',
  step_id: 'Step',
  note: 'Note',
  reason: 'Reason',
  message: 'Message',
  mode: 'Mode',
  preset: 'Document guidance',
  session_id: 'Grill session',
  error: 'Why it didn’t start',
  questions: 'Questions answered',
  by: 'On behalf of',
  turn: 'Turn',
  type: 'Type',
  title: 'Title',
  fields: 'Changed',
  auto: 'Started by',
  needs: 'Needed role',
  paths: 'Files',
  demo_sample: 'Illustrative sample',
}

const FIELD_ORDER = Object.keys(FIELD_LABEL)

/** Text fields people wrote: shown as a quote. */
const QUOTED = new Set(['note', 'reason', 'message', 'error'])
/** Values that are commands, ids or names: shown in mono. */
const CODE = new Set([
  'feature_workflow',
  'bug_workflow',
  'test_command',
  'source_key',
  'user_id',
  'session_id',
  'step_id',
  'workflow',
  'member',
  'engine',
  'requested',
  'effective',
])

function fieldValue(key: string, value: unknown): DetailField['value'] | null {
  if (value === null || value === undefined || value === '') return null
  if (Array.isArray(value)) return value.length ? value.map((v) => (typeof v === 'object' ? JSON.stringify(v) : String(v))) : null
  if (key === 'admin') return value ? 'Admin' : 'Not an Admin'
  if (key === 'auto') return value ? 'The scheduler (auto start)' : 'A person'
  if (key === 'role' || key === 'needs') return role(value)
  if (['choice', 'type', 'mode', 'provider', 'source', 'kind'].includes(key)) return humanize(String(value))
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** The entry's detail as labelled fields, the known ones first. */
export function detailFields(entry: AuditEntry): DetailField[] {
  const detail = (entry.detail ?? {}) as Detail
  const keys = Object.keys(detail).sort((a, b) => {
    const ia = FIELD_ORDER.indexOf(a)
    const ib = FIELD_ORDER.indexOf(b)
    return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib) || a.localeCompare(b)
  })
  const fields: DetailField[] = []
  for (const key of keys) {
    const value = fieldValue(key, detail[key])
    if (value === null) continue
    const kind: DetailField['kind'] = Array.isArray(value)
      ? 'list'
      : QUOTED.has(key)
        ? 'quote'
        : CODE.has(key)
          ? 'code'
          : 'text'
    fields.push({ key, label: FIELD_LABEL[key] ?? humanize(key), value, kind })
  }
  return fields
}

/** One line saying what happened beyond the action's label, or null when the label says it all. */
export function summary(entry: AuditEntry): string | null {
  const d = (entry.detail ?? {}) as Detail
  switch (entry.action) {
    case 'sign_in':
      return d.admin ? 'As an Admin' : null
    case 'add_repo':
      return str(d.source) ? `From ${str(d.source)}` : null
    case 'remove_repo':
      return join(str(d.name), d.delete_clone === true && 'clone deleted')
    case 'server_settings':
      return str(d.capacity) ? `Up to ${plural(Number(d.capacity), 'item')} running at once` : null
    case 'repo_settings':
      return join(
        str(d.test_command) && `Tests: ${str(d.test_command)}`,
        str(d.default_engine) && `engine ${str(d.default_engine)}`,
      )
    case 'member_set':
      return join(str(d.email) ?? str(d.user_id), role(d.role) && `as ${role(d.role)}`)
    case 'member_remove':
      return str(d.member)
    case 'start_run':
    case 'start_build':
      return str(d.workflow) ? `Workflow ${str(d.workflow)}` : null
    case 'resume_run':
      return str(d.choice) ? `Chose ${step(d.choice)}` : null
    case 'decide_gate':
    case 'work_item_gate':
      return join(
        str(d.choice) && (str(d.step_id) ? `${step(d.choice)} at ${step(d.step_id)}` : `${step(d.choice)}`),
        str(d.note) && quote(str(d.note)!),
      )
    case 'abort_run':
    case 'work_item_abort':
      return str(d.reason) ? quote(str(d.reason)!) : null
    case 'work_item_mark_completed':
      return str(d.reason) ? quote(str(d.reason)!) : null
    case 'grill_start':
      return str(d.preset) ? `${humanize(str(d.preset)!)} document guidance` : null
    case 'grill_change_preset':
      return str(d.preset) ? `${humanize(str(d.preset)!)} document guidance` : null
    case 'grill_attachment_upload': {
      const paths = list(d.paths)
      return paths.length ? paths.map((x) => x.split('/').pop()).join(', ') : null
    }
    case 'work_item_create':
      if (d.import === true) return join(str(d.source) && `Imported from ${humanize(str(d.source)!)}`, str(d.source_key))
      return join(str(d.type) && humanize(str(d.type)!), str(d.title) && quote(str(d.title)!), str(d.workflow) && `workflow ${str(d.workflow)}`)
    case 'work_item_edit': {
      const f = list(d.fields).map((x) => x.replace(/_/g, ' '))
      return f.length ? `Changed ${f.join(', ')}` : null
    }
    case 'work_item_delete':
      return str(d.title) ? quote(str(d.title)!) : null
    case 'work_item_start':
      return d.auto === true ? 'Started automatically by the scheduler' : null
    case 'document_upload': {
      const paths = list(d.paths)
      return paths.length ? paths.map((x) => x.split('/').pop()).join(', ') : null
    }
    case 'work_item_import': {
      const keys = list(d.source_keys)
      return join(keys.length > 0 && plural(keys.length, 'item'), str(d.provider) && `from ${humanize(str(d.provider)!)}`)
    }
    case 'execution_fallback': {
      const kind = str(d.kind)
      const effective = str(d.effective)
      if (!kind || !effective) return null
      const behavior = kind === 'model' && effective === 'auto' ? 'automatic model selection' : humanize(effective)
      return `${humanize(kind)} fallback · using ${behavior}`
    }
    default:
      if (entry.action.startsWith('denied:')) return role(d.needs) ? `Needs the ${role(d.needs)} role` : null
      return null
  }
}
