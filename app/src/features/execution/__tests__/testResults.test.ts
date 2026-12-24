import { describe, expect, it } from 'vitest'
import type { RunEvent, StepRecord } from '@/api/types'
import { collectExecutedTests, parseTestCases } from '../testResults'

describe('parseTestCases', () => {
  it('extracts named results from common test-runner output', () => {
    expect(parseTestCases([
      'test_charge (tests.test_invoice.InvoiceTests.test_charge) ... ok',
      'tests/test_invoice.py::test_refund PASSED [ 50%]',
      '--- FAIL: TestProration (0.00s)',
      'test billing::test_invoice ... ok',
      '✓ invoice applies a credit (12 ms)',
    ].join('\n'))).toEqual([
      { name: 'test_charge (tests.test_invoice.InvoiceTests.test_charge)', status: 'passed' },
      { name: 'tests/test_invoice.py::test_refund', status: 'passed' },
      { name: 'TestProration', status: 'failed' },
      { name: 'billing::test_invoice', status: 'passed' },
      { name: 'invoice applies a credit', status: 'passed' },
    ])
  })

  it('does not invent individual test names from summary-only output', () => {
    expect(parseTestCases('Ran 9 tests in 0.004s\n\nOK')).toEqual([])
  })
})

describe('collectExecutedTests', () => {
  it('includes only test commands and pairs each with its recorded result', () => {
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
    expect(collectExecutedTests(events, [])).toMatchObject([
      {
        command: 'pytest -v',
        group: 'unit',
        cases: [{ name: 'tests/test_invoice.py::test_charge', status: 'passed' }],
      },
    ])
  })

  it('reads captured output from shell-step records', () => {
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
        { seq: 1, kind: 'tool_call', tool_name: 'shell', input: 'pytest -v', result: null, is_error: false, duration_ms: null, ts: '2026-01-01T00:00:00Z' },
      ],
    } satisfies StepRecord
    expect(collectExecutedTests([], [record])).toMatchObject([
      {
        command: 'pytest -v',
        group: 'unit',
        cases: [{ name: 'test_invoice.py::test_charge', status: 'passed' }],
      },
    ])
    const integration = {
      ...record,
      id: 'integration',
      step_id: 'integration-tests',
      actions: [{ ...record.actions[0], input: 'pytest tests/integration -v' }],
    } satisfies StepRecord
    const e2e = {
      ...record,
      id: 'e2e',
      step_id: 'e2e-tests',
      actions: [{ ...record.actions[0], input: 'playwright test' }],
    } satisfies StepRecord
    const lint = {
      ...record,
      id: 'lint',
      step_id: 'lint',
      actions: [{ ...record.actions[0], input: 'npm run lint' }],
      output: { stdout: 'No lint errors' },
    } satisfies StepRecord

    expect(collectExecutedTests([], [integration, e2e, lint])).toMatchObject([
      { id: 'integration', group: 'integration' },
      { id: 'e2e', group: 'e2e' },
      { id: 'lint', group: 'security_lint', status: 'passed' },
    ])
  })
})
