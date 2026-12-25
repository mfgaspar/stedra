import type {
  RunEvent,
  StepRecord,
  TestCaseReport,
  TestEvidenceCaseStatus,
  TestEvidenceSource,
  TestEvidenceStatus,
  TestReportState,
  TestReport,
} from '@/api/types'

export const TEST_GROUPS = {
  unit: 'Unit tests',
  integration: 'Integration',
  e2e: 'E2E tests',
  security_lint: 'Security / Lint',
} as const

export type TestGroup = keyof typeof TEST_GROUPS
export type CollectedTestReport = TestReport & {
  at: string | null
  evidence_source: TestEvidenceSource
  report_state: TestReportState
  framework: string | null
  reporter: string | null
}

const TEST_RUNNERS = new Set([
  'pytest',
  'vitest',
  'jest',
  'mocha',
  'playwright',
  'cypress',
  'tox',
  'nosetests',
  'nosetests3',
])
const SECURITY_LINT_TOOLS = new Set([
  'eslint',
  'stylelint',
  'ruff',
  'flake8',
  'mypy',
  'pyright',
  'bandit',
  'semgrep',
  'trivy',
  'gosec',
  'golangci-lint',
])
const CASE_STATUSES = new Set<TestEvidenceCaseStatus>(['passed', 'failed', 'skipped'])
const REPORT_STATUSES = new Set<TestEvidenceStatus>(['passed', 'failed', 'unknown'])

function commandSegments(command: string): string[][] {
  return command
    .split(/\r?\n|&&|\|\||[;|]/)
    .map((segment) => segment.trim().replace(/^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)+/, ''))
    .filter(Boolean)
    .map((segment) => segment.split(/\s+/).map((token) => token.replace(/^['"]|['"]$/g, '')))
}

function isTestCommand(command: string): boolean {
  return commandSegments(command).some((tokens) => {
    if (!tokens.length) return false
    if (['uv', 'poetry', 'pipenv'].includes(tokens[0]) && tokens[1] === 'run') tokens = tokens.slice(2)
    if (!tokens.length) return false
    const executable = tokens[0].split('/').at(-1)!.toLowerCase()
    if (TEST_RUNNERS.has(executable)) return true
    if (executable.startsWith('python') && tokens.length > 2) {
      if (tokens[1] === '-m' && ['unittest', 'pytest'].includes(tokens[2])) return true
      if (tokens[1].toLowerCase().startsWith('test') && tokens[1].endsWith('.py')) return true
    }
    if (['go', 'cargo', 'dotnet', 'mvn', 'gradle'].includes(executable) && tokens[1] === 'test') return true
    if (executable === 'make' && tokens[1]?.startsWith('test')) return true
    if (['npm', 'pnpm', 'yarn', 'bun'].includes(executable)) {
      const args = tokens.slice(1)
      return args[0]?.startsWith('test') === true || (args[0] === 'run' && args[1]?.startsWith('test') === true)
    }
    if (['npx', 'bunx'].includes(executable)) {
      let index = 1
      while (index < tokens.length && tokens[index].startsWith('-')) {
        if (['-p', '--package'].includes(tokens[index])) index += 1
        index += 1
      }
      return index < tokens.length && TEST_RUNNERS.has(tokens[index].toLowerCase())
    }
    return false
  })
}

function isSecurityLintCommand(command: string): boolean {
  return commandSegments(command).some((tokens) => {
    if (!tokens.length) return false
    if (['uv', 'poetry', 'pipenv'].includes(tokens[0]) && tokens[1] === 'run') tokens = tokens.slice(2)
    if (!tokens.length) return false
    const executable = tokens[0].split('/').at(-1)!.toLowerCase()
    if (SECURITY_LINT_TOOLS.has(executable)) return true
    if (['npm', 'pnpm', 'yarn', 'bun'].includes(executable)) {
      const args = tokens.slice(1)
      return args[0] === 'audit' || (args[0] === 'run' && args[1]?.startsWith('lint') === true)
    }
    return executable === 'cargo' && tokens[1] === 'audit'
  })
}

function isRecordedCheck(command: string): boolean {
  return isTestCommand(command) || isSecurityLintCommand(command)
}

function commandText(value: unknown): string | null {
  if (typeof value === 'string') {
    try {
      const parsed: unknown = JSON.parse(value)
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        const command = (parsed as Record<string, unknown>).command
        if (typeof command === 'string') return command
      }
    } catch {
      // Trace actions may store plain shell text instead of JSON.
    }
    return value
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const input = value as Record<string, unknown>
  for (const key of ['command', 'cmd', 'script']) {
    if (typeof input[key] === 'string') return input[key]
  }
  return null
}

function testGroup(command: string, output: string, stepId = ''): TestGroup {
  const source = `${stepId}\n${command}\n${output}`
  if (isSecurityLintCommand(command) || /\b(?:security|lint)\b/i.test(command)) return 'security_lint'
  if (/\b(?:playwright|cypress|e2e|end[-_. ]?to[-_. ]?end)\b/i.test(source)) return 'e2e'
  if (/\bintegration\b/i.test(source)) return 'integration'
  return 'unit'
}

function caseStatus(value: string): TestEvidenceCaseStatus | null {
  const state = value.toLowerCase()
  if (['ok', 'passed', 'pass', 'xpass'].includes(state)) return 'passed'
  if (['fail', 'failed', 'error'].includes(state)) return 'failed'
  if (['skip', 'skipped', 'ignored', 'xfail', 'xfailed'].includes(state)) return 'skipped'
  return null
}

export function parseTestCases(output: string): TestCaseReport[] {
  const cases: TestCaseReport[] = []
  for (const line of output.split(/\r?\n/)) {
    const unittest = /^\s*(.+?)\s+\(([^)]+)\)\s+\.\.\.\s+(ok|FAIL|ERROR|skipped)\b/i.exec(line)
    const pytest = /^\s*(.+?::\S+)\s+(PASSED|FAILED|SKIPPED|XFAIL|XPASS|ERROR)\b/i.exec(line)
      ?? /^\s*FAILED\s+(.+?::\S+)(?:\s+-|$)/i.exec(line)
    const go = /^\s*---\s+(PASS|FAIL|SKIP):\s+(\S+)/i.exec(line)
    const cargo = /^\s*test\s+(.+?)\s+\.\.\.\s+(ok|FAILED|ignored)\b/i.exec(line)
    const javascript = /^\s*(✓|✔|✗|×)\s+(.+?)(?:\s+\(\d+(?:\.\d+)?\s*(?:ms|s)\))?\s*$/u.exec(line)

    if (unittest) {
      const status = caseStatus(unittest[3])
      if (status) cases.push({ name: `${unittest[1]} (${unittest[2]})`, status, detail: null })
    } else if (pytest) {
      const status = caseStatus(pytest[2] ?? 'failed')
      if (status) cases.push({ name: pytest[1], status, detail: null })
    } else if (go) {
      const status = caseStatus(go[1])
      if (status) cases.push({ name: go[2], status, detail: null })
    } else if (cargo) {
      const status = caseStatus(cargo[2])
      if (status) cases.push({ name: cargo[1], status, detail: null })
    } else if (javascript) {
      cases.push({
        name: javascript[2],
        status: ['✗', '×'].includes(javascript[1]) ? 'failed' : 'passed',
        detail: null,
      })
    }
  }
  return cases
}

function outputSummary(output: string): string | null {
  return output
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => /^(?:Ran \d+ tests?\b|\d+ passed\b|Tests?:\s|Test Files\s|test result:)/i.test(line))
    .at(-1) ?? null
}

function summaryCounts(summary: string | null): Partial<Record<TestEvidenceCaseStatus, number>> {
  if (!summary) return {}
  const counts: Partial<Record<TestEvidenceCaseStatus, number>> = {}
  for (const match of summary.matchAll(/\b(\d+)\s+(passed|failed|skipped|ignored)\b/gi)) {
    const status = match[2].toLowerCase() === 'ignored' ? 'skipped' : match[2].toLowerCase() as TestEvidenceCaseStatus
    counts[status] = Number(match[1])
  }
  return counts
}

function legacyReport(
  id: string,
  command: string,
  output: string,
  processFailed: boolean,
  stepId: string,
  at: string | null,
): CollectedTestReport {
  const cases = parseTestCases(output)
  const summary = outputSummary(output)
  const summarized = summaryCounts(summary)
  const observed = {
    passed: cases.filter((testCase) => testCase.status === 'passed').length,
    failed: cases.filter((testCase) => testCase.status === 'failed').length,
    skipped: cases.filter((testCase) => testCase.status === 'skipped').length,
  }
  const unitTotal = /\bRan\s+(\d+)\s+tests?\b/i.exec(output)
  const total = unitTotal
    ? Number(unitTotal[1])
    : Object.values(summarized).length
      ? Object.values(summarized).reduce((count, value) => count + value, 0)
      : cases.length || null
  const complete = total === null || total === cases.length
  const failedCase = cases.some((testCase) => testCase.status === 'failed')
  const processStatus = processFailed ? 'failed' : 'passed'
  const status = processFailed || failedCase ? 'failed' : 'passed'
  const inconsistent = cases.length > 0 && failedCase !== processFailed
  const group = testGroup(command, output, stepId)
  const counts = {
    passed: summarized.passed ?? (complete ? observed.passed : null),
    failed: summarized.failed ?? (complete ? observed.failed : null),
    skipped: summarized.skipped ?? (complete ? observed.skipped : null),
  }

  return {
    id,
    schema_version: 0,
    run_id: null,
    step_id: stepId,
    evidence_source: 'output_derived',
    report_state: 'generated',
    framework: null,
    reporter: null,
    group,
    suite: stepId || 'Tests',
    status,
    process_status: processStatus,
    inconsistent,
    total,
    ...counts,
    summary,
    cases,
    at,
  }
}

function isTestCaseReport(value: unknown): value is TestCaseReport {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const testCase = value as Record<string, unknown>
  return typeof testCase.name === 'string'
    && typeof testCase.status === 'string'
    && CASE_STATUSES.has(testCase.status as TestEvidenceCaseStatus)
    && (testCase.detail === null || typeof testCase.detail === 'string')
}

function isTestReport(value: unknown): value is TestReport {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const report = value as Record<string, unknown>
  return typeof report.id === 'string'
    && typeof report.schema_version === 'number'
    && typeof report.step_id === 'string'
    && typeof report.group === 'string'
    && report.group in TEST_GROUPS
    && typeof report.suite === 'string'
    && typeof report.status === 'string'
    && REPORT_STATUSES.has(report.status as TestEvidenceStatus)
    && typeof report.process_status === 'string'
    && REPORT_STATUSES.has(report.process_status as TestEvidenceStatus)
    && typeof report.inconsistent === 'boolean'
    && ['total', 'passed', 'failed', 'skipped'].every((key) =>
      report[key] === null || typeof report[key] === 'number',
    )
    && (report.summary === null || typeof report.summary === 'string')
    && Array.isArray(report.cases)
    && report.cases.every(isTestCaseReport)
}

function normalizedReport(report: TestReport): Omit<CollectedTestReport, 'at'> {
  const source = report.evidence_source
  const state = report.report_state
  if (report.schema_version < 2 || source === 'output_derived') {
    return {
      ...report,
      evidence_source: 'output_derived',
      report_state: 'generated',
      framework: null,
      reporter: null,
    }
  }
  if (
    (source === 'framework' || source === 'unavailable')
    && state
    && ['generated', 'unsupported', 'invalid', 'interrupted'].includes(state)
    && ((source === 'framework' && state === 'generated')
      || (source === 'unavailable' && state !== 'generated'))
    && (report.framework === null || typeof report.framework === 'string')
    && (report.reporter === null || typeof report.reporter === 'string')
  ) {
    return {
      ...report,
      evidence_source: source,
      report_state: state,
      framework: report.framework ?? null,
      reporter: report.reporter ?? null,
    }
  }
  return {
    ...report,
    evidence_source: 'unavailable',
    report_state: 'invalid',
    framework: null,
    reporter: null,
    status: 'unknown',
    process_status: report.process_status,
    inconsistent: false,
    total: null,
    passed: null,
    failed: null,
    skipped: null,
    summary: 'The saved report provenance could not be validated.',
    cases: [],
  }
}

function structuredReports(record: StepRecord): Omit<CollectedTestReport, 'at'>[] {
  const reports = record.output?.test_reports
  return Array.isArray(reports)
    ? reports.filter(isTestReport).map(normalizedReport)
    : []
}

/** Prefer persisted reports; derive a display-safe report from durable legacy output if needed. */
export function collectExecutedTests(events: RunEvent[], records: StepRecord[]): CollectedTestReport[] {
  const structuredExecIds = new Set<string>()
  const reports: CollectedTestReport[] = []
  for (const record of records) {
    const persisted = structuredReports(record)
    if (persisted.length > 0) {
      structuredExecIds.add(record.id)
      reports.push(...persisted.map((report) => ({ ...report, at: record.started_at })))
    }
  }

  const calls = new Map<string, { command: string; at: string; execId: string }>()
  const results = new Map<string, { output: string; failed: boolean }>()
  const key = (execId: string, callId: string) => `${execId}\u0000${callId}`
  const stepsByExecId = new Map(records.map((record) => [record.id, record]))

  for (const event of events) {
    if (event.type !== 'engine_event') continue
    if (event.event.kind === 'tool_call') {
      const command = commandText(event.event.input)
      const name = event.event.name.toLowerCase()
      if (command && isRecordedCheck(command) && /bash|shell|powershell|terminal/.test(name)) {
        calls.set(key(event.exec_id, event.event.call_id), { command, at: event.ts, execId: event.exec_id })
      }
    } else if (event.event.kind === 'tool_result') {
      results.set(key(event.exec_id, event.event.call_id), {
        output: event.event.output,
        failed: event.event.is_error,
      })
    }
  }

  for (const [callKey, call] of calls) {
    if (structuredExecIds.has(call.execId)) continue
    const result = results.get(callKey)
    if (!result) continue
    const stepId = stepsByExecId.get(call.execId)?.step_id ?? ''
    reports.push(legacyReport(callKey, call.command, result.output, result.failed, stepId, call.at))
  }

  for (const record of records) {
    if (structuredExecIds.has(record.id)) continue
    const call = record.actions.find((action) => action.kind === 'tool_call' && action.tool_name === 'shell')
    const command = commandText(call?.input)
    if (!command || !isRecordedCheck(command)) continue
    const output = record.output ?? {}
    const stdout = typeof output.stdout === 'string' ? output.stdout : ''
    const stderr = typeof output.stderr === 'string' ? output.stderr : ''
    const result = record.actions.find((action) => action.kind === 'tool_result')?.result
    const text = [stdout, stderr].filter(Boolean).join('\n') || result || ''
    const failed = record.status === 'failed' || output.exit_code === 1
    reports.push(legacyReport(record.id, command, text, failed, record.step_id, record.started_at))
  }

  return reports.sort((a, b) => (a.at ?? '').localeCompare(b.at ?? ''))
}
