import { http, HttpResponse, type HttpHandler } from 'msw'
import type {
  Backlog,
  ItemFiles,
  Changes,
  Costs,
  Dashboard,
  EventsPage,
  Health,
  IntegrationRequest,
  Me,
  Member,
  Repo,
  RepoIntegration,
  RepoSettings,
  RunDetail,
  ServerInfo,
  ServerSettings,
  Trace,
  User,
  Workflow,
  WorkflowSummary,
  WorkItem,
  WorkItemDetail,
  AuditPage,
} from '@/api/types'
import auditJson from '../../../dev/fixtures/audit.json'
import backlogJson from '../../../dev/fixtures/backlog-jira.json'
import changesJson from '../../../dev/fixtures/changes-completed.json'
import costsJson from '../../../dev/fixtures/costs.json'
import dashboardJson from '../../../dev/fixtures/dashboard.json'
import eventsJson from '../../../dev/fixtures/events-completed.json'
import healthJson from '../../../dev/fixtures/health.json'
import meJson from '../../../dev/fixtures/me.json'
import membersJson from '../../../dev/fixtures/members.json'
import repoDashboardJson from '../../../dev/fixtures/repo-dashboard.json'
import reposJson from '../../../dev/fixtures/repos.json'
import runCompletedJson from '../../../dev/fixtures/run-completed.json'
import runGateJson from '../../../dev/fixtures/run-gate.json'
import serverJson from '../../../dev/fixtures/server.json'
import settingsRepoJson from '../../../dev/fixtures/settings-repo.json'
import settingsServerJson from '../../../dev/fixtures/settings-server.json'
import traceJson from '../../../dev/fixtures/trace-completed.json'
import usersJson from '../../../dev/fixtures/users.json'
import itemBuggyJson from '../../../dev/fixtures/work-item-buggy.json'
import itemCompletedJson from '../../../dev/fixtures/work-item-completed.json'
import itemNeedsAttentionJson from '../../../dev/fixtures/work-item-needs_attention.json'
import itemPendingJson from '../../../dev/fixtures/work-item-pending.json'
import itemStartedJson from '../../../dev/fixtures/work-item-started.json'
import itemStoppedJson from '../../../dev/fixtures/work-item-stopped.json'
import workItemsJson from '../../../dev/fixtures/work-items.json'
import workflowAutomatedJson from '../../../dev/fixtures/workflow-automated.json'
import workflowsJson from '../../../dev/fixtures/workflows.json'
import { stringify } from 'yaml'
import { readableDefinition } from '@/features/workflows/graph'
import sseSample from '../../../dev/fixtures/sse-sample.txt?raw'

/** The demo server's URL (app/dev/demo_server.py), which the fixtures came from. */
export const DEMO_URL = 'http://127.0.0.1:8765'

/** Real demo-server responses, typed. Clone before mutating (structuredClone). */
export const fixtures = {
  server: serverJson as ServerInfo,
  me: meJson as Me,
  health: healthJson as Health,
  repos: reposJson as Repo[],
  dashboard: dashboardJson as unknown as Dashboard,
  repoDashboard: repoDashboardJson as unknown as Dashboard,
  workItems: workItemsJson as unknown as WorkItem[],
  items: {
    pending: itemPendingJson as unknown as WorkItemDetail,
    started: itemStartedJson as unknown as WorkItemDetail,
    stopped: itemStoppedJson as unknown as WorkItemDetail,
    needs_attention: itemNeedsAttentionJson as unknown as WorkItemDetail,
    completed: itemCompletedJson as unknown as WorkItemDetail,
    buggy: itemBuggyJson as unknown as WorkItemDetail,
  },
  runCompleted: runCompletedJson as unknown as RunDetail,
  runGate: runGateJson as unknown as RunDetail,
  events: eventsJson as unknown as EventsPage,
  trace: traceJson as unknown as Trace,
  changes: changesJson as unknown as Changes,
  backlog: backlogJson as unknown as Backlog,
  workflows: workflowsJson as unknown as WorkflowSummary[],
  itemFiles: {
    branch: '017-csv-export',
    base: 'a1b2c3d4',
    source: 'worktree',
    files: [
      { path: 'assets/logo.png', old_path: null, status: 'A', added: null, removed: null },
      { path: 'src/export.py', old_path: null, status: 'M', added: 12, removed: 3 },
      { path: 'tests/test_export.py', old_path: null, status: 'A', added: 30, removed: 0 },
    ],
    totals: { files: 3, added: 42, removed: 3 },
  } as ItemFiles,
  workflowAutomated: workflowAutomatedJson as unknown as Workflow,
  settingsServer: settingsServerJson as ServerSettings,
  settingsRepo: settingsRepoJson as unknown as RepoSettings,
  members: membersJson as unknown as Member[],
  users: usersJson as unknown as User[],
  audit: auditJson as unknown as AuditPage,
  costs: costsJson as unknown as Costs,
  sseSample: sseSample as string,
}

const runs: Record<string, RunDetail> = {
  [fixtures.runCompleted.id]: fixtures.runCompleted,
  [fixtures.runGate.id]: fixtures.runGate,
}

function itemByKey(key: string): WorkItemDetail | WorkItem | undefined {
  return (
    Object.values(fixtures.items).find((i) => i.key === key) ?? fixtures.workItems.find((i) => i.key === key)
  )
}

const notFound = (what: string) => HttpResponse.json({ detail: `${what} not found` }, { status: 404 })

/**
 * Handlers serving the fixtures for a server at `base` (default: the demo URL). Read-only
 * routes answer with the fixture; actions answer with a plausible body. Override per test
 * with `server.use(...)`.
 */
export function createHandlers(base = DEMO_URL): HttpHandler[] {
  const u = (path: string) => `${base}${path}`
  const integrations: RepoIntegration[] = [
    {
      id: 'jira',
      kind: 'jira',
      name: 'Jira Cloud',
      config: {
        base_url: 'https://example.atlassian.net',
        project_key: 'BILLING',
        account_email: 'integrations@example.com',
        bug_issue_types: ['Bug'],
      },
      secret_env: 'COMPOSE_INTEGRATION_JIRA_API_TOKEN',
      complete: true,
    },
    {
      id: 'azure_devops',
      kind: 'azure_devops',
      name: 'Azure DevOps',
      config: { organization: 'example', project: 'Billing', bug_work_item_types: ['Bug'] },
      secret_env: 'COMPOSE_INTEGRATION_AZURE_DEVOPS_PAT',
      complete: true,
    },
    {
      id: 'github',
      kind: 'github',
      name: 'GitHub Issues',
      config: { owner: 'example', repo: 'billing', bug_labels: ['bug'] },
      secret_env: 'COMPOSE_INTEGRATION_GITHUB_TOKEN',
      complete: true,
    },
  ]
  return [
    http.get(u('/server'), () => HttpResponse.json(fixtures.server)),
    http.get(u('/me'), () => HttpResponse.json(fixtures.me)),
    http.get(u('/health'), () => HttpResponse.json(fixtures.health)),
    http.get(u('/users'), () => HttpResponse.json(fixtures.users)),
    http.get(u('/server/settings'), () => HttpResponse.json(fixtures.settingsServer)),
    http.put(u('/server/settings'), async ({ request }) => {
      const body = (await request.json()) as { capacity: number }
      return HttpResponse.json({ ...fixtures.settingsServer, capacity: body.capacity })
    }),
    http.get(u('/repos'), () => HttpResponse.json(fixtures.repos)),
    http.get(u('/repos/:repo'), ({ params }) => {
      const repo = fixtures.repos.find((r) => r.name === params.repo || r.id === params.repo)
      return repo ? HttpResponse.json(repo) : notFound(`Repo ${String(params.repo)}`)
    }),
    http.get(u('/dashboard'), () => HttpResponse.json(fixtures.dashboard)),
    http.get(u('/repos/:repo/dashboard'), ({ params }) =>
      params.repo === 'billing-engine-v2'
        ? HttpResponse.json(fixtures.repoDashboard)
        : HttpResponse.json({
            ...fixtures.dashboard,
            counts: Object.fromEntries(
              Object.entries(fixtures.dashboard.counts).map(([k, c]) => [
                k,
                {
                  total: c.total - fixtures.repoDashboard.counts[k as keyof Dashboard['counts']].total,
                  features: 0,
                  bugs: 0,
                },
              ]),
            ),
            attention: [],
          }),
    ),
    http.get(u('/repos/:repo/spend'), ({ params }) => {
      const spend = params.repo === 'billing-engine-v2'
        ? fixtures.repoDashboard.spend_usd
        : fixtures.dashboard.spend_usd - fixtures.repoDashboard.spend_usd
      return HttpResponse.json({
        spend_usd: spend,
        intention_foundation_usd: 0,
        work_items_usd: spend,
        other_usd: 0,
      })
    }),
    http.get(u('/repos/:repo/work-items'), ({ request }) => {
      const url = new URL(request.url)
      const status = url.searchParams.get('status')
      const type = url.searchParams.get('type')
      const q = url.searchParams.get('q')?.toLowerCase()
      return HttpResponse.json(
        fixtures.workItems.filter(
          (i) =>
            (!status || i.status === status) &&
            (!type || i.type === type) &&
            (!q || i.key.toLowerCase().includes(q) || i.title.toLowerCase().includes(q)),
        ),
      )
    }),
    http.get(u('/repos/:repo/work-items/:key'), ({ params }) => {
      const item = itemByKey(String(params.key))
      return item ? HttpResponse.json({ audit: [], ...item }) : notFound(`Work item ${String(params.key)}`)
    }),
    http.get(u('/repos/:repo/work-items/:key/change-assessment'), () => HttpResponse.json({
      version: 1,
      as_of: '2026-12-07T10:00:00Z',
      merge: {
        status: 'fast_forward',
        target_branch: 'main',
        target_sha: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
        feature_sha: 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
        trial: 'not_needed',
        conflicting_paths: [],
        uncommitted_changes: false,
        reason: null,
      },
      blast_radius: { status: 'unknown', reason: 'No deployable mapping configured' },
      production_disruption: { status: 'unknown', reason: 'No linked deployment and production telemetry' },
    })),
    http.post(u('/repos/:repo/work-items'), async ({ request }) => {
      const body = (await request.json()) as Partial<WorkItem>
      return HttpResponse.json({ ...fixtures.items.pending, ...body, key: 'CB-99', id: 'CB-99' }, { status: 201 })
    }),
    http.patch(u('/repos/:repo/work-items/:key'), async ({ params, request }) => {
      const item = itemByKey(String(params.key))
      if (!item) return notFound(`Work item ${String(params.key)}`)
      return HttpResponse.json({ ...item, ...((await request.json()) as object) })
    }),
    http.post(u('/repos/:repo/work-items/import'), async ({ request }) => {
      const body = (await request.json()) as { source_keys: string[] }
      const created = body.source_keys.map((k, i) => ({ ...fixtures.items.pending, key: `CB-${100 + i}`, id: `CB-${100 + i}`, source: 'jira', source_key: k }))
      return HttpResponse.json(created, { status: 201 })
    }),
    http.delete(u('/repos/:repo/work-items/:key'),() => HttpResponse.json({ deleted: true })),
    http.post(u('/repos/:repo/work-items/:key/:action'), ({ params }) => {
      const item = itemByKey(String(params.key))
      return item ? HttpResponse.json(item) : notFound(`Work item ${String(params.key)}`)
    }),
    http.get(u('/repos/:repo/backlog'), () => HttpResponse.json(fixtures.backlog)),
    http.get(u('/repos/:repo/backlog/imported'), () => HttpResponse.json([])),
    http.get(u('/repos/:repo/backlog/providers'), () =>
      HttpResponse.json(
        integrations
          .filter((integration) => integration.complete)
          .map(({ id, kind, name }) => ({ id, kind, name, complete: true as const })),
      ),
    ),
    http.get(u('/repos/:repo/work-items/:key/files'), () => HttpResponse.json(fixtures.itemFiles)),
    http.get(u('/repos/:repo/work-items/:key/files/content'), ({ request }) => {
      const path = new URL(request.url).searchParams.get('path') ?? ''
      return path === 'src/export.py'
        ? HttpResponse.json({ path, source: 'worktree', size: 42, binary: false, truncated: false, text: 'def export():\n    return "csv"\n' })
        : path === 'assets/logo.png'
          ? HttpResponse.json({ path, source: 'worktree', size: 2048, binary: true, truncated: false, text: null })
          : notFound(`No file ${path}`)
    }),
    http.get(u('/workflows'), () => HttpResponse.json(fixtures.workflows.filter((w) => w.source !== 'repo'))),
    http.get(u('/workflows/:id'), ({ params }) =>
      params.id === 'automated'
        ? HttpResponse.json({
            ...fixtures.workflowAutomated,
            yaml: stringify(readableDefinition(fixtures.workflowAutomated.definition), { lineWidth: 100 }),
            revision: 'fixture-r1',
          })
        : notFound(`Workflow ${String(params.id)}`),
    ),
    http.get(u('/repos/:repo/workflows'), () => HttpResponse.json(fixtures.workflows)),
    http.get(u('/repos/:repo/workflows/:id'), ({ params }) =>
      params.id === 'automated'
        ? HttpResponse.json(fixtures.workflowAutomated)
        : notFound(`Workflow ${String(params.id)}`),
    ),
    http.get(u('/repos/:repo/settings'), () => HttpResponse.json(fixtures.settingsRepo)),
    http.put(u('/repos/:repo/settings'), async ({ request }) =>
      HttpResponse.json({ ...fixtures.settingsRepo, ...((await request.json()) as object) }),
    ),
    http.get(u('/repos/:repo/integrations'), () => HttpResponse.json(integrations)),
    http.post(u('/repos/:repo/integrations'), async ({ request }) => {
      const body = (await request.json()) as IntegrationRequest
      const id = `integration-${integrations.length + 1}`
      integrations.push({ ...body, id, complete: true } as RepoIntegration)
      return HttpResponse.json({ id }, { status: 201 })
    }),
    http.put(u('/repos/:repo/integrations/:id'), async ({ request, params }) => {
      const id = String(params.id)
      const body = (await request.json()) as IntegrationRequest
      const index = integrations.findIndex((integration) => integration.id === id)
      if (index < 0) return notFound(`Integration ${id}`)
      integrations[index] = { ...body, id, complete: true } as RepoIntegration
      return HttpResponse.json(integrations[index])
    }),
    http.delete(u('/repos/:repo/integrations/:id'), ({ params }) => {
      const id = String(params.id)
      const index = integrations.findIndex((integration) => integration.id === id)
      if (index >= 0) integrations.splice(index, 1)
      return new HttpResponse(null, { status: 204 })
    }),
    http.post(u('/repos/:repo/integrations/:id/test'), () => HttpResponse.json({ ok: true })),
    http.get(u('/repos/:repo/members'), () => HttpResponse.json(fixtures.members)),
    // the path names a signed-in user's id or an email; the body is {role}
    http.put(u('/repos/:repo/members/:who'), async ({ request, params }) => {
      const who = String(params.who)
      const { role } = (await request.json()) as { role: Member['role'] }
      const found = fixtures.members.find((m) => m.user_id === who || m.email === who)
      const byEmail = who.includes('@')
      return HttpResponse.json(
        found
          ? { ...found, role }
          : { user_id: byEmail ? null : who, email: byEmail ? who : null, name: null, role, pending: byEmail },
      )
    }),
    http.delete(u('/repos/:repo/members/:who'), ({ params }) => HttpResponse.json({ removed: params.who })),
    http.get(u('/runs/:run'), ({ params }) => {
      const run = runs[String(params.run)]
      return run ? HttpResponse.json(run) : notFound(`Run ${String(params.run)}`)
    }),
    http.get(u('/runs/:run/events'), ({ request }) => {
      const url = new URL(request.url)
      if (url.searchParams.get('stream') === 'true') {
        return new HttpResponse(fixtures.sseSample + '\n', { headers: { 'Content-Type': 'text/event-stream' } })
      }
      const after = Number(url.searchParams.get('after') ?? 0)
      const limit = Number(url.searchParams.get('limit') ?? 500)
      const events = fixtures.events.events.filter((e) => e.seq > after).slice(0, limit)
      return HttpResponse.json({
        run_id: fixtures.events.run_id,
        events,
        next: events.length ? events[events.length - 1].seq : after,
      })
    }),
    http.get(u('/runs/:run/trace'), () => HttpResponse.json(fixtures.trace)),
    http.get(u('/runs/:run/changes'), () => HttpResponse.json(fixtures.changes)),
    http.get(u('/audit'), ({ request }) => {
      const url = new URL(request.url)
      if (url.searchParams.get('format') === 'csv') {
        const rows = fixtures.audit.entries.map((e) =>
          [e.id, e.ts, e.actor_id, e.actor_name, e.action, e.repo_id ?? '', e.work_item_id ?? '', e.run_id ?? '', e.result, JSON.stringify(e.detail).replace(/"/g, '""')]
            .map((c) => `"${c}"`)
            .join(','),
        )
        const csv = ['id,ts,actor_id,actor_name,action,repo_id,work_item_id,run_id,result,detail', ...rows].join('\n') + '\n'
        return new HttpResponse(csv, { headers: { 'Content-Type': 'text/csv' } })
      }
      return HttpResponse.json(url.searchParams.get('before') ? { entries: [], next: null } : fixtures.audit)
    }),
    http.get(u('/costs'), () => HttpResponse.json(fixtures.costs)),
  ]
}

export const handlers = createHandlers()
