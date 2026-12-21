import type { ReactNode } from 'react'
import type { Workflow, WorkflowStepDef } from '@/api/types'
import { Badge, Panel } from '@/ui'
import { isExpression, typeLabel } from './graph'

type AnyStep = WorkflowStepDef & {
  command?: string
  model?: string | null
  engine?: string | null
  reasoning_effort?: string | null
  engine_options?: Record<string, unknown>
  input?: { args: string | null }
  condition?: string
  options?: string[]
  on_reject?: string
  verdict_input?: string | null
  message?: string
  max_iterations?: number
  run?: string
  prompt?: string
  workflow?: string
  with?: Record<string, unknown>
  env?: Record<string, string>
  url?: string
  payload?: Record<string, unknown>
  token_env?: string | null
}

function Row({ label, children, mono = true }: { label: string; children: ReactNode; mono?: boolean }) {
  return (
    <div className="grid grid-cols-[120px_1fr] gap-3 border-b border-line py-2 last:border-b-0">
      <dt className="font-mono text-xs text-muted">{label}</dt>
      <dd className={mono ? 'min-w-0 font-mono text-xs break-words text-ink' : 'min-w-0 text-sm text-ink'}>{children}</dd>
    </div>
  )
}

const Expr = ({ value }: { value: string }) => (
  <span className={isExpression(value) ? 'text-info-ink' : undefined}>{value}</span>
)

/** What the selected step does; without a selection, the workflow's own settings. */
export function StepInspector({ step, workflow }: { step: WorkflowStepDef | null; workflow: Workflow }) {
  const wf = workflow.definition.workflow
  if (!step) {
    const itemScope =
      wf.work_item_types?.length === 2
        ? 'both'
        : wf.work_item_types?.join(', ') || (wf.scope === 'repo' ? 'both' : (wf.scope ?? 'both'))
    const executionScope = wf.execution_scope ?? (wf.scope === 'repo' ? 'repo' : 'feature')
    return (
      <Panel title="Step inspector">
        <p className="mb-3 text-sm text-muted">Select a step in the graph to see its settings.</p>
        <dl>
          <Row label="workflow">{wf.id}</Row>
          <Row label="version">{wf.version}</Row>
          {wf.author && <Row label="author">{wf.author}</Row>}
          <Row label="Work-item scope">{itemScope}</Row>
          <Row label="Execution scope">{executionScope}</Row>
          <Row label="engine">{wf.engine ?? 'the work item’s engine'}</Row>
          {wf.model && <Row label="model"><Expr value={wf.model} /></Row>}
          <Row label="schema">{workflow.definition.schema_version}</Row>
          {workflow.definition.requires?.engines?.length > 0 && (
            <Row label="engines">{workflow.definition.requires.engines.join(', ')}</Row>
          )}
          {wf.description && <Row label="description" mono={false}>{wf.description}</Row>}
        </dl>
      </Panel>
    )
  }
  const s = step as AnyStep
  const engine = s.engine ?? (['command', 'prompt'].includes(s.type) ? (wf.engine ?? 'work item’s engine') : null)
  const allowed = s.engine_options?.allowed_tools
  return (
    <Panel title="Step inspector" actions={<Badge variant="outline">{typeLabel(s.type)}</Badge>}>
      <dl aria-label={`Step ${s.id}`}>
        <Row label="id">{s.id}</Row>
        <Row label="type">{s.type}</Row>
        {s.name && <Row label="name" mono={false}>{s.name}</Row>}
        {s.description && <Row label="description" mono={false}>{s.description}</Row>}
        {s.command && <Row label="command">{s.command}</Row>}
        {s.url && <Row label="url">{s.url}</Row>}
        {s.payload !== undefined && <Row label="payload">{JSON.stringify(s.payload)}</Row>}
        {s.token_env && <Row label="token_env">{s.token_env}</Row>}
        {s.prompt && <Row label="prompt" mono={false}>{s.prompt}</Row>}
        {engine && <Row label="engine">{engine}</Row>}
        {s.model && <Row label="model"><Expr value={s.model} /></Row>}
        {s.reasoning_effort && <Row label="reasoning">{s.reasoning_effort}</Row>}
        {allowed !== undefined && <Row label="allowed_tools">{JSON.stringify(allowed)}</Row>}
        {s.type === 'command' && <Row label="input args">{s.input?.args ? <Expr value={s.input.args} /> : '—'}</Row>}
        {s.condition && <Row label="condition"><Expr value={s.condition.trim()} /></Row>}
        {s.message && <Row label="message" mono={false}>{s.message}</Row>}
        {s.options && <Row label="options">{s.options.join(' · ')}</Row>}
        {s.on_reject && <Row label="on_reject">{s.on_reject}</Row>}
        {s.verdict_input && <Row label="verdict_input">{s.verdict_input}</Row>}
        {s.max_iterations !== undefined && <Row label="max_iterations">{s.max_iterations}</Row>}
        {s.workflow && <Row label="calls">{s.workflow}</Row>}
        {s.with && Object.keys(s.with).length > 0 && <Row label="with">{JSON.stringify(s.with)}</Row>}
        {s.env && Object.keys(s.env).length > 0 && (
          <Row label="env">{Object.entries(s.env).map(([k, v]) => <span key={k} className="block">{k}={v}</span>)}</Row>
        )}
        {s.run && (
          <Row label="run">
            <span className="block max-h-24 overflow-auto whitespace-pre-wrap">{s.run.trim()}</span>
          </Row>
        )}
        <Row label="continue_on_error">{String(s.continue_on_error)}</Row>
        {s.timeout != null && <Row label="timeout">{s.timeout}s</Row>}
      </dl>
      <details className="mt-3">
        <summary className="cursor-pointer font-mono text-xs font-semibold text-muted hover:text-ink">Raw JSON</summary>
        <pre className="mt-2 max-h-56 overflow-auto rounded-sm bg-canvas p-3 font-mono text-xs text-term-text">
          {JSON.stringify(step, null, 2)}
        </pre>
      </details>
    </Panel>
  )
}
