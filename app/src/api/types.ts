/*
 * Types for the Stedra server API (docs/api.md), derived from real demo-server responses
 * (app/dev/fixtures/*.json). Field names are the server's (snake_case) so responses are used
 * as they come, with no mapping layer.
 */

// ------------------------------------------------------------------ shared

/** ISO 8601 datetime string as the server sends it. */
export type IsoDate = string

export type Role = 'member' | 'tech_lead' | 'superuser'
export type Engine = 'auto' | 'claude' | 'copilot' | 'cursor' | 'codex' | 'antigravity'
export type Priority = 'P0' | 'P1' | 'P2'
export type StartMode = 'manual' | 'auto'
export type WorkItemType = 'feature' | 'bug'
export type WorkflowItemScope = WorkItemType | 'both'
export type WorkItemStatus = 'pending' | 'queued' | 'started' | 'stopped' | 'needs_attention' | 'completed' | 'blocked' | 'buggy'
export type RunStatus = 'created' | 'running' | 'paused' | 'completed' | 'failed' | 'aborted'
export type ExecStatus = 'pending' | 'running' | 'completed' | 'failed' | 'skipped' | 'paused' | 'aborted'
/** Opaque project integration ID, passed as `provider` to the backlog API. */
export type BacklogProvider = string
export type IntegrationKind = 'jira' | 'azure_devops' | 'github' | 'webhook'

export interface JiraIntegrationConfig {
  base_url: string
  project_key: string
  account_email?: string
  jql_filter?: string
  bug_issue_types?: string[]
}

export interface AzureDevOpsIntegrationConfig {
  organization: string
  project: string
  wiql_query?: string
  bug_work_item_types?: string[]
}

export interface GitHubIntegrationConfig {
  owner: string
  repo: string
  state?: 'open' | 'closed' | 'all'
  bug_labels?: string[]
}

export interface WebhookIntegrationConfig {
  url: string
  items_path: string
  fields: {
    source_key: string
    title: string
    type: string
    spec: string
    engine?: string
    source_url?: string
  }
}

export type IntegrationRequest =
  | { kind: 'jira'; name: string; config: JiraIntegrationConfig; secret_env: string | null }
  | { kind: 'azure_devops'; name: string; config: AzureDevOpsIntegrationConfig; secret_env: string | null }
  | { kind: 'github'; name: string; config: GitHubIntegrationConfig; secret_env: string | null }
  | { kind: 'webhook'; name: string; config: WebhookIntegrationConfig; secret_env: string | null }

export type IntegrationCreateResponse = { id: string }

export type IntegrationTestResult = { ok: true } | { ok: false; error: string }

export type RepoIntegration = IntegrationRequest & {
  id: string
  /** Whether the provider configuration and referenced server secret are available. */
  complete: boolean
}

export interface Tokens {
  input: number
  output: number
  cache_read: number
  cache_write: number
}

export interface Diff {
  files: number
  added: number
  removed: number
}

// ------------------------------------------------------------------ server, me, health

export interface ServerInfo {
  name: string
  version: string
  auth: {
    enabled: boolean
    issuer: string | null
    client_id: string | null
  }
}

export interface Me {
  id: string
  name: string
  email: string | null
  admin: boolean
  kind: 'person' | 'service' | 'local' | 'scheduler'
  /** Role per repo **name**. */
  repos: Record<string, Role>
}

export interface Health {
  status: string
  version: string
  active_runs: string[]
}

// ------------------------------------------------------------------ repos

export interface Repo {
  id: string
  name: string
  path: string
  origin_url: string | null
  default_branch: string
  created_at: IsoDate
}

/** POST /repos: exactly one of path or url. */
export type AddRepoBody = { name?: string } & ({ path: string; url?: never } | { url: string; path?: never })

export interface RemoveRepoResult {
  removed: string
}

// ------------------------------------------------------------------ settings, members, users

export interface ServerSettings {
  capacity: number
  slots_in_use: number
}

export interface ServerSettingsBody {
  capacity: number
}

export interface RepoSettings {
  test_command: string | null
  allowed_tools: string
  default_engine: Engine
  /** What a new feature / bug runs unless it picks another (older servers: absent). */
  feature_workflow?: string
  bug_workflow?: string
}

export interface RepoSettingsBody {
  test_command?: string | null
  allowed_tools?: string
  default_engine?: Engine
  feature_workflow?: string
  bug_workflow?: string
}

export interface Member {
  user_id: string | null
  name: string | null
  email: string | null
  role: Role
  /** Added by email, hasn't signed in yet. */
  pending: boolean
  added_by: string
  added_at: IsoDate
  last_seen: IsoDate | null
}

/** `PUT /repos/{repo}/members/{who}` with `{role}`: `who` is a signed-in user's id or an email. */
export interface SetMemberArgs {
  who: string
  role: Role
}

export interface User {
  id: string
  name: string
  email: string | null
  last_seen: IsoDate | null
}

// ------------------------------------------------------------------ work items

export interface WaitingFor {
  kind: 'gate' | 'question' | string
  step_id: string | null
  role: Role | null
}

export interface Progress {
  step: number
  of: number
}

export interface PassCount {
  passed: number
  total: number
}

/** The demo test matrix is sample data, never evidence of tests actually run. */
export interface Scores {
  placeholder: true
  tests: {
    placeholder: true
    unit: PassCount
    integration: PassCount
    e2e: PassCount
    security_lint: PassCount
  }
}

/** Current committed branch assessment, independent of the selected historical run. */
export interface ChangeAssessment {
  version: 1
  as_of: IsoDate
  merge: {
    status: 'fast_forward' | 'diverged' | 'already_integrated' | 'unknown'
    target_branch: string
    target_sha: string | null
    feature_sha: string | null
    trial: 'clean' | 'conflicts' | 'not_needed' | 'unknown'
    conflicting_paths: string[]
    uncommitted_changes: boolean | null
    reason: string | null
  }
  blast_radius: { status: 'unknown'; reason: string }
  production_disruption: { status: 'unknown'; reason: string }
}

export interface WorkItemInputs {
  with_checklist?: boolean
}

export interface WorkItem {
  id: string
  /** Same as id: `CB-<n>`. */
  key: string
  number: number
  repo_id: string
  type: WorkItemType
  title: string
  spec: string
  priority: Priority
  start_mode: StartMode
  queued: boolean
  engine: Engine
  inputs: WorkItemInputs
  source: 'manual' | IntegrationKind | 'rest'
  source_integration_id?: string | null
  source_key: string | null
  source_url: string | null
  created_by: string
  created_at: IsoDate
  updated_at: IsoDate
  feature_id: string | null
  run_ids: string[]
  start_error: string | null
  abort_reason: string | null
  aborted_by: string | null
  archived: boolean
  /** `feat/` or `fix/`. */
  label: string
  /** The workflow the item runs: the type's default (`automated` / `bugfix`) or one picked for it. */
  workflow: string
  status: WorkItemStatus
  reason: string | null
  /** Latest run's checklist verification, when available. */
  verification?: {
    outcome: 'verified' | 'buggy'
    blocked?: boolean
    tasks: { id: string | null; reason: string; next_action: string }[]
  } | null
  waiting_for: WaitingFor | null
  /** The latest run. */
  run_id: string | null
  /** The latest run's status (null before the first run). */
  run_status: RunStatus | null
  branch: string | null
  current_step: string | null
  progress: Progress | null
  cost_usd: number
  diff: Diff
  /** Completed items only, always placeholders. */
  scores?: Scores
  /** Review scores from the latest successfully completed run, for completed Features. */
  review_scores?: ReviewScores | null
}

/** GET /repos/{repo}/work-items/{key}: the item plus its audit entries, newest first. */
export interface WorkItemDetail extends WorkItem {
  audit: AuditEntry[]
}

/** POST .../work-items (201): a refused `start: true` carries start_error. */
export type CreatedWorkItem = WorkItem

export interface WorkItemFilters {
  status?: WorkItemStatus
  type?: WorkItemType
  q?: string
}

export interface NewWorkItemBody {
  type: WorkItemType
  title: string
  spec: string
  priority?: Priority
  start_mode?: StartMode
  queued?: boolean
  engine?: Engine
  /** Default: the type's (`automated` for a feature, `bugfix` for a bug). */
  workflow?: string
  inputs?: WorkItemInputs
  start?: boolean
}

export type EditWorkItemBody = Partial<Omit<NewWorkItemBody, 'start'>>

export interface AbortBody {
  reason: string
}

export interface GateBody {
  choice: string
  note?: string
  selected_skills?: string[]
}

export interface ImportBody {
  provider: BacklogProvider
  source_keys: string[]
  start_mode?: StartMode
  engine?: Engine
  item_settings?: Record<string, ImportItemSettings>
  overrides?: Record<string, ImportOverride>
  request_id?: string
}

export interface ImportItemSettings {
  workflow?: string
  engine?: Engine
}

export interface ImportOverride {
  title: string
  spec: string
}

export interface ImportReviewRequest {
  provider: BacklogProvider
  item: BacklogItem
  start_mode?: StartMode
  workflow?: string
  engine?: Engine
  request_id?: string
}

export type ImportReviewResult =
  | { status: 'imported'; item: WorkItem; notices?: string[] }
  | { status: 'needs_discussion'; reason: string; notices?: string[] }

export interface ImportSourceContext {
  provider: BacklogProvider
  item: BacklogItem
}

export interface DraftSourceContext {
  provider: BacklogProvider
  source_key: string
  title: string
  type: WorkItemType
  spec: string
}

// ------------------------------------------------------------------ dashboard, backlog

export interface StatusCount {
  total: number
  features: number
  bugs: number
}

export interface Dashboard {
  counts: Record<WorkItemStatus | 'archived', StatusCount>
  spend_usd: number
  attention: WorkItem[]
}

export interface ProjectSpend {
  spend_usd: number
  intention_foundation_usd: number
  work_items_usd: number
  other_usd: number
}

export interface DateWindow {
  /** ISO datetime, inclusive. */
  since?: string
  /** ISO datetime, exclusive. */
  until?: string
  /** Include all recorded costs through now, ignoring since and until. */
  all_time?: boolean
}

export interface BacklogItem {
  source_key: string
  source_url?: string | null
  title: string
  type: WorkItemType
  workflow: string
  engine: Engine
  spec: string
}

export interface Backlog {
  provider: BacklogProvider
  connected: boolean
  board: string
  sample: boolean
  items: BacklogItem[]
}

export interface BacklogProviderInfo {
  id: BacklogProvider
  name: string
  kind: IntegrationKind
  complete: true
}

// ------------------------------------------------------------------ runs

export interface RunBrief {
  id: string
  workflow_id: string
  workflow_version: string
  status: RunStatus
  repo: string | null
  feature: string | null
  current_step_id: string | null
  parent_run_id: string | null
  engine: string | null
  paused_by: string | null
  created_at: IsoDate
  started_at: IsoDate | null
  ended_at: IsoDate | null
  /** May hold an old message even when the run completed: never decide failure on it. */
  error: string | null
}

/** 202 answer of anything that starts a run. */
export interface StartedRun extends RunBrief {
  run_id: string
  warnings: string[]
}

export interface WorkflowQuestion {
  id: string
  round?: number
  kind: 'setup' | 'gap' | 'conflict' | 'review' | 'approval' | string
  document: string | null
  area?: string | null
  question: string
  details?: string[]
  options: string[]
  recommended: string | null
  free_text: boolean
  approver: string | null
  answer: string | null
  answered_by?: string | null
  answered_at?: IsoDate | null
  obsolete?: boolean
}

/** Where a paused run waits: a gate or workflow questions. */
export interface RunWaiting {
  run_id: string
  key: string
  step_id: string
  message?: string | null
  options?: string[] | null
  skills?: { package: string; description: string }[]
  reason?: string | null
  questions: WorkflowQuestion[] | null
}

export type StepType = 'command' | 'if' | 'gate' | 'shell' | 'do-while' | 'workflow' | string

export interface ModelPricing {
  input_per_million_usd: number
  output_per_million_usd: number
  cache_read_per_million_usd: number
  cache_write_per_million_usd: number
}

/** One step execution; nesting is only through parent_exec_id. */
export interface RunStep {
  exec_id: string
  run_id: string
  step_id: string
  type: StepType
  parent_exec_id: string | null
  iteration: number | null
  attempt: number
  status: ExecStatus
  started_at: IsoDate | null
  ended_at: IsoDate | null
  duration_ms: number | null
  engine: string | null
  model: string | null
  pricing?: ModelPricing | null
  turns: number | null
  cost_usd: number
  tokens: Tokens
  changes: Diff
  error: string | null
}

export interface Totals {
  key: string | null
  cost_usd: number
  tokens: Tokens
  changes: Diff
  runs: number
}

export interface ReviewScores {
  code_quality?: number
  overall_risk?: number
  blast_radius?: number
  production_disruption?: number
}

export interface RunDetail extends RunBrief {
  worktree: string | null
  inputs: Record<string, unknown>
  outputs: Record<string, unknown> | null
  review_scores?: ReviewScores | null
  /** The server's verification result for this run, including reconstructed legacy reports. */
  verification?: { outcome: 'verified' | 'buggy'; blocked?: boolean } | null
  waiting: RunWaiting | null
  children: string[]
  steps: RunStep[]
  totals: Totals
  run_dir: string
}

export interface RunListItem extends RunBrief {
  cost_usd?: number
  [extra: string]: unknown
}

export interface ResumeBody {
  inputs?: Record<string, unknown>
  choice?: string
}

// ------------------------------------------------------------------ events

interface EventBase {
  seq: number
  ts: IsoDate
  run_id: string
}

export type EngineEventBody =
  | { kind: 'message'; text: string }
  | { kind: 'tool_call'; call_id: string; name: string; input: unknown }
  | { kind: 'tool_result'; call_id: string; output: string; is_error: boolean; duration_ms: number | null }
  | { kind: 'progress'; stage: 'thinking' | 'intent' | 'skill'; label: string | null; detail: string | null }
  | { kind: 'plan'; items: { text: string; status: 'pending' | 'in_progress' | 'completed' }[] }
  | {
      kind: 'notice'
      category: 'model' | 'mcp' | 'denied' | 'limit' | 'warning'
      label: string
      detail: string | null
      severity: 'info' | 'warning' | 'error'
    }
  | {
      kind: 'task'
      task_id: string
      description: string
      state: 'running' | 'completed' | 'failed' | 'stopped'
      summary: string | null
      tool_uses: number | null
      duration_ms: number | null
    }
  | { kind: 'text_delta'; message_id: string; text: string }
  | {
      kind: 'usage_update'
      usage: {
        input_tokens: number
        output_tokens: number
        cache_read_tokens: number
        cache_write_tokens: number
        cost_usd: number
        turns?: number
        estimated_cost_usd?: number
      }
    }

export type RunEvent =
  | (EventBase & { type: 'notice'; message: string })
  | (EventBase & { type: 'run_created'; feature?: string | null; warnings?: string[] })
  | (EventBase & { type: 'run_started'; workflow: string; feature?: string | null; worktree?: string | null })
  | (EventBase & {
      type: 'step_started'
      exec_id: string
      step_id: string
      key?: string
      step_type: StepType
      parent_exec_id: string | null
      name?: string | null
      quiet?: boolean
    })
  | (EventBase & {
      type: 'step_finished'
      exec_id: string
      step_id: string
      status: ExecStatus
      error: string | null
      cost_usd: number
    })
  | (EventBase & {
      type: 'engine_started'
      exec_id: string
      hook_exec_id: string | null
      task: string
      engine: string
      model: string | null
    })
  | (EventBase & { type: 'engine_event'; exec_id: string; hook_exec_id: string | null; event: EngineEventBody })
  | (EventBase & {
      type: 'hook_started'
      hook_exec_id: string
      exec_id: string | null
      event: string
      name: string
      kind: string
    })
  | (EventBase & {
      type: 'hook_finished'
      hook_exec_id: string
      exec_id: string | null
      event: string
      name: string
      status: ExecStatus
      optional: boolean
      error: string | null
      cost_usd: number
    })
  | (EventBase & { type: 'changes_recorded'; exec_id: string; files: number; added: number; removed: number })
  | (EventBase & { type: 'gate_waiting'; exec_id: string; step_id: string; message: string; options: string[] })
  | (EventBase & { type: 'gate_decided'; exec_id: string; step_id: string; choice: string })
  | (EventBase & { type: 'run_paused'; step_id: string | null; reason: string | null })
  | (EventBase & { type: 'feature_committed'; sha: string; branch: string })
  | (EventBase & { type: 'feature_merged'; branch: string; [k: string]: unknown })
  | (EventBase & { type: 'feature_merge_pending'; branch: string; reason: string })
  | (EventBase & { type: 'run_finished'; status: RunStatus; outputs?: Record<string, unknown> })
  | (EventBase & { type: 'person_message'; turn: number; text: string; by?: string })

/**
 * The server may log other event types too;
 * they arrive as RunEvent-shaped objects whose `type` matches none of the above. Code
 * switching on `type` should keep a default branch.
 */
export type AnyRunEvent = RunEvent | (EventBase & { type: string; [k: string]: unknown })

export type RunEventType = RunEvent['type']

export interface EventsPage {
  run_id: string
  /** Typed as the known events so `switch (e.type)` narrows; keep a default branch. */
  events: RunEvent[]
  /** Last seq of the page (also on the final page): stop when a page comes back empty. */
  next: number | null
}

// ------------------------------------------------------------------ trace, changes, step

export interface TraceAction {
  seq: number
  kind: 'message' | 'tool_call' | 'tool_result' | string
  /** tool_result actions have null here: pair them with the preceding call by order. */
  tool_name: string | null
  /** A JSON string for tool calls, plain text for messages. */
  input: string | null
  result: string | null
  is_error: boolean
  duration_ms: number | null
  ts: IsoDate
}

export interface FileChange {
  path: string
  old_path: string | null
  /** git status letter: A, M, D, R… */
  status: FileChangeStatus
  added: number | null
  removed: number | null
}

export interface TraceHook {
  hook_exec_id: string
  event: string
  name: string
  kind: string
  optional: boolean
  status: ExecStatus
  duration_ms: number | null
  engine: string | null
  model: string | null
  turns: number | null
  cost_usd: number
  tokens: Tokens
  changes: Diff
  error: string | null
  actions: TraceAction[]
  files: FileChange[]
}

export interface TraceStep extends RunStep {
  actions: TraceAction[]
  hooks: TraceHook[]
}

export interface Trace {
  run_id: string
  status: RunStatus
  steps: TraceStep[]
  run_hooks: TraceHook[]
}

export interface StepChanges {
  exec_id: string
  run_id: string
  step_id: string
  iteration: number | null
  attempt: number
  status: ExecStatus
  files: FileChange[]
  summary: Diff
  hooks: { hook_exec_id: string; name: string; files: FileChange[]; summary?: Diff; [k: string]: unknown }[]
}

export interface Changes {
  run_id: string
  steps: StepChanges[]
  totals: Diff
}

/** GET /runs/{run}/steps/{exec_id}: the StepExec record plus changes, hooks and actions. */
export interface StepRecord {
  id: string
  run_id: string
  step_id: string
  step_type: StepType
  parent_exec_id: string | null
  iteration: number | null
  attempt: number
  status: ExecStatus
  started_at: IsoDate | null
  ended_at: IsoDate | null
  duration_ms: number | null
  output: Record<string, unknown> | null
  error: string | null
  engine?: string | null
  model?: string | null
  turns?: number | null
  cost_usd?: number
  changes: (FileChange & { hook_exec_id?: string | null })[]
  hooks: (Record<string, unknown> & { id: string; name: string; changes: FileChange[]; actions: number })[]
  actions: (TraceAction & { hook_exec_id?: string | null })[]
}

export type TestEvidenceGroup = 'unit' | 'integration' | 'e2e' | 'security_lint'
export type TestEvidenceCaseStatus = 'passed' | 'failed' | 'skipped'
export type TestEvidenceStatus = 'passed' | 'failed' | 'unknown'
export type TestEvidenceSource = 'framework' | 'output_derived' | 'unavailable'
export type TestReportState = 'generated' | 'unsupported' | 'invalid' | 'interrupted'

export interface TestCaseReport {
  name: string
  status: TestEvidenceCaseStatus
  detail: string | null
}

export interface TestReport {
  id: string
  schema_version: number
  run_id?: string | null
  step_id: string
  evidence_source?: TestEvidenceSource
  report_state?: TestReportState
  framework?: string | null
  reporter?: string | null
  group: TestEvidenceGroup
  suite: string
  status: TestEvidenceStatus
  process_status: TestEvidenceStatus
  inconsistent: boolean
  total: number | null
  passed: number | null
  failed: number | null
  skipped: number | null
  summary: string | null
  cases: TestCaseReport[]
}

// ------------------------------------------------------------------ workflows

export interface WorkflowSummary {
  id: string
  source: 'builtin' | 'repo' | string
  shadowed: boolean
  name: string
  version: string
  description: string
  error: string | null
  /** A work item can run it; older servers omit this flag. */
  work_item?: boolean
  /** Work-item scope; older servers omit it. */
  scope?: WorkflowItemScope | null
  /** Legacy API field; prefer `scope` when both are present. */
  work_item_types?: WorkItemType[]
}

export interface WorkflowInput {
  type: 'string' | 'boolean' | 'integer' | 'number' | string
  required: boolean
  default: unknown
  prompt: string | null
  description: string | null
  enum: string[] | null
}

interface StepDefBase {
  id: string
  name: string | null
  description: string | null
  quiet: boolean
  continue_on_error: boolean
  timeout: number | null
}

interface EngineFields {
  engine: string | null
  model: string | null
  reasoning_effort: string | null
  engine_options: Record<string, unknown>
  limits?: { max_cost_usd: number | null; max_turns: number | null }
}

export type WorkflowStepDef =
  | (StepDefBase & EngineFields & { type: 'command'; command: string; input: { args: string | null } })
  | (StepDefBase & EngineFields & { type: 'prompt'; prompt: string })
  | (StepDefBase & {
      type: 'shell'
      run: string
      env: Record<string, string>
      strict: boolean
      output_format: string
      capture: boolean
      capture_max_bytes: number
    })
  | (StepDefBase & {
      type: 'webhook'
      url: string
      payload: Record<string, unknown>
      token_env: string | null
    })
  | (StepDefBase & { type: 'if'; condition: string; then: WorkflowStepDef[]; else?: WorkflowStepDef[] | null })
  | (StepDefBase & {
      type: 'gate'
      message: string
      options: string[]
      verdict_input?: string | null
      on_reject: 'abort' | 'skip' | string
    })
  | (StepDefBase & { type: 'do-while'; condition: string; max_iterations: number; steps: WorkflowStepDef[] })
  | (StepDefBase & { type: 'workflow'; workflow: string; with?: Record<string, unknown> })

export interface WorkflowStage {
  name: string
  /** Top-level step ids. */
  steps: string[]
}

export interface WorkflowDefinition {
  schema_version: string
  workflow: EngineFields & {
    id: string
    name: string
    version: string
    author: string | null
    description: string | null
    tracking: boolean
    scope: WorkflowItemScope | 'repo'
    /** Run context; absent on older servers where `scope` meant run context. */
    execution_scope?: 'feature' | 'repo'
    /** Legacy workflow-definition field; prefer `scope` when present. */
    work_item_types?: WorkItemType[]
  }
  requires: { stedra_version: string | null; engines: string[] }
  inputs: Record<string, WorkflowInput>
  /** Optional grouping of top-level steps for the pipeline view (workflow.yml `stages:`). */
  stages?: WorkflowStage[] | null
  hooks: Record<string, unknown>
  outputs: Record<string, unknown>
  steps: WorkflowStepDef[]
}

export interface EffectiveHook {
  event: string
  name: string
  builtin: boolean
  position: string
  description: string
}

export interface Workflow {
  id: string
  source: string
  definition: WorkflowDefinition
  effective_hooks: EffectiveHook[]
  /** Original source, not a reconstruction from the normalized definition. */
  yaml?: string
  revision?: string
}

export interface ValidatedWorkflow {
  definition: WorkflowDefinition
  effective_hooks: EffectiveHook[]
}

export type PublishWorkflowBody =
  | { kind: 'copy'; yaml: string; basedOn: string }
  | { kind: 'update'; yaml: string; id: string; revision: string }

// ------------------------------------------------------------------ audit

export interface AuditEntry {
  id: string
  ts: IsoDate
  actor_id: string
  actor_name: string
  action: string
  repo_id: string | null
  work_item_id: string | null
  run_id: string | null
  detail: Record<string, unknown>
  result: 'ok' | 'denied' | string
}

export interface AuditPage {
  entries: AuditEntry[]
  /** Id of the last entry when a full page came back, else null. */
  next: string | null
}

export interface AuditFilters {
  repo?: string
  user?: string
  action?: string
  work_item?: string
  since?: string
  until?: string
  limit?: number
}

export interface StartBuildBody {
  spec: string
  workflow?: string
  feature?: string
  inputs?: Record<string, unknown>
}

// ------------------------------------------------------------------ costs

export type CostGroupBy = 'step' | 'run' | 'feature' | 'repo' | 'day'

export interface CostGroup extends Totals {
  label: string
}

export interface Costs {
  by: CostGroupBy
  filters: { repo: string | null; feature: string | null; run: string | null; since: string | null; until: string | null }
  groups: CostGroup[]
  total: Totals
}

export interface CostFilters {
  repo?: string
  feature?: string
  run?: string
  group_by?: CostGroupBy
  from?: string
  to?: string
}

// ------------------------------------------------------------------ files and documents

export type FileChangeStatus = 'A' | 'M' | 'D' | 'R' | 'C' | 'T'

/** One file a work item changed; `added`/`removed` are null for a binary file. */
export type ChangedFile = FileChange

/** GET .../work-items/{item}/files: the item's branch against where it started. */
export interface ItemFiles {
  branch: string | null
  base: string | null
  /** `worktree` (uncommitted edits included) or `branch`; null before the first run. */
  source: 'worktree' | 'branch' | null
  files: ChangedFile[]
  totals: { files: number; added: number; removed: number }
}

/** A file's content: UTF-8 text cut at 512 KB, or `binary` with no text. */
export interface FileContent {
  path: string
  source: string
  size: number
  binary: boolean
  truncated: boolean
  text: string | null
}

// ------------------------------------------------------------------ Intention Foundation Grill

export type GrillPreset = 'lean' | 'minimum' | 'shipped-defaults' | 'all'
export type GrillCoverageMode = 'optional' | 'mandatory'
export type GrillTurnStatus = 'queued' | 'running' | 'completed' | 'failed' | 'stopped' | 'needs_reconciliation'

export interface GrillPresetOption {
  id: GrillPreset
  label: string
  included_documents: string[]
  omitted_documents: string[]
}

export interface GrillSessionInfo {
  id: string
  status: 'active' | 'archived'
  version: number
  intention: string
  preset: GrillPreset
  preset_label: string
  custom_document_paths: string[] | null
  document_paths: string[]
  coverage_mode: GrillCoverageMode
  engine: string
  model: string | null
  branch: string
  created_at: IsoDate
  archived_at: IsoDate | null
}

export interface GrillTurn {
  id: string
  seq: number
  status: GrillTurnStatus
  payload: { text?: string; by?: string | null; attachments?: string[] }
  result: { status?: string; error?: string | null; usage?: { cost_usd?: number } } | null
  created_at: IsoDate
  updated_at: IsoDate
}

export interface GrillEvent {
  id: string
  seq: number
  kind: 'message' | 'activity' | 'progress' | 'status' | 'error' | 'usage'
  at: IsoDate
  by: string | null
  payload: Record<string, unknown>
}

export interface GrillAttachment {
  id: string
  relative_path: string
  size: number
  content_type: string | null
  created_at: IsoDate
}

export interface GrillSessionView {
  session: GrillSessionInfo | null
  turns?: GrillTurn[]
  events?: GrillEvent[]
  attachments?: GrillAttachment[]
  spend_usd: number
  /** Documents written in this session that the default branch does not have yet. */
  unpublished?: boolean
}

export interface GrillDocuments {
  source: 'worktree' | 'default_branch'
  version: string
  documents: {
    path: string
    size: number
    modified: number | null
    /** Lines against the default branch; absent when the document is unchanged there. */
    change?: { added: number; removed: number; new: boolean }
  }[]
}

export interface GrillCreateBody {
  intention: string
  preset: GrillPreset
  coverage_mode: GrillCoverageMode
  custom_document_paths?: string[] | null
}

export interface GrillSendBody {
  text: string
  key: string
  attachments: string[]
}
