import type { RunEvent, StepRecord } from '@/api/types'

export type TestCaseStatus = 'passed' | 'failed' | 'skipped'

export const TEST_GROUPS = {
  unit: 'Unit tests',
  integration: 'Integration',
  e2e: 'E2E tests',
  security_lint: 'Security / Lint',
} as const

export type TestGroup = keyof typeof TEST_GROUPS

export interface ExecutedTestCase {
  name: string
  status: TestCaseStatus
}

export interface TestInvocation {
  id: string
  command: string
  output: string
  status: 'passed' | 'failed' | 'unknown'
  group: TestGroup
  cases: ExecutedTestCase[]
  summary: string | null
  at: string | null
}

const TEST_COMMAND =
  /\b(?:pytest|unittest|vitest|jest|mocha|playwright|cypress|tox|nosetests?|go\s+test|cargo\s+test|dotnet\s+test|mvn\s+test|gradle\s+test|npm\s+(?:run\s+)?test|pnpm\s+(?:run\s+)?test|yarn\s+(?:run\s+)?test|bun\s+(?:run\s+)?test|make\s+test)\b|\btest[\w.-]*\.py\b/i
const SECURITY_LINT_COMMAND =
  /\b(?:eslint|stylelint|ruff|flake8|mypy|pyright|bandit|semgrep|trivy|gosec|golangci-lint|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?lint|(?:npm|pnpm|yarn)\s+audit|cargo\s+audit)\b/i

function commandText(value: unknown): string | null {
  if (typeof value === 'string') return value
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const input = value as Record<string, unknown>
  for (const key of ['command', 'cmd', 'script']) {
    if (typeof input[key] === 'string') return input[key] as string
  }
  return null
}

function isTestCommand(command: string): boolean {
  return TEST_COMMAND.test(command)
}

function isSecurityLintCommand(command: string): boolean {
  return SECURITY_LINT_COMMAND.test(command)
}

function isRecordedCheck(command: string): boolean {
  return isTestCommand(command) || isSecurityLintCommand(command)
}

function testGroup(command: string, output: string, stepId = ''): TestGroup {
  const source = `${stepId}\n${command}\n${output}`
  if (isSecurityLintCommand(command) || /\b(?:security|lint)\b/i.test(command)) return 'security_lint'
  if (/\b(?:playwright|cypress|e2e|end[-_. ]?to[-_. ]?end)\b/i.test(source)) return 'e2e'
  if (/\bintegration\b/i.test(source)) return 'integration'
  return 'unit'
}

function caseStatus(value: string): TestCaseStatus | null {
  const state = value.toLowerCase()
  if (['ok', 'passed', 'pass', 'xpass'].includes(state)) return 'passed'
  if (['fail', 'failed', 'error'].includes(state)) return 'failed'
  if (['skip', 'skipped', 'ignored', 'xfail', 'xfailed'].includes(state)) return 'skipped'
  return null
}

export function parseTestCases(output: string): ExecutedTestCase[] {
  const cases: ExecutedTestCase[] = []
  for (const line of output.split(/\r?\n/)) {
    const unittest = /^\s*(.+?)\s+\(([^)]+)\)\s+\.\.\.\s+(ok|FAIL|ERROR|skipped)\b/i.exec(line)
    const pytest = /^\s*(.+?::\S+)\s+(PASSED|FAILED|SKIPPED|XFAIL|XPASS|ERROR)\b/i.exec(line)
      ?? /^\s*FAILED\s+(.+?::\S+)(?:\s+-|$)/i.exec(line)
    const go = /^\s*---\s+(PASS|FAIL|SKIP):\s+(\S+)/i.exec(line)
    const cargo = /^\s*test\s+(.+?)\s+\.\.\.\s+(ok|FAILED|ignored)\b/i.exec(line)
    const javascript = /^\s*(✓|✔|✗|×)\s+(.+?)(?:\s+\(\d+(?:\.\d+)?\s*(?:ms|s)\))?\s*$/u.exec(line)

    if (unittest) {
      const status = caseStatus(unittest[3])
      if (status) cases.push({ name: `${unittest[1]} (${unittest[2]})`, status })
    } else if (pytest) {
      const status = caseStatus(pytest[2] ?? 'failed')
      if (status) cases.push({ name: pytest[1], status })
    } else if (go) {
      const status = caseStatus(go[1])
      if (status) cases.push({ name: go[2], status })
    } else if (cargo) {
      const status = caseStatus(cargo[2])
      if (status) cases.push({ name: cargo[1], status })
    } else if (javascript) {
      cases.push({ name: javascript[2], status: ['✗', '×'].includes(javascript[1]) ? 'failed' : 'passed' })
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

function invocation(
  id: string,
  command: string,
  output: string,
  failed: boolean,
  at: string | null,
  group: TestGroup,
  isCheck: boolean,
): TestInvocation {
  const cases = parseTestCases(output)
  return {
    id,
    command,
    output,
    cases,
    group,
    status: failed || cases.some((test) => test.status === 'failed')
      ? 'failed'
      : cases.length || isCheck ? 'passed' : 'unknown',
    summary: outputSummary(output),
    at,
  }
}

/** Only includes test commands and their recorded results, never unrelated run activity. */
export function collectExecutedTests(events: RunEvent[], records: StepRecord[]): TestInvocation[] {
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

  const fromEvents = [...calls.entries()].flatMap(([callKey, call]) => {
    const result = results.get(callKey)
    const stepId = stepsByExecId.get(call.execId)?.step_id ?? ''
    return result
      ? [invocation(
          callKey,
          call.command,
          result.output,
          result.failed,
          call.at,
          testGroup(call.command, result.output, stepId),
          isSecurityLintCommand(call.command),
        )]
      : []
  })
  const fromSteps = records.flatMap((record) => {
    const call = record.actions.find((action) => action.kind === 'tool_call' && action.tool_name === 'shell')
    const command = commandText(call?.input)
    if (!command || !isRecordedCheck(command)) return []
    const output = record.output ?? {}
    const stdout = typeof output.stdout === 'string' ? output.stdout : ''
    const stderr = typeof output.stderr === 'string' ? output.stderr : ''
    const result = record.actions.find((action) => action.kind === 'tool_result')?.result
    const text = [stdout, stderr].filter(Boolean).join('\n') || result || ''
    return [
      invocation(
        record.id,
        command,
        text,
        record.status === 'failed',
        record.started_at,
        testGroup(command, text, record.step_id),
        isSecurityLintCommand(command),
      ),
    ]
  })

  return [...fromEvents, ...fromSteps].sort((a, b) => {
    if (!a.at) return 1
    if (!b.at) return -1
    return a.at.localeCompare(b.at)
  })
}
