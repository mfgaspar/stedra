import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { qk } from '@/api/queries'
import type { AuditEntry, RunDetail, RunEvent, TestReport } from '@/api/types'
import { formatUsd } from '@/shell/format'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { renderApp } from '@/test/render'
import { absoluteTime } from '@/features/audit/meta'
import ExecutionScreen from '../ExecutionScreen'

vi.mock('@monaco-editor/react', () => ({
  default: ({ value }: { value: string }) => <pre data-testid="monaco">{value}</pre>,
  loader: { config: () => {} },
}))
vi.mock('@/lib/monaco', () => ({ JSON_THEME: 'test', YAML_THEME: 'test', defineThemes: () => {} }))

const REPO = 'billing-engine-v2'
const gateItem = fixtures.items.needs_attention

function open(key: string) {
  return renderApp(<ExecutionScreen />, { route: `/p/${REPO}/items/${key}`, path: '/p/:repo/items/:key' })
}

function serveSkillsRun() {
  server.use(
    http.get(`${DEMO_URL}/repos/:repo/work-items/:key`, () => HttpResponse.json({
      ...gateItem,
      waiting_for: { kind: 'gate', step_id: 'skills-gate', role: 'tech_lead' },
    })),
    http.get(`${DEMO_URL}/runs/${gateItem.run_id}`, () => HttpResponse.json({
      ...fixtures.runGate,
      id: gateItem.run_id,
      waiting: {
        ...fixtures.runGate.waiting,
        step_id: 'skills-gate',
        message: 'Install all skills?',
        options: ['install', 'reject'],
        skills: [
          { package: 'agents-inc/skills@api-specs-openapi', description: 'OpenAPI contracts for payment endpoints' },
          { package: 'anthropics/skills@webapp-testing', description: 'Browser journeys' },
        ],
      },
    })),
  )
}

function mockViewport(mobile: boolean) {
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: mobile && query.includes('max-width: 767px'),
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  )
}

/** CB-6's run: the gate fixture, under CB-6's run id. */
function serveGateRun() {
  server.use(
    http.get(`${DEMO_URL}/runs/${gateItem.run_id}`, () => HttpResponse.json({ ...fixtures.runGate, id: gateItem.run_id })),
  )
}

function serveNamedWorkflow() {
  const workflow = fixtures.workflowAutomated
  server.use(http.get(`${DEMO_URL}/repos/:repo/workflows/:id`, () =>
    HttpResponse.json({
      ...workflow,
      definition: {
        ...workflow.definition,
        workflow: {
          ...workflow.definition.workflow,
          engine: 'configured-workflow-engine',
          model: 'configured-workflow-model',
        },
        steps: workflow.definition.steps.map((step) =>
          step.id === 'specify'
            ? {
                ...step,
                name: 'Write specification',
                description: 'Turn the request into a clear spec.',
                engine: 'configured-step-engine',
                model: 'configured-step-model',
              }
            : step,
        ),
      },
    }),
  ))
}

function serveMetricsRun(): RunDetail {
  const source = fixtures.runCompleted.steps.find((step) => step.step_id === 'specify')!
  const first = {
    ...source,
    exec_id: 'exec_specify_priced',
    attempt: 1,
    engine: 'claude',
    model: 'claude-sonnet-5-5',
    duration_ms: 1250,
    cost_usd: 0.01,
    tokens: { input: 100, output: 20, cache_read: 5, cache_write: 4 },
    pricing: {
      input_per_million_usd: 2,
      output_per_million_usd: 10,
      cache_read_per_million_usd: 0.1,
      cache_write_per_million_usd: 2.5,
    },
  }
  const second = {
    ...source,
    exec_id: 'exec_specify_unknown',
    attempt: 2,
    engine: 'copilot',
    model: 'unpriced-model',
    duration_ms: 2000,
    cost_usd: 0.02,
    tokens: { input: 50, output: 15, cache_read: 3, cache_write: 3 },
    pricing: null,
  }
  return {
    ...fixtures.runCompleted,
    steps: [first, second],
    totals: {
      ...fixtures.runCompleted.totals,
      cost_usd: 0.03,
      tokens: { input: 150, output: 35, cache_read: 8, cache_write: 7 },
    },
  }
}

function serveRun(run: RunDetail) {
  server.use(http.get(`${DEMO_URL}/runs/${run.id}`, () => HttpResponse.json(run)))
}

function serveTestOutput(overrideReports?: TestReport[]) {
  const runId = fixtures.runCompleted.id
  const reportStep = fixtures.runCompleted.steps.find((step) => step.type === 'command')!
  const reports: TestReport[] = overrideReports ?? [
    {
      id: 'unit-report',
      schema_version: 2,
      run_id: runId,
      step_id: reportStep.step_id,
      evidence_source: 'framework',
      report_state: 'generated',
      framework: 'pytest',
      reporter: 'JUnit XML',
      group: 'unit',
      suite: 'Unit test suite',
      status: 'passed',
      process_status: 'passed',
      inconsistent: false,
      total: 2,
      passed: 2,
      failed: 0,
      skipped: 0,
      summary: '2 passed in 0.01s',
      cases: [
        { name: 'tests/unit/test_invoice.py::test_charge', status: 'passed', detail: null },
        { name: 'tests/unit/test_invoice.py::test_refund', status: 'passed', detail: null },
      ],
    },
    {
      id: 'integration-report',
      schema_version: 2,
      run_id: runId,
      step_id: reportStep.step_id,
      evidence_source: 'framework',
      report_state: 'generated',
      framework: 'pytest',
      reporter: 'JUnit XML',
      group: 'integration',
      suite: 'Integration suite',
      status: 'passed',
      process_status: 'passed',
      inconsistent: false,
      total: 1,
      passed: 1,
      failed: 0,
      skipped: 0,
      summary: '1 passed in 0.01s',
      cases: [
        { name: 'tests/integration/test_invoice.py::test_refund', status: 'passed', detail: null },
      ],
    },
  ]
  server.use(
    http.get(`${DEMO_URL}/runs/${runId}/events`, ({ request }) => {
      const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
      return HttpResponse.json({ run_id: runId, events: [], next: after })
    }),
    http.get(`${DEMO_URL}/runs/:run/steps/:execId`, ({ params }) =>
      HttpResponse.json({
        id: String(params.execId),
        run_id: runId,
        step_id: reportStep.step_id,
        step_type: reportStep.type,
        status: 'completed',
        started_at: reportStep.started_at,
        output: String(params.execId) === reportStep.exec_id ? { test_reports: reports } : null,
        actions: [],
      }),
    ),
  )
}

function serveRunNotice() {
  const notice: RunEvent = {
    seq: Math.max(...fixtures.events.events.map((event) => event.seq)) + 1,
    ts: '2026-12-23T11:00:00Z',
    run_id: fixtures.runCompleted.id,
    type: 'notice',
    message: "Configured engine 'claude' is unavailable; using 'copilot'.",
  }
  const events = [...fixtures.events.events, notice]
  server.use(
    http.get(`${DEMO_URL}/runs/${fixtures.runCompleted.id}/events`, ({ request }) => {
      const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
      const page = events.filter((event) => event.seq > after)
      return HttpResponse.json({
        run_id: fixtures.runCompleted.id,
        events: page,
        next: page.at(-1)?.seq ?? after,
      })
    }),
  )
  return notice
}

function captureGate() {
  const bodies: unknown[] = []
  server.use(
    http.post(`${DEMO_URL}/repos/:repo/work-items/:key/gate`, async ({ request }) => {
      bodies.push(await request.json())
      return HttpResponse.json(gateItem)
    }),
  )
  return bodies
}

function serveAudit(entries: AuditEntry[]) {
  server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key`, () =>
    HttpResponse.json({ ...fixtures.items.completed, audit: entries }),
  ))
}

function asMember() {
  server.use(http.get(`${DEMO_URL}/me`, () => HttpResponse.json({ ...fixtures.me, admin: false, repos: { [REPO]: 'member' } })))
}

function serveRetryHistory() {
  const originalId = fixtures.runCompleted.id
  const retryId = 'run_retry'
  const originalStep = fixtures.runCompleted.steps.find((step) => step.step_id === 'specify')!
  const retryRun = {
    ...fixtures.runCompleted,
    id: retryId,
    workflow_id: 'automated-retry',
    steps: [{ ...originalStep, exec_id: 'exec_retry', run_id: retryId, step_id: 'verify-only' }],
  }
  const workflow = fixtures.workflowAutomated
  const retryWorkflow = {
    ...workflow,
    id: 'automated-retry',
    definition: {
      ...workflow.definition,
      workflow: { ...workflow.definition.workflow, id: 'automated-retry' },
      steps: [{ ...workflow.definition.steps.find((step) => step.id === 'specify')!, id: 'verify-only' }],
      stages: [{ name: 'verification', steps: ['verify-only'] }],
    },
  }
  server.use(
    http.get(`${DEMO_URL}/repos/:repo/work-items/:key`, () => HttpResponse.json({
      ...fixtures.items.completed,
      run_ids: [originalId, retryId],
      run_id: retryId,
    })),
    http.get(`${DEMO_URL}/runs/:run`, ({ params }) =>
      HttpResponse.json(String(params.run) === retryId ? retryRun : fixtures.runCompleted),
    ),
    http.get(`${DEMO_URL}/repos/:repo/workflows/:id`, ({ params }) =>
      HttpResponse.json(params.id === 'automated-retry' ? retryWorkflow : workflow),
    ),
    http.get(`${DEMO_URL}/runs/${retryId}/events`, ({ request }) => HttpResponse.json({
      run_id: retryId,
      events: [],
      next: Number(new URL(request.url).searchParams.get('after') ?? 0),
    })),
    http.get(`${DEMO_URL}/runs/${retryId}/changes`, () => HttpResponse.json({
      ...fixtures.changes,
      run_id: retryId,
      steps: [],
    })),
  )
  return { originalId, retryId, retryRun }
}

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.removeItem(`stedra.execution.context-width.${REPO}`)
})

describe('ExecutionScreen: completed', () => {
  it.each([false, true])('shows run-level notices outside step logs (mobile: %s)', async (mobile) => {
    mockViewport(mobile)
    const notice = serveRunNotice()
    open('CB-1')

    const runNotices = await screen.findByRole('log', { name: 'Run notices' })
    expect(within(runNotices).getByText(`Run notice: ${notice.message}`)).toBeVisible()

    if (!mobile) {
      const user = userEvent.setup()
      await user.click(await screen.findByRole('button', { name: /1\. specify & clarify/ }))
      await user.click(await screen.findByRole('button', { name: 'specify, completed' }))
      const stepLog = await screen.findByRole('log', { name: 'Log of specify' })
      expect(within(stepLog).queryByText(`Run notice: ${notice.message}`)).not.toBeInTheDocument()
      expect(runNotices).not.toContainElement(stepLog)
    }
  })

  it('hides and restores the context rail without losing its width', async () => {
    const user = userEvent.setup()
    open('CB-1')

    const rail = await screen.findByRole('complementary', { name: 'Work item context' })
    const toggle = screen.getByRole('button', { name: 'Hide work item context' })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(toggle).toHaveAttribute('aria-controls', rail.id)
    expect(toggle).toHaveClass('before:bg-paper')
    const divider = toggle.parentElement!
    expect(divider.nextElementSibling).toBe(rail)
    expect(divider).toHaveClass('2xl:justify-start')
    expect(toggle).toHaveClass('h-20', 'w-6', 'pointer-coarse:w-11')

    const separator = screen.getByRole('separator', { name: 'Resize Work item context panel' })
    separator.focus()
    await user.keyboard('{ArrowLeft}')
    expect(separator).toHaveAttribute('aria-valuenow', '376')

    await user.click(toggle)
    expect(toggle).toHaveFocus()
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(toggle).toHaveClass('text-inverse', 'before:bg-ink')
    expect(screen.queryByRole('complementary', { name: 'Work item context' })).not.toBeInTheDocument()
    expect(screen.queryByRole('separator', { name: 'Resize Work item context panel' })).not.toBeInTheDocument()
    expect(screen.getByRole('separator', { name: 'Resize Pipeline panel' })).toBeInTheDocument()
    expect(rail.parentElement).toHaveClass('2xl:grid-cols-[var(--execution-pipeline-width)_12px_minmax(0,1fr)_var(--execution-divider-width)]')

    await user.keyboard('{Enter}')
    expect(screen.getByRole('complementary', { name: 'Work item context' })).toBeVisible()
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(toggle).toHaveClass('before:bg-paper')
    expect(screen.getByRole('separator', { name: 'Resize Work item context panel' })).toHaveAttribute('aria-valuenow', '376')
  })

  it('places item-wide Changed files last in the context rail', async () => {
    open('CB-1')

    const rail = await screen.findByRole('complementary', { name: 'Work item context' })
    const assessment = await within(rail).findByRole('region', { name: 'Current branch assessment' })
    const files = await within(rail).findByRole('region', { name: 'Changed files' })
    expect(files).toHaveTextContent(/3 files · \+42 −3/)
    for (const path of ['assets/logo.png', 'src/export.py', 'tests/test_export.py']) {
      expect(within(files).getByRole('button', { name: new RegExp(path.replaceAll('.', '\\.')) })).toBeInTheDocument()
    }
    const evidence = within(rail).getByRole('complementary', { name: 'Verification evidence' })
    const activity = within(rail).getByRole('region', { name: 'Activity' })
    expect(assessment.compareDocumentPosition(evidence) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(evidence.compareDocumentPosition(activity) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(activity.compareDocumentPosition(files) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getAllByRole('region', { name: 'Changed files' })).toHaveLength(1)
    expect(screen.getByRole('separator', { name: 'Resize Pipeline panel' })).toHaveAttribute('aria-valuenow', '420')
    expect(screen.getByRole('separator', { name: 'Resize Work item context panel' })).toHaveAttribute('aria-valuenow', '360')
    expect(rail.className).toContain('overflow-y-auto')
  })

  it('keeps item-wide file errors visible in the rail', async () => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files`, () =>
      HttpResponse.json({ detail: 'Item file listing unavailable' }, { status: 503 }),
    ))
    open('CB-1')
    const rail = await screen.findByRole('complementary', { name: 'Work item context' })
    expect(await within(rail).findByRole('alert')).toHaveTextContent('Item file listing unavailable')
  })

  it('keeps the item-wide file empty state visible in the rail', async () => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files`, () =>
      HttpResponse.json({
        ...fixtures.itemFiles,
        source: null,
        files: [],
        totals: { files: 0, added: 0, removed: 0 },
      }),
    ))
    open('CB-1')
    const nextRail = await screen.findByRole('complementary', { name: 'Work item context' })
    expect(await within(nextRail).findByText('No changes yet: files appear once the item runs.')).toBeInTheDocument()
  })

  it('lets the below-wide context rail grow and scroll with page content', async () => {
    open('CB-1')

    const rail = await screen.findByRole('complementary', { name: 'Work item context' })
    const layout = rail.parentElement!
    const page = layout.parentElement!

    expect(page).toHaveClass('desk:overflow-y-auto')
    expect(page).toHaveClass('2xl:desk:overflow-hidden')
    expect(layout).not.toHaveClass('desk:flex-1')
    expect(layout).not.toHaveClass('lg:desk:grid-rows-[minmax(0,1fr)]')
    expect(layout).toHaveClass('2xl:desk:flex-1')
    expect(layout).toHaveClass('2xl:desk:grid-rows-[minmax(0,1fr)]')
    expect(rail).toHaveClass('lg:col-span-2')
  })

  it('expands a gate audit entry into labeled recorded details and exact context', async () => {
    const ts = '2026-12-10T12:34:56.000Z'
    const runId = fixtures.runCompleted.id
    serveAudit([{
      id: 'audit-gate',
      ts,
      actor_id: 'user_123',
      actor_name: 'Ada Lovelace',
      action: 'decide_gate',
      repo_id: 'repo_123',
      work_item_id: 'CB-1',
      run_id: runId,
      detail: { choice: 'approve', step_id: 'clarify-gate', note: 'Clarifications are complete.' },
      result: 'ok',
    }])
    const user = userEvent.setup()
    open('CB-1')

    const rail = await screen.findByRole('complementary', { name: 'Work item context' })
    const activity = within(rail).getByRole('region', { name: 'Activity' })
    expect(within(activity).getByText('Ada Lovelace')).toBeInTheDocument()
    expect(within(activity).getByText('Decided a gate')).toBeInTheDocument()
    expect(within(activity).getByText('ok')).toBeInTheDocument()
    expect(within(activity).getByText('Work item').parentElement).toHaveTextContent('CB-1')
    expect(within(activity).getByText(/run_…/)).toBeInTheDocument()
    await user.click(within(activity).getByRole('button', { name: /Details of Decided a gate/ }))

    expect(within(activity).getByText('Choice')).toBeInTheDocument()
    expect(within(activity).getByText('Approve')).toBeInTheDocument()
    expect(within(activity).getByText('Step')).toBeInTheDocument()
    expect(within(activity).getByText('clarify-gate')).toBeInTheDocument()
    expect(within(activity).getByText('Note')).toBeInTheDocument()
    expect(within(activity).getByText('Clarifications are complete.')).toBeInTheDocument()
    expect(within(activity).getByText('Who')).toBeInTheDocument()
    expect(within(activity).getAllByText('Ada Lovelace')).toHaveLength(2)
    expect(within(activity).getByText('Result').parentElement).toHaveTextContent('ok')
    expect(within(activity).getByText('When')).toBeInTheDocument()
    expect(within(activity).getByText(absoluteTime(ts))).toBeInTheDocument()
    expect(within(activity).getAllByText('Run').length).toBeGreaterThan(0)
    expect(within(activity).getByText(runId)).toBeInTheDocument()
  })

  it('keeps sparse, unknown, denied, and long audit values readable without inventing fields', async () => {
    serveAudit([
      {
        id: 'sparse',
        ts: '2026-12-10T12:34:56.000Z',
        actor_id: 'user_1',
        actor_name: 'Morgan',
        action: 'sign_in',
        repo_id: null,
        work_item_id: null,
        run_id: null,
        detail: {},
        result: 'ok',
      },
      {
        id: 'unknown',
        ts: '2026-12-10T12:34:56.000Z',
        actor_id: 'user_2',
        actor_name: 'Riley',
        action: 'future_action',
        repo_id: null,
        work_item_id: null,
        run_id: null,
        detail: { unfamiliar_field: 'still readable' },
        result: 'denied',
      },
      {
        id: 'long',
        ts: '2026-12-10T12:34:56.000Z',
        actor_id: 'user_3',
        actor_name: 'Casey',
        action: 'work_item_abort',
        repo_id: null,
        work_item_id: null,
        run_id: null,
        detail: { reason: 'A very long recorded reason '.repeat(15) },
        result: 'ok',
      },
    ])
    const user = userEvent.setup()
    open('CB-1')

    const activity = await screen.findByRole('region', { name: 'Activity' })
    const sparse = within(activity).getByText('Morgan').closest('li')!
    await user.click(within(sparse).getByRole('button', { name: /Details of Signed in/ }))
    expect(within(sparse).queryByRole('region', { name: 'What was recorded' })).not.toBeInTheDocument()
    expect(within(sparse).queryByText('Choice')).not.toBeInTheDocument()
    expect(within(sparse).queryByText('Note')).not.toBeInTheDocument()

    const unknown = within(activity).getByText('Riley').closest('li')!
    expect(within(unknown).getByText('Denied')).toBeInTheDocument()
    await user.click(within(unknown).getByRole('button', { name: /Details of Future action/ }))
    expect(within(unknown).getByText('Unfamiliar field')).toBeInTheDocument()
    expect(within(unknown).getByText('still readable')).toBeInTheDocument()

    const long = within(activity).getByText('Casey').closest('li')!
    await user.click(within(long).getByRole('button', { name: /Details of Aborted a work item/ }))
    const values = within(long).getAllByText(/A very long recorded reason/)
    expect(values.some((value) => value.classList.contains('break-words'))).toBe(true)
  })

  it('keeps assessment errors announced and the long Activity list in the scrollable rail', async () => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key/change-assessment`, () =>
      HttpResponse.json({ detail: 'Git assessment unavailable' }, { status: 503 }),
    ))
    serveAudit(Array.from({ length: 60 }, (_, i) => ({
      id: `audit-${i}`,
      ts: '2026-12-10T12:34:56.000Z',
      actor_id: 'user_1',
      actor_name: `Actor ${i}`,
      action: 'sign_in',
      repo_id: null,
      work_item_id: null,
      run_id: null,
      detail: {},
      result: 'ok',
    })))
    open('CB-1')

    const rail = await screen.findByRole('complementary', { name: 'Work item context' })
    expect(await within(rail).findByRole('alert')).toHaveTextContent('Git assessment unavailable')
    expect(within(rail).getByText('Actor 0')).toBeInTheDocument()
    expect(within(rail).getByText('Actor 59')).toBeInTheDocument()
  })

  it.each([
    ['buggy', false, 'Buggy'],
    ['blocked', true, 'Blocked'],
  ])('shows the selected run’s %s verification rather than its completed execution', async (_, blocked, label) => {
    const { originalId, retryId } = serveRetryHistory()
    server.use(
      http.get(`${DEMO_URL}/runs/${originalId}`, () => HttpResponse.json({
        ...fixtures.runCompleted,
        verification: { outcome: 'buggy', blocked },
      })),
      http.get(`${DEMO_URL}/runs/${retryId}`, () => HttpResponse.json({
        ...fixtures.runCompleted,
        id: retryId,
        workflow_id: 'automated-retry',
        verification: { outcome: 'verified', blocked: false },
      })),
    )
    const user = userEvent.setup()
    open('CB-1')

    const history = await screen.findByRole('navigation', { name: 'Run history' })
    expect(await within(history).findByText('Verified')).toBeInTheDocument()
    await user.click(within(history).getByRole('button', { name: 'Run 1' }))
    const selected = await screen.findByRole('navigation', { name: 'Run history' })
    expect(await within(selected).findByText(label)).toBeInTheDocument()
    expect(within(selected).queryByText('Verified')).not.toBeInTheDocument()
    await user.click(within(selected).getByRole('button', { name: /Run 2.*latest/ }))
    expect(await within(await screen.findByRole('navigation', { name: 'Run history' })).findByText('Verified')).toBeInTheDocument()
  })

  it('lets a retried feature inspect every run with its own pipeline and trace', async () => {
    const { originalId } = serveRetryHistory()
    const user = userEvent.setup()
    open('CB-1')

    const history = await screen.findByRole('navigation', { name: 'Run history' })
    expect(within(history).getAllByRole('button')).toHaveLength(2)
    expect(within(history).getByRole('button', { name: /Run 2.*latest/ })).toHaveAttribute('aria-pressed', 'true')
    const pipeline = await screen.findByRole('navigation', { name: 'Pipeline' })
    await user.click(await within(pipeline).findByRole('button', { name: /1\. verification/ }))
    expect(await within(pipeline).findByRole('button', { name: 'verify-only, completed' })).toBeInTheDocument()

    await user.click(within(history).getByRole('button', { name: /Run 1/ }))
    const originalPipeline = await screen.findByRole('navigation', { name: 'Pipeline' })
    await user.click(await within(originalPipeline).findByRole('button', { name: /1\. specify & clarify/ }))
    expect(await within(originalPipeline).findByRole('button', { name: 'specify, completed' })).toBeInTheDocument()
    expect(within(originalPipeline).queryByRole('button', { name: 'verify-only, completed' })).not.toBeInTheDocument()
    await user.click(within(originalPipeline).getByRole('button', { name: 'specify, completed' }))
    const log = await screen.findByRole('region', { name: 'Step log: specify' })
    expect(await within(log).findByText('Reading the request and the codebase to scope the feature.')).toBeInTheDocument()
    expect(await screen.findByText(
      'specs/001-when-customer-upgrades-plan/spec.md',
      { selector: 'span[title="specs/001-when-customer-upgrades-plan/spec.md"]' },
    )).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'View Traceability JSON' }))
    expect(await screen.findByRole('dialog', { name: 'Traceability JSON' })).toHaveTextContent(originalId)
  })

  it('keeps current-run actions while inspecting an older run', async () => {
    const { originalId, retryId, retryRun } = serveRetryHistory()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items/:key`, () => HttpResponse.json({
        ...fixtures.items.completed,
        status: 'started',
        run_status: 'running',
        run_ids: [originalId, retryId],
        run_id: retryId,
      })),
      http.get(`${DEMO_URL}/runs/${retryId}`, () => HttpResponse.json({ ...retryRun, status: 'running', ended_at: null })),
    )
    const user = userEvent.setup()
    open('CB-1')
    await screen.findByText('automated-retry')
    const currentHistory = screen.getByRole('navigation', { name: 'Run history' })
    expect(within(currentHistory).getByText('Execution')).toBeInTheDocument()
    expect(within(currentHistory).getByText('Running')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument()
    await user.click(within(screen.getByRole('navigation', { name: 'Run history' })).getByRole('button', { name: /Run 1/ }))
    expect(await within(screen.getByRole('navigation', { name: 'Run history' })).findByText('automated')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument()
  })

  it.each(['open-tasks', 'remaining-tasks'])('explains a verified legacy run whose %s scan was recorded failed', async (stepId) => {
    const { retryId, retryRun } = serveRetryHistory()
    const originalStep = fixtures.runCompleted.steps.find((step) => step.step_id === 'specify')!
    server.use(http.get(`${DEMO_URL}/runs/${retryId}`, () => HttpResponse.json({
      ...retryRun,
      steps: [
        { ...originalStep, exec_id: 'exec_scan', run_id: retryId, step_id: stepId, status: 'failed', error: 'exit code 1' },
        { ...originalStep, exec_id: 'exec_verified', run_id: retryId, step_id: 'converged-check' },
      ],
      outputs: { ...retryRun.outputs, verification: { outcome: 'verified' } },
    })))
    open('CB-1')

    const history = await screen.findByRole('navigation', { name: 'Run history' })
    const note = await within(history).findByRole('note')
    expect(note).toHaveTextContent('no unchecked tasks')
    expect(note).toHaveTextContent('final verification is verified')
  })

  it('uses cumulative item activity in the header and shows files from the selected step', async () => {
    const user = userEvent.setup()
    open('CB-1')

    const total = (await screen.findByText('Total diff')).parentElement!
    await waitFor(() => expect(total).toHaveTextContent(/\+114\s+−6\s+9 files/))

    const rail = await screen.findByRole('complementary', { name: 'Work item context' })
    const itemFiles = await within(rail).findByRole('region', { name: 'Changed files' })
    expect(itemFiles).toHaveTextContent(/3 files · \+42 −3/)
    expect(screen.getAllByRole('region', { name: 'Changed files' })).toHaveLength(1)
    await user.click(within(itemFiles).getByRole('button', { name: 'src/export.py, modified' }))
    const preview = await screen.findByRole('dialog', { name: 'src/export.py' })
    expect(await within(preview).findByLabelText('File content')).toHaveTextContent('return "csv"')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'src/export.py' })).not.toBeInTheDocument())

    await user.click(await screen.findByRole('button', { name: /1\. specify & clarify/ }))
    await user.click(await screen.findByRole('button', { name: 'specify, completed' }))
    const files = await screen.findAllByRole('region', { name: 'Changed files' }).then((regions) =>
      regions.find((region) => !rail.contains(region))!,
    )
    expect(
      await within(files).findByRole('button', {
        name: 'specs/001-when-customer-upgrades-plan/spec.md, added',
      }),
    ).toBeInTheDocument()
    expect(within(files).queryByRole('button', { name: 'src/export.py, modified' })).not.toBeInTheDocument()
    expect(within(itemFiles).getByRole('button', { name: 'src/export.py, modified' })).toBeInTheDocument()
    expect(screen.getAllByRole('region', { name: 'Changed files' })).toHaveLength(2)

    await user.click(await screen.findByRole('button', { name: /4\. implement/ }))
    await user.click(await screen.findByRole('button', { name: 'implement, completed' }))
    expect(
      await within(files).findByRole('button', { name: 'billing/invoice.py, modified' }),
    ).toBeInTheDocument()
    expect(within(files).queryByRole('button', { name: 'specs/001-when-customer-upgrades-plan/spec.md, added' })).not.toBeInTheDocument()
  })

  it('shows concise workflow-aware cards and keeps run and selected-step metrics below the log', async () => {
    const user = userEvent.setup()
    serveNamedWorkflow()
    const run = serveMetricsRun()
    serveRun(run)
    open('CB-1')

    const details = await screen.findByRole('region', { name: 'Execution details' })
    await within(details).findByText('Selected run')
    expect(details).toHaveTextContent('Selected run')
    expect(details).toHaveTextContent('Reported cost')
    expect(details).toHaveTextContent('$0.03')
    expect(details).toHaveTextContent('Total step time')
    expect(details).toHaveTextContent('3.3s')
    expect(details).toHaveTextContent('Input tokens')
    expect(details).toHaveTextContent('150')
    expect(details).toHaveTextContent('Output tokens')
    expect(details).toHaveTextContent('35')
    expect(details).toHaveTextContent('Cache read tokens')
    expect(details).toHaveTextContent('8')
    expect(details).toHaveTextContent('Cache write tokens')
    expect(details).toHaveTextContent('7')
    expect(within(details).queryByRole('group', { name: /^Execution / })).not.toBeInTheDocument()
    expect(within(details).queryByRole('heading', { name: 'Run executions' })).not.toBeInTheDocument()
    expect(details).not.toHaveTextContent('USD / million tokens')

    const pipeline = await screen.findByRole('navigation', { name: 'Pipeline' })
    const firstStage = within(pipeline).getByRole('button', { name: /1\. specify & clarify/ })
    await user.click(firstStage)
    const specify = await screen.findByRole('button', { name: 'Write specification (specify), completed' })
    expect(specify).toHaveTextContent('Write specification')
    expect(specify).toHaveTextContent('Turn the request into a clear spec.')
    expect(specify).not.toHaveTextContent(/model|agent|time|cost/i)
    expect(firstStage).toHaveTextContent('$')

    await user.click(specify)
    expect(details).toHaveTextContent('Selected step: Write specification')
    expect(within(details).getByRole('group', { name: 'Execution specify, attempt 1' })).toBeInTheDocument()
    expect(within(details).getByRole('group', { name: 'Execution specify, attempt 2' })).toBeInTheDocument()
    expect(within(details).getAllByRole('group', { name: /^Execution / })).toHaveLength(2)
    expect(details).toHaveTextContent('claude-sonnet-5-5')
    expect(details).toHaveTextContent('unpriced-model')
    expect(details).toHaveTextContent('claude')
    expect(details).toHaveTextContent('copilot')
    expect(details).toHaveTextContent('$2.00 / 1M tokens')
    expect(details).toHaveTextContent('$10.00 / 1M tokens')
    expect(details).toHaveTextContent('$0.10 / 1M tokens')
    expect(details).toHaveTextContent('$2.50 / 1M tokens')
    expect(details).toHaveTextContent('Input tokens')
    expect(details).toHaveTextContent('100')
    expect(details).toHaveTextContent('50')
    expect(details).toHaveTextContent('Unavailable')
    const stepLog = screen.getByRole('region', { name: 'Step log: specify' })
    expect(stepLog.compareDocumentPosition(details) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('execution details use stored execution values', async () => {
    const user = userEvent.setup()
    serveNamedWorkflow()
    const run = serveMetricsRun()
    run.steps = [
      { ...run.steps[0]!, engine: 'claude', model: 'recorded-model' },
      { ...run.steps[1]!, engine: 'copilot', model: null },
    ]
    serveRun(run)
    server.use(http.get(`${DEMO_URL}/runs/${run.id}/events`, ({ request }) => {
      const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
      const event: RunEvent = {
        seq: 100,
        ts: '2026-12-23T11:00:00Z',
        run_id: run.id,
        type: 'engine_started',
        exec_id: run.steps[1]!.exec_id,
        hook_exec_id: null,
        task: 'run step',
        engine: 'copilot',
        model: 'configured-step-model',
      }
      const events = after < event.seq ? [event] : []
      return HttpResponse.json({ run_id: run.id, events, next: events.at(-1)?.seq ?? after })
    }))
    open('CB-1')

    const details = await screen.findByRole('region', { name: 'Execution details' })
    await user.click(await screen.findByRole('button', { name: /1\. specify & clarify/ }))
    await user.click(await screen.findByRole('button', { name: 'Write specification (specify), completed' }))

    const first = within(details).getByRole('group', { name: 'Execution specify, attempt 1' })
    expect(first).toHaveTextContent('claude')
    expect(first).toHaveTextContent('recorded-model')
    expect(first).toHaveTextContent('$0.01')
    expect(first).toHaveTextContent('100')
    expect(first).not.toHaveTextContent('configured-')

    const second = within(details).getByRole('group', { name: 'Execution specify, attempt 2' })
    expect(second).toHaveTextContent('copilot')
    expect(second).toHaveTextContent('Unavailable')
    expect(second).toHaveTextContent('$0.02')
    expect(second).toHaveTextContent('50')
    expect(second).not.toHaveTextContent('configured-workflow-model')
    expect(second).not.toHaveTextContent('configured-step-model')

    const stepLog = await screen.findByRole('region', { name: 'Step log: specify' })
    expect(stepLog).toHaveTextContent('Agent: copilot')
    expect(stepLog).toHaveTextContent('Model: Unavailable')
    expect(within(stepLog).getByText('Model: Unavailable').parentElement).not.toHaveTextContent(
      'configured-step-model',
    )
  })

  it('shows a loading state while the selected run is pending', async () => {
    let release!: () => void
    const pending = new Promise<void>((resolve) => { release = resolve })
    server.use(http.get(`${DEMO_URL}/runs/${fixtures.runCompleted.id}`, async () => {
      await pending
      return HttpResponse.json(fixtures.runCompleted)
    }))
    open('CB-1')
    const details = await screen.findByRole('region', { name: 'Execution details' })
    try {
      expect(await within(details).findByText('Loading execution details')).toBeInTheDocument()
    } finally {
      release()
    }
    expect(await within(details).findByText('Selected run')).toBeInTheDocument()
  })

  it('shows run-query errors inside execution details', async () => {
    server.use(http.get(`${DEMO_URL}/runs/${fixtures.runCompleted.id}`, () =>
      HttpResponse.json({ detail: 'Run details unavailable' }, { status: 503 }),
    ))
    open('CB-1')
    const erroredDetails = await screen.findByRole('region', { name: 'Execution details' })
    expect(await within(erroredDetails).findByRole('alert')).toHaveTextContent('Run details unavailable')
  })

  it('shows an explicit state when a work item has no run', async () => {
    open(fixtures.items.pending.key)
    const noRunDetails = await screen.findByRole('region', { name: 'Execution details' })
    expect(within(noRunDetails).getByText('No run is available for this work item yet.')).toBeInTheDocument()
  })

  it('shows run duration when cost and token counts are zero', async () => {
    const source = fixtures.runCompleted.steps.find((step) => step.step_id === 'specify')!
    serveRun({
      ...fixtures.runCompleted,
      steps: [{ ...source, duration_ms: 1250, cost_usd: 0, tokens: { input: 0, output: 0, cache_read: 0, cache_write: 0 } }],
      totals: {
        ...fixtures.runCompleted.totals,
        cost_usd: 0,
        tokens: { input: 0, output: 0, cache_read: 0, cache_write: 0 },
      },
    })
    open('CB-1')
    const details = await screen.findByRole('region', { name: 'Execution details' })
    expect(await within(details).findByText('Selected run')).toBeInTheDocument()
    expect(details).toHaveTextContent('Total step time')
    expect(details).toHaveTextContent('1.3s')
    expect(within(details).queryByText('No usage metrics recorded for this run.')).not.toBeInTheDocument()
  })

  it.each([null, 0])('shows an explicit empty state with duration %s and no other metrics', async (duration) => {
    const source = fixtures.runCompleted.steps.find((step) => step.step_id === 'specify')!
    serveRun({
      ...fixtures.runCompleted,
      steps: duration === null ? [] : [{ ...source, duration_ms: duration, cost_usd: 0, tokens: { input: 0, output: 0, cache_read: 0, cache_write: 0 } }],
      totals: {
        ...fixtures.runCompleted.totals,
        cost_usd: 0,
        tokens: { input: 0, output: 0, cache_read: 0, cache_write: 0 },
      },
    })
    open('CB-1')
    const emptyDetails = await screen.findByRole('region', { name: 'Execution details' })
    expect(await within(emptyDetails).findByText('No usage metrics recorded for this run.')).toBeInTheDocument()
  })

  it('starts with the step log collapsed when navigating to another item', async () => {
    const started = fixtures.items.started
    const { router, queryClient } = renderApp(<ExecutionScreen />, {
      route: `/p/${REPO}/items/CB-1`,
      path: '/p/:repo/items/:key',
    })
    queryClient.setQueryData(qk.item('srv_demo', REPO, started.key), started)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: /1\. specify & clarify/ }))
    await user.click(await screen.findByRole('button', { name: 'specify, completed' }))
    expect(await screen.findByRole('region', { name: 'Step log: specify' })).toBeInTheDocument()

    await act(async () => router.navigate(`/p/${REPO}/items/${started.key}`))
    expect(await screen.findByRole('heading', { level: 1, name: started.title })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Step log: specify' })).not.toBeInTheDocument()
  })

  it('shows current Git evidence and unknown production impact, but only sample test counts', async () => {
    open('CB-1')
    expect(await screen.findByRole('heading', { level: 1, name: 'Prorate plan upgrades mid-cycle' })).toBeInTheDocument()
    expect(screen.getByText('HITL Gate Passed')).toBeInTheDocument()
    expect(screen.getByText(formatUsd(fixtures.items.completed.cost_usd))).toBeInTheDocument()
    const rail = screen.getByRole('complementary', { name: 'Work item context' })
    const evidence = within(rail).getByRole('complementary', { name: 'Verification evidence' })
    expect(within(evidence).getByText('Test execution matrix')).toBeInTheDocument()
    expect(screen.getAllByText('Test execution matrix')).toHaveLength(1)
    expect(within(evidence).getByText('Sample counts, not actual run results.')).toBeInTheDocument()
    const unitResults = within(evidence).getByRole('button', { name: 'View Unit tests results' })
    expect(unitResults.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
    expect(within(evidence).getByRole('button', { name: 'View Integration results' })).toBeInTheDocument()
    expect(within(evidence).getByRole('button', { name: 'View E2E tests results' })).toBeInTheDocument()
    expect(within(evidence).getByRole('button', { name: 'View Security / Lint results' })).toBeInTheDocument()
    expect(within(evidence).queryByText('Merge danger score')).not.toBeInTheDocument()
    expect(within(evidence).queryByText('Blast radius')).not.toBeInTheDocument()
    const assessment = await screen.findByRole('region', { name: 'Current branch assessment' })
    expect(within(assessment).getByText('Fast-forward eligible (committed snapshot)')).toBeInTheDocument()
    // security_lint is a pass count like the other rows
    const lint = fixtures.items.completed.scores!.tests.security_lint
    const row = within(evidence).getByRole('rowheader', { name: 'Security / Lint' }).closest('tr')!
    expect(row).toHaveTextContent(`${lint.passed} / ${lint.total}`)
  })

  it('shows test evidence without execution commands or raw output', async () => {
    serveTestOutput()
    const user = userEvent.setup()
    open('CB-1')
    const evidence = await screen.findByRole('complementary', { name: 'Verification evidence' })
    await user.click(within(evidence).getByRole('button', { name: 'View Unit tests results' }))

    const sheet = await screen.findByRole('dialog', { name: 'Unit tests results' })
    expect(within(sheet).getByText(/sample counts in the test matrix are separate/)).toBeInTheDocument()
    expect(within(sheet).getByRole('heading', { name: 'Unit test suite' })).toBeInTheDocument()
    expect(within(sheet).getByText('Framework-generated · pytest · JUnit XML')).toBeInTheDocument()
    expect(within(sheet).getByText(`Step: ${fixtures.runCompleted.steps.find((step) => step.type === 'command')!.step_id}`))
      .toBeInTheDocument()
    expect(within(sheet).getByText('tests/unit/test_invoice.py::test_charge')).toBeInTheDocument()
    expect(within(sheet).getByText('tests/unit/test_invoice.py::test_refund')).toBeInTheDocument()
    expect(within(sheet).getByText('2 tests · 2 passed')).toBeInTheDocument()
    expect(within(sheet).queryByText('pytest tests/unit -v')).not.toBeInTheDocument()
    expect(within(sheet).queryByText('Show recorded output')).not.toBeInTheDocument()
    expect(within(sheet).queryByText('tests/integration/test_invoice.py::test_refund')).not.toBeInTheDocument()

    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Unit tests results' })).not.toBeInTheDocument())
    await user.click(within(evidence).getByRole('button', { name: 'View Integration results' }))
    const integrationSheet = await screen.findByRole('dialog', { name: 'Integration results' })
    expect(within(integrationSheet).getByRole('heading', { name: 'Integration suite' })).toBeInTheDocument()
    expect(within(integrationSheet).getByText('tests/integration/test_invoice.py::test_refund')).toBeInTheDocument()
    expect(within(integrationSheet).queryByText('tests/unit/test_invoice.py::test_charge')).not.toBeInTheDocument()
  })

  it('shows summary-only evidence without inventing test cases', async () => {
    serveTestOutput([{
      id: 'summary-report',
      schema_version: 1,
      step_id: 'verify',
      group: 'unit',
      suite: 'Unit test suite',
      status: 'passed',
      process_status: 'passed',
      inconsistent: false,
      total: 9,
      passed: null,
      failed: null,
      skipped: null,
      summary: 'Ran 9 tests in 0.004s',
      cases: [],
    }])
    const user = userEvent.setup()
    open('CB-1')
    const evidence = await screen.findByRole('complementary', { name: 'Verification evidence' })
    await user.click(within(evidence).getByRole('button', { name: 'View Unit tests results' }))
    const sheet = await screen.findByRole('dialog', { name: 'Unit tests results' })

    expect(within(sheet).getByText('9 tests')).toBeInTheDocument()
    expect(within(sheet).getByText('Individual test names and outcomes were not captured for 9 tests.')).toBeInTheDocument()
    expect(within(sheet).getByText('Historical output-derived evidence')).toBeInTheDocument()
    expect(within(sheet).queryByText(/test_invoice.py::/)).not.toBeInTheDocument()
  })

  it('labels partial case-level evidence', async () => {
    serveTestOutput([{
      id: 'partial-report',
      schema_version: 1,
      step_id: 'verify',
      group: 'unit',
      suite: 'Unit test suite',
      status: 'passed',
      process_status: 'passed',
      inconsistent: false,
      total: 9,
      passed: null,
      failed: null,
      skipped: null,
      summary: 'Ran 9 tests in 0.004s',
      cases: [{ name: 'tests/unit/test_invoice.py::test_charge', status: 'passed', detail: null }],
    }])
    const user = userEvent.setup()
    open('CB-1')
    const evidence = await screen.findByRole('complementary', { name: 'Verification evidence' })
    await user.click(within(evidence).getByRole('button', { name: 'View Unit tests results' }))
    const sheet = await screen.findByRole('dialog', { name: 'Unit tests results' })

    expect(within(sheet).getByText('Case-level details were captured for 1 of 9 tests.')).toBeInTheDocument()
    expect(within(sheet).getByText('tests/unit/test_invoice.py::test_charge')).toBeInTheDocument()
  })

  it('flags a conflict between test cases and the process result', async () => {
    serveTestOutput([{
      id: 'conflict-report',
      schema_version: 1,
      step_id: 'verify',
      group: 'unit',
      suite: 'Unit test suite',
      status: 'failed',
      process_status: 'passed',
      inconsistent: true,
      total: 1,
      passed: 0,
      failed: 1,
      skipped: 0,
      summary: null,
      cases: [{ name: 'tests/unit/test_invoice.py::test_charge', status: 'failed', detail: 'assertion failed' }],
    }])
    const user = userEvent.setup()
    open('CB-1')
    const evidence = await screen.findByRole('complementary', { name: 'Verification evidence' })
    await user.click(within(evidence).getByRole('button', { name: 'View Unit tests results' }))
    const sheet = await screen.findByRole('dialog', { name: 'Unit tests results' })

    expect(within(sheet).getByRole('alert')).toHaveTextContent(
      'Recorded test case outcomes conflict with the test process result.',
    )
    expect(within(sheet).getByText('assertion failed')).toBeInTheDocument()
  })

  it('explains unavailable framework evidence without showing unverified cases', async () => {
    serveTestOutput([{
      id: 'unavailable-report',
      schema_version: 2,
      run_id: fixtures.runCompleted.id,
      step_id: 'verify',
      evidence_source: 'unavailable',
      report_state: 'unsupported',
      framework: 'cargo',
      reporter: null,
      group: 'unit',
      suite: 'cargo',
      status: 'unknown',
      process_status: 'passed',
      inconsistent: false,
      total: null,
      passed: null,
      failed: null,
      skipped: null,
      summary: 'No supported framework report was produced.',
      cases: [{ name: 'not-verified', status: 'passed', detail: null }],
    }])
    const user = userEvent.setup()
    open('CB-1')
    const evidence = await screen.findByRole('complementary', { name: 'Verification evidence' })
    await user.click(within(evidence).getByRole('button', { name: 'View Unit tests results' }))
    const sheet = await screen.findByRole('dialog', { name: 'Unit tests results' })

    expect(within(sheet).getByText('Framework report unavailable')).toBeInTheDocument()
    expect(within(sheet).getByText(
      'No supported machine-readable framework report was produced for this step.',
    )).toBeInTheDocument()
    expect(within(sheet).getByText('No validated test outcomes')).toBeInTheDocument()
    expect(within(sheet).queryByText('not-verified')).not.toBeInTheDocument()
  })

  it('prints the test evidence report for PDF export', async () => {
    serveTestOutput()
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    const user = userEvent.setup()
    open('CB-1')
    const evidence = await screen.findByRole('complementary', { name: 'Verification evidence' })
    await user.click(within(evidence).getByRole('button', { name: 'View Unit tests results' }))
    const sheet = await screen.findByRole('dialog', { name: 'Unit tests results' })

    await user.click(within(sheet).getByRole('button', { name: 'Print / Save as PDF' }))

    expect(print).toHaveBeenCalledOnce()
  })

  it('shows selected-run scores with directional accessible bars and focus descriptions', async () => {
    open('CB-1')
    const assessment = await screen.findByRole('region', { name: 'Current branch assessment' })
    const quality = await within(assessment).findByRole('progressbar', { name: 'Code quality' })
    expect(quality).toHaveAttribute('aria-valuenow', '86')
    expect(quality).toHaveAttribute('aria-valuetext', '86 out of 100; higher is better')
    expect(quality).toHaveAttribute('data-direction', 'higher-better')
    for (const [name, value] of [['Overall risk', '22'], ['Blast radius', '35'], ['Production disruption', '18']]) {
      const risk = await within(assessment).findByRole('progressbar', { name })
      expect(risk).toHaveAttribute('aria-valuenow', value)
      expect(risk).toHaveAttribute('aria-valuetext', `${value} out of 100; higher is worse`)
      expect(risk).toHaveAttribute('data-direction', 'higher-worse')
    }
    expect(within(assessment).getByText('Higher is better')).toBeInTheDocument()
    expect(within(assessment).getByText('Lower is better')).toBeInTheDocument()
    // The band is spelled out, so colour is not the only signal.
    expect(within(assessment).getByText('Good')).toBeInTheDocument()
    expect(within(assessment).getAllByText('Low')).toHaveLength(3)

    within(assessment).getByRole('button', { name: 'Code quality score description' }).focus()
    expect(await screen.findByRole('tooltip')).toHaveTextContent(
      'Overall quality across correctness, readability, architecture, security, and performance. Higher is better.',
    )
  })

  it('shows partial scores and does not reuse scores from another selected run', async () => {
    const { retryId, retryRun } = serveRetryHistory()
    server.use(http.get(`${DEMO_URL}/runs/:run`, ({ params }) =>
      HttpResponse.json(String(params.run) === retryId
        ? { ...retryRun, review_scores: { code_quality: 73 } }
        : { ...fixtures.runCompleted, review_scores: null }),
    ))
    const user = userEvent.setup()
    open('CB-1')
    const assessment = await screen.findByRole('region', { name: 'Current branch assessment' })
    expect(await within(assessment).findByRole('progressbar', { name: 'Code quality' }))
      .toHaveAttribute('aria-valuenow', '73')
    expect(within(assessment).queryByRole('progressbar', { name: 'Overall risk' })).not.toBeInTheDocument()

    await user.click(within(screen.getByRole('navigation', { name: 'Run history' }))
      .getByRole('button', { name: 'Run 1' }))
    expect(await screen.findByRole('button', { name: 'Run 1' })).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() =>
      expect(within(assessment).queryByRole('progressbar', { name: 'Code quality' })).not.toBeInTheDocument(),
    )
  })

  it('does not call a clean trial merge ready when the target diverged, even on an older run', async () => {
    serveRetryHistory()
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key/change-assessment`, () =>
      HttpResponse.json({
        version: 1,
        as_of: '2026-12-07T10:00:00Z',
        merge: {
          status: 'diverged', target_branch: 'main', target_sha: 'abc123', feature_sha: 'def456',
          trial: 'clean', conflicting_paths: [], uncommitted_changes: true,
          reason: 'Default branch advanced; Stedra requires a fast-forward',
        },
        blast_radius: { status: 'unknown', reason: 'No deployable mapping configured' },
        production_disruption: { status: 'unknown', reason: 'No linked deployment and production telemetry' },
      }),
    ))
    const user = userEvent.setup()
    open('CB-1')
    const assessment = await screen.findByRole('region', { name: 'Current branch assessment' })
    await within(assessment).findByText('Cannot fast-forward')
    expect(assessment).toHaveTextContent('Cannot fast-forward')
    expect(assessment).toHaveTextContent('Trial merge: clean')
    expect(assessment).toHaveTextContent('abc123')
    expect(assessment).toHaveTextContent('def456')
    expect(assessment).toHaveTextContent('Uncommitted changes are not included')
    await user.click(within(screen.getByRole('navigation', { name: 'Run history' })).getByRole('button', { name: 'Run 1' }))
    expect(await screen.findByRole('region', { name: 'Current branch assessment' })).toHaveTextContent('Cannot fast-forward')
  })

  it('lists conflicting paths without mistaking them for a fast-forward', async () => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key/change-assessment`, () =>
      HttpResponse.json({
        version: 1, as_of: '2026-12-07T10:00:00Z',
        merge: {
          status: 'diverged', target_branch: 'main', target_sha: 'abc123', feature_sha: 'def456',
          trial: 'conflicts', conflicting_paths: ['src/file with spaces.py'],
          uncommitted_changes: false, reason: 'Default branch advanced; Stedra requires a fast-forward',
        },
        blast_radius: { status: 'unknown', reason: 'No deployable mapping configured' },
        production_disruption: { status: 'unknown', reason: 'No linked deployment and production telemetry' },
      }),
    ))
    open('CB-1')
    const assessment = await screen.findByRole('region', { name: 'Current branch assessment' })
    expect(await within(assessment).findByText('src/file with spaces.py')).toBeInTheDocument()
    expect(assessment).toHaveTextContent('Trial merge: conflicts')
    expect(assessment).toHaveTextContent('Cannot fast-forward')
  })

  it.each([404, 503])('shows assessment errors (%i) rather than treating missing evidence as safety', async (code) => {
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key/change-assessment`, () =>
      HttpResponse.json({ detail: 'Git assessment unavailable' }, { status: code }),
    ))
    open('CB-1')
    expect(await screen.findByRole('alert')).toHaveTextContent('Git assessment unavailable')
    expect(screen.queryByText('Fast-forward eligible (committed snapshot)')).not.toBeInTheDocument()
  })

  it('does not assess a pending item with no branch', async () => {
    let requests = 0
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key/change-assessment`, () => {
      requests++
      return HttpResponse.json({ detail: 'Unexpected request' }, { status: 500 })
    }))
    open(fixtures.items.pending.key)
    await screen.findByRole('heading', { level: 1, name: fixtures.items.pending.title })
    expect(requests).toBe(0)
    expect(screen.queryByRole('region', { name: 'Current branch assessment' })).not.toBeInTheDocument()
  })

  it('orders the stepper from the workflow definition, with statuses', async () => {
    const user = userEvent.setup()
    open('CB-1')
    const nav = await screen.findByRole('navigation', { name: 'Pipeline' })
    await waitFor(() => expect(within(nav).getAllByRole('heading')).toHaveLength(5))
    // A finished run starts with every stage collapsed to its status; each opens on click.
    const stages = within(nav).getAllByRole('region')
    expect(stages.map((r) => r.dataset.stageStatus)).toEqual(['completed', 'completed', 'completed', 'completed', 'completed'])
    expect(within(nav).queryByRole('button', { name: 'specify, completed' })).not.toBeInTheDocument()
    for (const h of within(nav).getAllByRole('heading')) await user.click(within(h).getByRole('button'))
    const steps = within(nav)
      .getAllByRole('button')
      .filter((b) => b.dataset.step)
      .map((b) => [b.dataset.step, b.dataset.status])
    expect(steps.slice(0, 6)).toEqual([
      ['constitution-run', 'skipped'],
      ['specify', 'completed'],
      ['clarify-run', 'completed'],
      ['clarify-gate', 'completed'],
      ['plan', 'completed'],
      ['find-skills', 'completed'],
    ])
    expect(steps.at(-1)).toEqual(['converged-check', 'completed'])
  })

  it('clicking a step shows its log lines', async () => {
    const user = userEvent.setup()
    open('CB-1')
    await user.click(await screen.findByRole('button', { name: /1\. specify & clarify/ }))
    const specify = await screen.findByRole('button', { name: 'specify, completed' })
    expect(specify).toHaveTextContent('specify')
    expect(specify).toHaveTextContent('stedra-specify')
    await user.click(specify)
    expect(specify).toHaveAttribute('aria-current', 'step')
    const panel = screen.getByRole('region', { name: 'Step log: specify' })
    const log = await within(panel).findByRole('log', { name: 'Log of specify' })
    expect(await within(log).findByText('Reading the request and the codebase to scope the feature.')).toBeInTheDocument()
    expect(within(log).getByText(/Completed: Read file/)).toBeInTheDocument()
    expect(within(log).getByText(/README\.md/)).toBeInTheDocument()
    expect(within(panel).queryByText('Changed files')).not.toBeInTheDocument()
    expect(within(panel).getByText('Click to collapse log')).toBeInTheDocument()

    await user.click(within(panel).getByRole('button', { name: 'Collapse the step log' }))
    expect(within(panel).queryByRole('log')).not.toBeInTheDocument()
    expect(within(panel).getByText('Click to expand log')).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: 'Expand the step log' }))
    expect(await within(panel).findByRole('log', { name: 'Log of specify' })).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: 'Close the step log' }))
    await waitFor(() => expect(screen.queryByRole('log')).not.toBeInTheDocument())
  })

  it('opens the traceability sheet with the run events as JSON', async () => {
    const user = userEvent.setup()
    open('CB-1')
    await user.click(await screen.findByRole('button', { name: 'View Traceability JSON' }))
    const dialog = await screen.findByRole('dialog', { name: 'Traceability JSON' })
    const json = await within(dialog).findByTestId('monaco')
    await waitFor(() => expect(json.textContent).toContain('"type": "run_created"'))
  })

  it('shows the audit trail', async () => {
    open('CB-1')
    expect(await screen.findByText('Decided a work item gate')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Activity' })).toHaveTextContent('Clarifications match what finance asked for.')
  })
})

describe('ExecutionScreen: not completed', () => {
  it('keeps the running step log collapsed until a step is selected', async () => {
    const started = fixtures.items.started
    const runningRun = {
      ...fixtures.runCompleted,
      id: started.run_id,
      status: 'running' as const,
      ended_at: null,
      steps: fixtures.runCompleted.steps.map((step) =>
        step.step_id === 'implement' ? { ...step, status: 'running' as const } : step,
      ),
    }
    server.use(http.get(`${DEMO_URL}/runs/${started.run_id}`, () => HttpResponse.json(runningRun)))
    const user = userEvent.setup()
    open(started.key)

    const nav = await screen.findByRole('navigation', { name: 'Pipeline' })
    expect(await within(nav).findByRole('button', { name: 'implement, running' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Step log: implement' })).not.toBeInTheDocument()

    await user.click(within(nav).getByRole('button', { name: 'implement, running' }))
    expect(await screen.findByRole('region', { name: 'Step log: implement' })).toBeInTheDocument()
  })

  it('hides the scores while the item is started', async () => {
    open('CB-4')
    expect(await screen.findByRole('heading', { level: 1, name: 'Usage-based billing for API calls' })).toBeInTheDocument()
    expect(screen.queryByText('Placeholder')).not.toBeInTheDocument()
    expect(screen.queryByRole('complementary', { name: 'Verification evidence' })).not.toBeInTheDocument()
  })

  it('abort needs a reason', async () => {
    const user = userEvent.setup()
    const bodies: unknown[] = []
    server.use(
      http.post(`${DEMO_URL}/repos/:repo/work-items/:key/abort`, async ({ request }) => {
        bodies.push(await request.json())
        return HttpResponse.json(fixtures.items.started)
      }),
    )
    open('CB-4')
    await screen.findByRole('button', { name: 'Abort…' })
    // Enabled once the roles load (the Tip wrapper goes, so query again).
    await waitFor(() => expect(screen.getByRole('button', { name: 'Abort…' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: 'Abort…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Abort CB-4?' })
    await user.click(within(dialog).getByRole('button', { name: 'Abort CB-4' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Give a reason')
    expect(bodies).toEqual([])
    await user.type(within(dialog).getByRole('textbox', { name: /Reason/ }), 'Wrong spec')
    await user.click(within(dialog).getByRole('button', { name: 'Abort CB-4' }))
    await waitFor(() => expect(bodies).toEqual([{ reason: 'Wrong spec' }]))
  })

  it('shows the reason callout of a buggy item with Relaunch', async () => {
    open('CB-12')
    expect(await screen.findByText(fixtures.items.buggy.reason!)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Relaunch' })).toBeInTheDocument()
  })

  it('shows a blocked prerequisite and offers verification retry', async () => {
    const item = {
      ...fixtures.items.buggy,
      status: 'blocked',
      reason: '1 task blocked by a prerequisite.',
      verification: {
        outcome: 'buggy',
        blocked: true,
        tasks: [{ id: 'T010', reason: 'Safari automation is disabled', next_action: 'Enable Safari automation' }],
      },
    }
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/:key`, () => HttpResponse.json(item)))
    open('CB-12')
    expect(await screen.findByText('Verification blocked')).toBeInTheDocument()
    expect(screen.getByText('Enable Safari automation', { exact: false })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry verification' })).toBeInTheDocument()
  })
})

describe('ExecutionScreen: actions (the shared rules)', () => {
  const header = async () => {
    await screen.findByRole('heading', { level: 1 })
    // Roles loaded: the verbs are enabled.
    await waitFor(() => expect(screen.getAllByRole('button').some((b) => !b.hasAttribute('disabled'))).toBe(true))
  }

  it('an aborted item is view only: no Abort, no Resume', async () => {
    open('CB-11')
    await header()
    expect(screen.queryByRole('button', { name: 'Abort…' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Resume' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Retry|Relaunch|Start|Pause/ })).not.toBeInTheDocument()
  })

  it('an item a person paused offers Resume and Abort', async () => {
    open('CB-10')
    await header()
    expect(await screen.findByRole('button', { name: 'Resume' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Abort…' })).toBeInTheDocument()
  })

  it('a failed run offers Retry', async () => {
    open('CB-8')
    await header()
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('a refused start offers Start, never Retry', async () => {
    const refused = { ...fixtures.items.pending, key: 'CB-30', id: 'CB-30', status: 'needs_attention', start_error: 'No test command', reason: 'No test command' }
    server.use(http.get(`${DEMO_URL}/repos/:repo/work-items/CB-30`, () => HttpResponse.json(refused)))
    open('CB-30')
    await header()
    expect(await screen.findByRole('button', { name: 'Start' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Abort…' })).not.toBeInTheDocument()
  })

  it('a pending item offers Start, Edit and Delete…; deleting confirms, then goes to the dashboard', async () => {
    const pending = fixtures.items.pending
    const deleted: string[] = []
    server.use(
      http.delete(`${DEMO_URL}/repos/:repo/work-items/:key`, ({ params }) => {
        deleted.push(String(params.key))
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    const { router } = open(pending.key)
    await header()
    expect(await screen.findByRole('button', { name: 'Start' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Edit' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: 'Delete…' }))
    const dialog = await screen.findByRole('dialog', { name: `Delete ${pending.key}?` })
    await user.click(within(dialog).getByRole('button', { name: `Delete ${pending.key}` }))
    await waitFor(() => expect(deleted).toEqual([pending.key]))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/p/${REPO}`))
  })
})

describe('ExecutionScreen: gate (4b)', () => {
  it('does not offer installation when skill suggestions are missing', async () => {
    serveSkillsRun()
    server.use(
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}`, () => HttpResponse.json({
        ...fixtures.runGate,
        id: gateItem.run_id,
        waiting: { ...fixtures.runGate.waiting, step_id: 'skills-gate', options: ['install', 'reject'] },
      })),
    )
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    expect(await within(banner).findByText(/Skill suggestions are unavailable/)).toBeInTheDocument()
    expect(within(banner).getByRole('button', { name: 'Approve install (0)' })).toBeDisabled()
  })

  it('reviews skills individually, selects all or clears all, and skips without a selection', async () => {
    serveSkillsRun()
    const bodies = captureGate()
    const user = userEvent.setup()
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    expect(await within(banner).findByText('OpenAPI contracts for payment endpoints')).toBeInTheDocument()
    expect(banner).not.toHaveTextContent('Found an API contract skill')
    expect(banner).not.toHaveTextContent('Clarifications & proposed resolutions')
    expect(within(banner).getByRole('button', { name: 'Approve install (0)' })).toBeDisabled()
    expect(within(banner).getByRole('link', { name: /agents-inc\/skills@api-specs-openapi/ })).toHaveAttribute(
      'href', 'https://github.com/agents-inc/skills',
    )
    await user.click(within(banner).getByRole('button', { name: 'Select all' }))
    expect(within(banner).getByRole('button', { name: 'Approve install (2)' })).toBeEnabled()
    await user.click(within(banner).getByRole('button', { name: 'Clear all' }))
    expect(within(banner).getByRole('button', { name: 'Approve install (0)' })).toBeDisabled()
    await user.click(within(banner).getByRole('button', { name: 'Skip installation' }))
    await waitFor(() => expect(bodies).toEqual([{ choice: 'reject' }]))
  })

  it('shows the decision section instead of a log when selecting a paused step', async () => {
    serveGateRun()
    const scrollIntoView = vi.spyOn(HTMLElement.prototype, 'scrollIntoView')
    const user = userEvent.setup()
    open('CB-6')

    expect(await screen.findByRole('heading', { name: 'Needs your decision' })).toBeInTheDocument()
    const nav = await screen.findByRole('navigation', { name: 'Pipeline' })
    await user.click(await within(nav).findByRole('button', { name: 'clarify-gate, paused' }))

    expect(screen.getByRole('heading', { name: 'Needs your decision' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Step log: clarify-gate' })).not.toBeInTheDocument()
    await waitFor(() => expect(scrollIntoView).toHaveBeenCalled())
    expect(scrollIntoView.mock.contexts.at(-1)).toContainElement(screen.getByRole('region', { name: 'Gate review' }))
  })

  it('opens a changed file from the gate review', async () => {
    serveGateRun()
    const clarifyRun = fixtures.runGate.steps.find((step) => step.step_id === 'clarify-run')!
    const clarifyChanges = fixtures.changes.steps.find((step) => step.step_id === 'clarify-run')!
    const path = clarifyChanges.files[0].path
    server.use(
      http.get(`${DEMO_URL}/runs/:run/changes`, () =>
        HttpResponse.json({
          ...fixtures.changes,
          run_id: gateItem.run_id,
          steps: [{ ...clarifyChanges, exec_id: clarifyRun.exec_id, run_id: gateItem.run_id }],
        }),
      ),
      http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files/content`, ({ request }) => {
        const filePath = new URL(request.url).searchParams.get('path') ?? ''
        return HttpResponse.json({
          path: filePath,
          source: 'worktree',
          size: 23,
          binary: false,
          truncated: false,
          text: '# Proposed clarifications\n',
        })
      }),
    )
    const user = userEvent.setup()
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    await user.click(await within(banner).findByRole('button', { name: `Open ${path}` }))

    const sheet = await screen.findByRole('dialog', { name: path })
    expect(await within(sheet).findByRole('heading', { name: 'Proposed clarifications' })).toBeVisible()
  })

  it('shows the shared summary, decision effects, changed files, and explicit handoffs', async () => {
    serveGateRun()
    const clarifyRun = fixtures.runGate.steps.find((step) => step.step_id === 'clarify-run')!
    const clarifyChanges = fixtures.changes.steps.find((step) => step.step_id === 'clarify-run')!
    const path = clarifyChanges.files[0].path
    const summary = 'Resolved the invoice treatment.\n\n- **Confirmed** the ECB rate'
    const event = {
      seq: 100,
      ts: '2026-12-03T09:07:26Z',
      run_id: gateItem.run_id,
      type: 'engine_event',
      exec_id: clarifyRun.exec_id,
      hook_exec_id: null,
      event: { kind: 'message', text: summary },
    }
    server.use(
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}`, () => HttpResponse.json({
        ...fixtures.runGate,
        id: gateItem.run_id,
        waiting: {
          ...fixtures.runGate.waiting,
          questions: [
            {
              id: 'handoff-1', kind: 'handoff', question: 'Confirm reverse-charge wording with Finance.',
              approver: 'Finance lead', options: [], document: null, recommended: null,
              free_text: false, answer: null,
            },
            {
              id: 'handoff-2', kind: 'handoff', question: 'Publish the confirmed wording in the support guide.',
              approver: null, options: [], document: null, recommended: null,
              free_text: false, answer: null,
            },
            {
              id: 'setup-1', kind: 'setup', question: 'Do not show this as a handoff.',
              approver: null, options: [], document: null, recommended: null,
              free_text: false, answer: null,
            },
          ],
        },
      })),
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/events`, ({ request }) => {
        const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
        const events = after ? [] : [event]
        return HttpResponse.json({
          run_id: gateItem.run_id,
          events,
          next: events.length ? event.seq : after,
        })
      }),
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/changes`, () => HttpResponse.json({
        ...fixtures.changes,
        run_id: gateItem.run_id,
        steps: [{ ...clarifyChanges, exec_id: clarifyRun.exec_id, run_id: gateItem.run_id }],
      })),
      http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files/content`, ({ request }) => {
        const filePath = new URL(request.url).searchParams.get('path') ?? ''
        return HttpResponse.json({
          path: filePath, source: 'worktree', size: 23, binary: false, truncated: false, text: '# Review evidence\n',
        })
      }),
    )
    const user = userEvent.setup()
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    const confirmed = await within(banner).findByText('Confirmed', { exact: true })
    expect(confirmed.tagName).toBe('STRONG')
    expect(confirmed.closest('li')?.parentElement?.tagName).toBe('UL')
    const headings = within(banner).getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent)
    expect(headings.indexOf('Changed files')).toBeLessThan(headings.indexOf('Decision effects'))
    expect(within(banner).getByText('Approving continues the run.')).toBeInTheDocument()
    expect(within(banner).getByText('Rejecting aborts the run.')).toBeInTheDocument()
    expect(within(banner).getByText('Confirm reverse-charge wording with Finance.')).toBeInTheDocument()
    expect(within(banner).getByText('Approver: Finance lead')).toBeInTheDocument()
    const optionalApprover = within(banner).getByText('Publish the confirmed wording in the support guide.').closest('li')!
    expect(within(optionalApprover).queryByText(/Approver:/)).not.toBeInTheDocument()
    expect(within(banner).queryByText('Do not show this as a handoff.')).not.toBeInTheDocument()
    await user.click(await within(banner).findByRole('button', { name: `Open ${path}` }))
    const sheet = await screen.findByRole('dialog', { name: path })
    expect(await within(sheet).findByRole('heading', { name: 'Review evidence' })).toBeVisible()
  })

  it('keeps absent workflow, changed files, and handoffs explicit without inventing effects', async () => {
    serveGateRun()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/workflows/:id`, () => HttpResponse.json({ detail: 'not found' }, { status: 404 })),
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}`, () => HttpResponse.json({
        ...fixtures.runGate,
        id: gateItem.run_id,
        waiting: { ...fixtures.runGate.waiting, questions: null },
      })),
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/events`, ({ request }) => {
        const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
        return HttpResponse.json({ run_id: gateItem.run_id, events: [], next: after })
      }),
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/changes`, () => HttpResponse.json({
        run_id: gateItem.run_id, steps: [], totals: { files: 0, added: 0, removed: 0 },
      })),
    )
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    expect(await within(banner).findByText('Approving continues the run.')).toBeInTheDocument()
    expect(within(banner).getByText('No changed files are available for this review.')).toBeInTheDocument()
    expect(within(banner).queryByText(/Rejecting /)).not.toBeInTheDocument()
    expect(within(banner).queryByText('Handoffs')).not.toBeInTheDocument()
  })

  it('shows loading states while gate event and change evidence is pending', async () => {
    serveGateRun()
    server.use(
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/events`, async ({ request }) => {
        await new Promise((resolve) => setTimeout(resolve, 150))
        const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
        return HttpResponse.json({ run_id: gateItem.run_id, events: [], next: after })
      }),
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/changes`, async () => {
        await new Promise((resolve) => setTimeout(resolve, 150))
        return HttpResponse.json({ run_id: gateItem.run_id, steps: [], totals: { files: 0, added: 0, removed: 0 } })
      }),
    )
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    expect(await within(banner).findByText('Loading step summary…')).toBeInTheDocument()
    expect(await within(banner).findByText('Loading changed files…')).toBeInTheDocument()
    expect(within(banner).queryByText('The step left no summary.')).not.toBeInTheDocument()
    expect(within(banner).queryByText('No changed files are available for this review.')).not.toBeInTheDocument()
    expect(await within(banner).findByText('No changed files are available for this review.')).toBeInTheDocument()
  })

  it('shows gate evidence query failures instead of empty summary or file fallbacks', async () => {
    serveGateRun()
    server.use(
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/events`, () =>
        HttpResponse.json({ detail: 'event service unavailable' }, { status: 503 }),
      ),
      http.get(`${DEMO_URL}/runs/${gateItem.run_id}/changes`, () =>
        HttpResponse.json({ detail: 'changes service unavailable' }, { status: 503 }),
      ),
    )
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    expect(await within(banner).findByText('Step summary unavailable: event service unavailable')).toBeInTheDocument()
    expect(await within(banner).findByText('Changed files unavailable: changes service unavailable')).toBeInTheDocument()
    expect(within(banner).queryByText('The step left no summary.')).not.toBeInTheDocument()
    expect(within(banner).queryByText('No changed files are available for this review.')).not.toBeInTheDocument()
  })

  it('approve posts the choice and the note', async () => {
    serveGateRun()
    const bodies = captureGate()
    const user = userEvent.setup()
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    expect(await within(banner).findByText('on_reject: abort')).toBeInTheDocument()
    await waitFor(() => expect(within(banner).getByRole('textbox', { name: /Clarification override/ })).toBeEnabled())
    await user.type(within(banner).getByRole('textbox', { name: /Clarification override/ }), 'Use the ECB rate')
    await user.click(within(banner).getByRole('button', { name: 'Approve & Plan' }))
    await waitFor(() => expect(bodies).toEqual([{ choice: 'approve', note: 'Use the ECB rate' }]))
    // the gate step is highlighted in the stepper
    const nav = screen.getByRole('navigation', { name: 'Pipeline' })
    await waitFor(() => expect(within(nav).getByRole('button', { name: 'clarify-gate, paused' })).toBeInTheDocument())
  })

  it('reject posts choice reject', async () => {
    serveGateRun()
    const bodies = captureGate()
    const user = userEvent.setup()
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    await waitFor(() => expect(within(banner).getByRole('button', { name: 'Reject (Abort)' })).toBeEnabled())
    await user.click(within(banner).getByRole('button', { name: 'Reject (Abort)' }))
    await waitFor(() => expect(bodies).toEqual([{ choice: 'reject' }]))
  })

  it('a Member gets disabled buttons with the role reason', async () => {
    serveGateRun()
    asMember()
    const user = userEvent.setup()
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    // Roles loaded: a Member may work (Abort… is enabled) but not approve.
    await waitFor(() => expect(screen.getByRole('button', { name: 'Abort…' })).toBeEnabled())
    const approve = within(banner).getByRole('button', { name: 'Approve & Plan' })
    expect(approve).toBeDisabled()
    expect(within(banner).getByRole('button', { name: 'Reject (Abort)' })).toBeDisabled()
    await user.hover(approve.parentElement!)
    expect((await screen.findAllByText('Approving needs the Tech lead role on billing-engine-v2')).length).toBeGreaterThan(0)
  })
})

describe('ExecutionScreen: mobile', () => {
  it('keeps assessment and Activity in the single-column companion without a desktop rail', async () => {
    mockViewport(true)
    open('CB-1')

    const assessment = await screen.findByRole('region', { name: 'Current branch assessment' })
    const timeline = await screen.findByRole('heading', { name: 'Timeline' })
    const activity = await screen.findByRole('region', { name: 'Activity' })
    expect(screen.queryByRole('complementary', { name: 'Work item context' })).not.toBeInTheDocument()
    expect(screen.queryByRole('separator', { name: 'Resize Pipeline panel' })).not.toBeInTheDocument()
    expect(screen.queryByRole('separator', { name: 'Resize Work item context panel' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Execution details' })).not.toBeInTheDocument()
    expect(assessment.compareDocumentPosition(timeline) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(timeline.compareDocumentPosition(activity) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('selects individual skills in the sticky review and installs only the selected one', async () => {
    mockViewport(true)
    serveSkillsRun()
    const bodies = captureGate()
    const user = userEvent.setup()
    open('CB-6')
    const banner = await screen.findByRole('region', { name: 'Gate review' })
    const approve = await screen.findByRole('button', { name: 'Approve install (0)' })
    expect(approve).toBeDisabled()
    expect(banner).not.toHaveTextContent('Clarifications & proposed resolutions')
    await user.click(within(banner).getByRole('checkbox', { name: 'api-specs-openapi' }))
    expect(screen.getByRole('button', { name: 'Approve install (1)' })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'Approve install (1)' }))
    await waitFor(() => expect(bodies).toEqual([
      { choice: 'install', selected_skills: ['agents-inc/skills@api-specs-openapi'] },
    ]))
  })

  it('shows cumulative item activity rather than the net branch diff', async () => {
    mockViewport(true)
    open('CB-1')

    const diff = (await screen.findByText('diff')).parentElement!
    expect(diff).toHaveTextContent(/\+114\s+−6\s+9 files/)
  })

  it('shows retry history and each run’s timeline', async () => {
    serveRetryHistory()
    mockViewport(true)
    const user = userEvent.setup()
    open('CB-1')
    const history = await screen.findByRole('navigation', { name: 'Run history' })
    expect(await screen.findByText('verify-only')).toBeInTheDocument()
    await user.click(within(history).getByRole('button', { name: /Run 1/ }))
    expect(await screen.findByText('specify')).toBeInTheDocument()
    expect(screen.queryByText('verify-only')).not.toBeInTheDocument()
  })

  it('shows the sticky gate bar and no terminal', async () => {
    mockViewport(true)
    serveGateRun()
    open('CB-6')
    expect(await screen.findByRole('link', { name: `Back to ${REPO}` })).toHaveTextContent('CB-6')
    expect(screen.getByRole('button', { name: 'Approve & Plan' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject (Abort)' })).toBeInTheDocument()
    expect(screen.queryByRole('log')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'View Traceability JSON' })).not.toBeInTheDocument()
    expect(screen.queryByText('Placeholder')).not.toBeInTheDocument()
  })

  it("doesn't open the event stream (no log on mobile)", async () => {
    const started = fixtures.items.started
    const streams: string[] = []
    server.use(
      http.get(`${DEMO_URL}/runs/${started.run_id}`, () =>
        HttpResponse.json({ ...fixtures.runCompleted, id: started.run_id, status: 'running', ended_at: null }),
      ),
      http.get(`${DEMO_URL}/runs/:run/events`, ({ request }) => {
        if (request.headers.get('Accept')?.includes('text/event-stream')) {
          streams.push(request.url)
          return new HttpResponse(null, { status: 204 })
        }
        return HttpResponse.json({ run_id: started.run_id, events: [], next: 0 })
      }),
    )
    mockViewport(true)
    open(started.key)
    expect(await screen.findByRole('link', { name: `Back to ${REPO}` })).toBeInTheDocument()
    await screen.findByRole('button', { name: 'Pause' })
    await new Promise((r) => setTimeout(r, 50))
    expect(streams).toEqual([])
  })

  it('polls run notices during an active mobile run without opening SSE', async () => {
    const started = fixtures.items.started
    const startEvent: RunEvent = {
      seq: 1,
      ts: '2026-12-23T11:00:00Z',
      run_id: started.run_id!,
      type: 'run_started',
      workflow: 'automated',
    }
    const notice: RunEvent = {
      seq: 2,
      ts: '2026-12-23T11:00:05Z',
      run_id: started.run_id!,
      type: 'notice',
      message: "Configured engine 'claude' is unavailable; using 'copilot'.",
    }
    let afterOneRequests = 0
    const streams: string[] = []
    server.use(
      http.get(`${DEMO_URL}/runs/${started.run_id}`, () =>
        HttpResponse.json({ ...fixtures.runCompleted, id: started.run_id, status: 'running', ended_at: null }),
      ),
      http.get(`${DEMO_URL}/runs/${started.run_id}/events`, ({ request }) => {
        if (request.headers.get('Accept')?.includes('text/event-stream')) {
          streams.push(request.url)
          return new HttpResponse(null, { status: 204 })
        }
        const after = Number(new URL(request.url).searchParams.get('after') ?? 0)
        if (after === 0) {
          return HttpResponse.json({ run_id: started.run_id, events: [startEvent], next: 1 })
        }
        afterOneRequests += 1
        if (afterOneRequests === 1) {
          return HttpResponse.json({ run_id: started.run_id, events: [], next: after })
        }
        if (after === 1) {
          return HttpResponse.json({ run_id: started.run_id, events: [notice], next: 2 })
        }
        return HttpResponse.json({ run_id: started.run_id, events: [], next: after })
      }),
    )
    mockViewport(true)
    open(started.key)

    await screen.findByRole('heading', { name: 'Timeline' })
    await waitFor(() => expect(afterOneRequests).toBe(1))
    expect(screen.queryByRole('log', { name: 'Run notices' })).not.toBeInTheDocument()

    await new Promise((resolve) => setTimeout(resolve, 5_200))
    const runNotices = await screen.findByRole('log', { name: 'Run notices' }, { timeout: 2_000 })
    expect(within(runNotices).getByText(`Run notice: ${notice.message}`)).toBeVisible()
    expect(streams).toEqual([])
  }, 12_000)

  it('shows the sample test matrix and current assessment on mobile', async () => {
    serveTestOutput()
    mockViewport(true)
    const user = userEvent.setup()
    open('CB-1')
    expect(await screen.findByText('Sample counts, not actual run results.')).toBeInTheDocument()
    const assessment = await screen.findByRole('region', { name: 'Current branch assessment' })
    expect(assessment).toHaveTextContent('Production disruption')
    expect(await within(assessment).findByRole('progressbar', { name: 'Code quality' }))
      .toHaveAttribute('aria-valuenow', '86')
    expect(screen.queryByRole('log')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'View Unit tests results' }))
    expect(await screen.findByRole('dialog', { name: 'Unit tests results' })).toBeInTheDocument()
    expect(await screen.findByText('tests/unit/test_invoice.py::test_charge')).toBeInTheDocument()
  })
})

describe('ExecutionScreen: pipeline progress', () => {
  it('keeps the current-step header metric and per-group outcome bars', async () => {
    open('CB-1')

    const pipeline = await screen.findByRole('navigation', { name: 'Pipeline' })
    expect(await screen.findByText(/^step \d+ of \d+$/)).toBeInTheDocument()
    expect(await within(pipeline).findAllByRole('group', { name: /^Progress for / })).not.toHaveLength(0)
    expect(screen.queryByRole('group', { name: /^Pipeline progress:/ })).not.toBeInTheDocument()
  })

  it('keeps observed steps but hides outcome summaries without a workflow definition', async () => {
    serveGateRun()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/workflows/:id`, () =>
        HttpResponse.json({ ...fixtures.workflowAutomated, definition: null }),
      ),
    )
    open('CB-6')

    const pipeline = await screen.findByRole('navigation', { name: 'Pipeline' })
    expect(await within(pipeline).findByRole('button', { name: /clarify-run/ })).toBeInTheDocument()
    expect(within(pipeline).queryByRole('group', { name: /progress/i })).not.toBeInTheDocument()
  })
})

