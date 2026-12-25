import { describe, expect, it } from 'vitest'
import type { RunEvent, StepRecord, TestReport } from '@/api/types'
import { collectExecutedTests, parseTestCases } from '../testResults'

const report: TestReport = {
  id: 'report-1',
  schema_version: 2,
  run_id: 'run',
  step_id: 'verify',
  evidence_source: 'framework',
  report_state: 'generated',
  framework: 'pytest',
  reporter: 'JUnit XML',
  group: 'unit',
  suite: 'verify',
  status: 'failed',
  process_status: 'failed',
  inconsistent: false,
  total: 2,
  passed: 1,
  failed: 1,
  skipped: 0,
  summary: '1 passed, 1 failed',
  cases: [
    { name: 'test_invoice.py::test_charge', status: 'passed', detail: null },
    { name: 'test_invoice.py::test_refund', status: 'failed', detail: 'expected 12.34, received 12.33' },
  ],
}

describe('parseTestCases', () => {
  it('extracts named results from common test-runner output', () => {
    expect(parseTestCases([
      'test_charge (tests.test_invoice.InvoiceTests.test_charge) ... ok',
      'tests/test_invoice.py::test_refund PASSED [ 50%]',
      '--- FAIL: TestProration (0.00s)',
      'test billing::test_invoice ... ok',
      '✓ invoice applies a credit (12 ms)',
    ].join('\n'))).toEqual([
      { name: 'test_charge (tests.test_invoice.InvoiceTests.test_charge)', status: 'passed', detail: null },
      { name: 'tests/test_invoice.py::test_refund', status: 'passed', detail: null },
      { name: 'TestProration', status: 'failed', detail: null },
      { name: 'billing::test_invoice', status: 'passed', detail: null },
      { name: 'invoice applies a credit', status: 'passed', detail: null },
    ])
  })

  it('does not invent individual test names from summary-only output', () => {
    expect(parseTestCases('Ran 9 tests in 0.004s\n\nOK')).toEqual([])
  })
})

describe('collectExecutedTests', () => {
  it('reconstructs a display-safe report from legacy engine events', () => {
    const base = { run_id: 'run', ts: '2026-01-01T00:00:00Z' }
    const events: RunEvent[] = [
      {
        ...base,
        seq: 1,
        type: 'engine_event',
        exec_id: 'exec',
        hook_exec_id: null,
        event: {
          kind: 'tool_call',
          call_id: 'test',
          name: 'Bash',
          input: { command: 'pytest -v' },
        },
      },
      {
        ...base,
        seq: 2,
        type: 'engine_event',
        exec_id: 'exec',
        hook_exec_id: null,
        event: {
          kind: 'tool_result',
          call_id: 'test',
          output: 'tests/test_invoice.py::test_charge PASSED',
          is_error: false,
          duration_ms: 10,
        },
      },
      {
        ...base,
        seq: 3,
        type: 'engine_event',
        exec_id: 'exec',
        hook_exec_id: null,
        event: {
          kind: 'tool_call',
          call_id: 'read',
          name: 'Read',
          input: { file_path: 'tests/test_invoice.py' },
        },
      },
    ]

    const result = collectExecutedTests(events, [])
    expect(result).toMatchObject([
      {
        group: 'unit',
        status: 'passed',
        process_status: 'passed',
        cases: [{ name: 'tests/test_invoice.py::test_charge', status: 'passed' }],
      },
    ])
    expect(result[0]).not.toHaveProperty('command')
    expect(result[0]).not.toHaveProperty('output')
  })

  it('prefers persisted test reports over parsing the same step events again', () => {
    const base = { run_id: 'run', ts: '2026-01-01T00:00:00Z' }
    const events: RunEvent[] = [
      {
        ...base,
        seq: 1,
        type: 'engine_event',
        exec_id: 'exec',
        hook_exec_id: null,
        event: {
          kind: 'tool_call',
          call_id: 'test',
          name: 'Bash',
          input: { command: 'pytest -v' },
        },
      },
      {
        ...base,
        seq: 2,
        type: 'engine_event',
        exec_id: 'exec',
        hook_exec_id: null,
        event: {
          kind: 'tool_result',
          call_id: 'test',
          output: 'tests/test_invoice.py::test_charge FAILED',
          is_error: true,
          duration_ms: 10,
        },
      },
    ]
    const record = {
      id: 'exec',
      run_id: 'run',
      step_id: 'verify',
      step_type: 'command',
      parent_exec_id: null,
      iteration: null,
      attempt: 1,
      status: 'completed',
      started_at: '2026-01-01T00:00:00Z',
      ended_at: null,
      duration_ms: 10,
      output: { test_reports: [report] },
      error: null,
      changes: [],
      hooks: [],
      actions: [],
    } satisfies StepRecord

    expect(collectExecutedTests(events, [record])).toEqual([{ ...report, at: record.started_at }])
  })

  it('classifies schema-v1 reports as historical output-derived evidence', () => {
    const record = {
      id: 'exec',
      run_id: 'run',
      step_id: 'verify',
      step_type: 'command',
      parent_exec_id: null,
      iteration: null,
      attempt: 1,
      status: 'completed',
      started_at: '2026-01-01T00:00:00Z',
      ended_at: null,
      duration_ms: 10,
      output: { test_reports: [{ ...report, schema_version: 1 }] },
      error: null,
      changes: [],
      hooks: [],
      actions: [],
    } satisfies StepRecord

    expect(collectExecutedTests([], [record])).toMatchObject([{
      schema_version: 1,
      evidence_source: 'output_derived',
      report_state: 'generated',
      framework: null,
      reporter: null,
    }])
  })

  it('downgrades malformed schema-v2 provenance to unavailable evidence', () => {
    const record = {
      id: 'exec',
      run_id: 'run',
      step_id: 'verify',
      step_type: 'command',
      parent_exec_id: null,
      iteration: null,
      attempt: 1,
      status: 'completed',
      started_at: '2026-01-01T00:00:00Z',
      ended_at: null,
      duration_ms: 10,
      output: {
        test_reports: [{
          ...report,
          evidence_source: 'invented',
          cases: [{ name: 'unverified', status: 'passed', detail: null }],
        }],
      },
      error: null,
      changes: [],
      hooks: [],
      actions: [],
    } satisfies StepRecord

    expect(collectExecutedTests([], [record])).toMatchObject([{
      evidence_source: 'unavailable',
      report_state: 'invalid',
      status: 'unknown',
      cases: [],
      total: null,
    }])
  })

  it('reconstructs a suite report from a legacy shell record', () => {
    const record = {
      id: 'shell-exec',
      run_id: 'run',
      step_id: 'verify',
      step_type: 'shell',
      parent_exec_id: null,
      iteration: null,
      attempt: 1,
      status: 'completed',
      started_at: '2026-01-01T00:00:00Z',
      ended_at: null,
      duration_ms: 10,
      output: { stdout: 'test_invoice.py::test_charge PASSED' },
      error: null,
      changes: [],
      hooks: [],
      actions: [
        {
          seq: 1,
          kind: 'tool_call',
          tool_name: 'shell',
          input: 'pytest -v',
          result: null,
          is_error: false,
          duration_ms: null,
          ts: '2026-01-01T00:00:00Z',
        },
      ],
    } satisfies StepRecord

    expect(collectExecutedTests([], [record])).toMatchObject([
      {
        id: 'shell-exec',
        group: 'unit',
        status: 'passed',
        cases: [{ name: 'test_invoice.py::test_charge', status: 'passed' }],
      },
    ])
  })

  it('does not match an unrelated command that mentions unittest', () => {
    const events: RunEvent[] = [
      {
        run_id: 'run',
        ts: '2026-01-01T00:00:00Z',
        seq: 1,
        type: 'engine_event',
        exec_id: 'exec',
        hook_exec_id: null,
        event: {
          kind: 'tool_call',
          call_id: 'search',
          name: 'Bash',
          input: { command: 'npx --yes skills find python unittest' },
        },
      },
      {
        run_id: 'run',
        ts: '2026-01-01T00:00:01Z',
        seq: 2,
        type: 'engine_event',
        exec_id: 'exec',
        hook_exec_id: null,
        event: {
          kind: 'tool_result',
          call_id: 'search',
          output: 'No skills found',
          is_error: false,
          duration_ms: 10,
        },
      },
    ]

    expect(collectExecutedTests(events, [])).toEqual([])
  })

  it('preserves group classification from legacy step names and commands', () => {
    const base = {
      id: 'check',
      run_id: 'run',
      step_id: 'unit-tests',
      step_type: 'shell',
      parent_exec_id: null,
      iteration: null,
      attempt: 1,
      status: 'completed',
      started_at: '2026-01-01T00:00:00Z',
      ended_at: null,
      duration_ms: 10,
      output: { stdout: 'No lint errors' },
      error: null,
      changes: [],
      hooks: [],
      actions: [{
        seq: 1,
        kind: 'tool_call',
        tool_name: 'shell',
        input: 'pytest -v',
        result: null,
        is_error: false,
        duration_ms: null,
        ts: '2026-01-01T00:00:00Z',
      }],
    } satisfies StepRecord
    const integration = { ...base, id: 'integration', step_id: 'integration-tests' }
    const e2e = {
      ...base,
      id: 'e2e',
      step_id: 'e2e-tests',
      actions: [{ ...base.actions[0], input: 'playwright test' }],
    } satisfies StepRecord
    const lint = {
      ...base,
      id: 'lint',
      step_id: 'lint',
      actions: [{ ...base.actions[0], input: 'npm run lint' }],
    } satisfies StepRecord

    expect(collectExecutedTests([], [integration, e2e, lint])).toMatchObject([
      { id: 'integration', group: 'integration' },
      { id: 'e2e', group: 'e2e' },
      { id: 'lint', group: 'security_lint', status: 'passed' },
    ])
  })
})
