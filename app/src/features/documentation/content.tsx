import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useActiveServer } from '@/api/ServersProvider'

export interface DocumentationTopic {
  id: string
  category: string
  title: string
  summary: string
  content: ReactNode
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-base font-semibold">{title}</h3>
      <div className="flex flex-col gap-3 text-sm leading-relaxed text-muted">{children}</div>
    </section>
  )
}

function Steps({ children }: { children: ReactNode }) {
  return <ol className="list-decimal space-y-2 pl-5 marker:font-mono marker:text-muted">{children}</ol>
}

function Bullets({ children }: { children: ReactNode }) {
  return <ul className="list-disc space-y-2 pl-5 marker:text-muted">{children}</ul>
}

function Note({ title, children }: { title: string; children: ReactNode }) {
  return (
    <aside role="note" className="rounded-sm border border-line bg-paper p-4">
      <h4 className="mb-1 font-mono text-xs font-semibold tracking-wider text-ink uppercase">{title}</h4>
      <div className="text-sm leading-relaxed text-muted">{children}</div>
    </aside>
  )
}

function Table({ label, head, rows }: { label: string; head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="overflow-x-auto">
      <table aria-label={label} className="w-full border-collapse text-left">
        <thead>
          <tr className="border-b border-line-strong">
            {head.map((cell) => (
              <th key={cell} scope="col" className="py-2 pr-4 font-semibold text-ink">{cell}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-b border-line align-top last:border-0">
              {row.map((cell, column) => (
                <td key={column} className="py-2 pr-4">{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Command({ children }: { children: string }) {
  return (
    <pre className="overflow-x-auto rounded-sm border border-line bg-paper p-3 font-mono text-xs text-ink">
      <code>{children}</code>
    </pre>
  )
}

const linkClass = 'font-semibold text-ink underline underline-offset-2'

function TopicLink({ id, children }: { id: string; children: ReactNode }) {
  return <Link to={`/documentation?section=${id}`} className={linkClass}>{children}</Link>
}

function ApiReferenceLinks() {
  const active = useActiveServer()
  if (!active) return <p>Connect to a server to open its API reference.</p>

  return (
    <Bullets>
      <li>
        <a className={linkClass} href={active.api.url('/docs')} target="_blank" rel="noreferrer">
          Interactive API docs
        </a>
      </li>
      <li>
        <a
          className={linkClass}
          href={active.api.url('/openapi.json')}
          target="_blank"
          rel="noreferrer"
        >
          OpenAPI specification (JSON)
        </a>
      </li>
    </Bullets>
  )
}

export const DOC_TOPICS: DocumentationTopic[] = [
  {
    id: 'overview',
    category: 'First steps',
    title: 'Getting started',
    summary: 'Understand the app’s basic workflow and where to begin.',
    content: (
      <>
        <Section title="Quickstart: your first work item">
          <p>
            You need a Stedra server URL and access to a project. Use the desktop app or a
            browser window at least 768 px wide: creating work is not available in the phone
            layout. You can work in an existing project as a Member; only an Admin can register
            a new project.
          </p>
          <Steps>
            <li>
              Open Connect if the app has no server, add your server URL, and sign in if prompted.
              Choose Open on the server you want to use. See <TopicLink id="connect">Connect to a server</TopicLink> for
              the sign-in and server-switching details.
            </li>
            <li>
              On Projects, open an existing project. If there are none, ask an Admin to register
              a                             repository with New project, start Intention & Foundation, and finish setup
              before continuing. See <TopicLink id="projects">Projects</TopicLink>.
            </li>
            <li>
              On the project dashboard, choose New / Import, then the Create tab. If you are
              looking at someone else's project, confirm the project name in the header first.
            </li>
            <li>
              Choose Feature or Bug. Describe your idea in the chat and answer a few focused
              questions. Review and confirm the proposed title and specification. Leave the project workflow and
              Coding Agent defaults unless you need a specific one. See{' '}
              <TopicLink id="work-items">Create or import work</TopicLink> for the other choices.
            </li>
            <li>
              Choose Add and start to open the new item's run. If starting is blocked
              because a required test command is missing, ask a Superuser to set one before
              running. Add only leaves it Pending outside the queue; you can start it later
              from the dashboard or item page.
            </li>
            <li>
              On the item page, follow the stepper, live log, and changed files. You can leave
              and return using the item key or title in the dashboard queue. See{' '}
              <TopicLink id="runs-gates">Follow runs and answer gates</TopicLink>.
            </li>
            <li>
              If the workflow requests a decision, read its request and changes, then use an
              available response; approval needs the appropriate role. A run may never present
              a gate. Review the item's Activity or <TopicLink id="audit">Audit</TopicLink> to
              see what happened.
            </li>
          </Steps>
        </Section>
        <Section title="What Stedra does">
          <p>
            Stedra is a desktop and web app for tracking software work on one or more
            Stedra servers. Use it to organize projects, create work items, follow their runs,
            review approval gates, and inspect the activity that was recorded.
          </p>
          <p>
            A server contains projects. Each project has a work queue, configuration, and a
            foundation that guides feature and bug work. Your active server and selected project
            appear in the app header.
          </p>
        </Section>
        <Section title="What happens to a change">
          <Steps>
            <li>You describe a feature or bug.</li>
            <li>The coding agent turns it into a specification, then a plan and tasks. The workflow can pause for you to review.</li>
            <li>It writes the code and tests on a separate Git branch, in its own folder, so your files stay as they are.</li>
            <li>The result is checked against the specification, plan and tasks.</li>
            <li>You get the specification, the code, its tests and a record of each step. See <TopicLink id="review-merge">Review and merge results</TopicLink>.</li>
          </Steps>
          <p>
            Stedra does not replace code review, CI or release approval. Your team still decides
            what ships.
          </p>
        </Section>
        <Section title="From project setup to completed work">
          <Steps>
            <li>Register a repository and use Intention &amp; Foundation to shape its project documents.</li>
            <li>Continue with backlog sync and project setup when ready.</li>
            <li>Create or import work, then choose when and how it should run.</li>
            <li>Follow run history, respond to requested decisions, and inspect the audit trail.</li>
          </Steps>
        </Section>
        <Note title="Find your way around">
          On desktop, use the server and project switchers in the header. Needs your attention, Documentation and
          Audit are in the main menu; Workflows and settings are under Manage. On narrower desktop
          windows, Documentation, Audit and Manage move into More. The date range appears on the
          Projects and dashboard screens it filters. The
          mobile Menu lists Audit, Documentation, and Settings. Workflows are left out on mobile
          because the workflow viewer needs a wider screen.
        </Note>
      </>
    ),
  },
  {
    id: 'connect',
    category: 'First steps',
    title: 'Connect to a server',
    summary: 'Add a Stedra server, sign in, and choose where to work.',
    content: (
      <>
        <Section title="Add a server">
          <Steps>
            <li>Open the server switcher and choose Add server. With no saved servers, Connect opens automatically.</li>
            <li>Enter the Stedra server's address in Server URL and choose Connect. The app checks the server before adding it; an error under the field means the URL or server needs attention.</li>
            <li>Find the new server in the Servers list. If it says Sign-in on, choose Sign in and finish the browser sign-in. If it says Sign-in off, no account is needed.</li>
            <li>Choose Open on that server. The Projects screen now shows repositories from that server, not from other saved servers.</li>
          </Steps>
        </Section>
        <Section title="No server yet?">
          <p>
            If your team runs a Stedra server, ask for its address. To run one on your own
            machine, <code>sted serve</code> starts it; leave it running and add{' '}
            <code>http://127.0.0.1:8765</code> in Server URL.
          </p>
          <p>
            To look around with sample projects first, run the demo server from a downloaded copy
            of Stedra. It uses a scripted agent, so you need no agent account and nothing is
            charged. The agent&apos;s work, costs and backlog issues are made up.
          </p>
          <Command>uv run python app/dev/demo_server.py</Command>
          <p>
            It prints the address to add when it is ready. Press Ctrl+C to stop it; it deletes
            its sample projects and never touches yours.
          </p>
        </Section>
        <Section title="Switch, rename, or remove a server">
          <p>
            Choose Manage servers from the server switcher to return to Connect. Each row shows
            the server URL, version, sign-in setting, connection state, and whether it is Active.
            Open switches the active server; Sign out ends that server's session without removing
            its saved entry. Rename changes only the name displayed in this app. Remove forgets
            the saved server and its sign-in here; it does not delete projects on the server.
          </p>
          <p>
            The desktop app encrypts saved tokens in its data folder. In a browser, the server
            list is kept in local storage and sign-in tokens are kept for the tab session. Sign-in
            is separate for each server, so switching to another one may require signing in again.
          </p>
        </Section>
        <Note title="If a server needs sign-in">
          If your session expires, the app shows a sign-in prompt. Sign in again to continue; your
          current page is retained where possible. If Connect cannot reach the server, confirm
          the address and ask your administrator whether the server is running; browser connections
          also require the server to allow the app's origin.
        </Note>
        <p>Once connected, <TopicLink id="projects">open a project</TopicLink> to see its work.</p>
      </>
    ),
  },
  {
    id: 'projects',
    category: 'Project setup',
    title: 'Projects',
    summary: 'Register repositories and open their project dashboards.',
    content: (
      <>
        <Section title="Open an existing project">
          <p>
            Projects shows repositories registered with the active server. Select a project name
            or Open to reach its dashboard. If a project is missing, check the server switcher
            first: the project list belongs to the selected server.
          </p>
          <p>
            The All projects overview summarizes projects, work needing action, running and
            completed items, and test failures for the selected date range. Its Features/Bugs
            heatmap counts work items created, not Git commits: daily squares up to 14 days,
            weekly totals through 84 days, then up to seven longer periods. Project cards have
            their own For you rows with Show me and the next available action, plus project spend.
            Use the header date range to change time-based summaries without switching projects.
          </p>
        </Section>
        <Section title="Register a project">
          <Steps>
            <li>On Projects, choose New project. Registering a repository requires the Admin role; other members can use projects that already exist.</li>
            <li>Enter Project Name. Choose Existing path for a Git repository already on the server, or Git URL to have the server clone it. A path on your laptop is not a path on the server.</li>
            <li>Optionally enter Stack Tags and Project Description. These are stored on this device only. Choose Create project to register the repository.</li>
            <li>Start a shared Intention &amp; Foundation session with the project's intention. Choose a document preset as guidance, then discuss the project and inspect documents as the agent updates them.</li>
            <li>Continue with backlog sync and project setup before starting feature or bug work. Grill sessions do not merge or publish documents automatically.</li>
          </Steps>
        </Section>
        <Note title="Repository paths">
          An existing path is on the server machine, not on your own computer. If the repository
          is not already available there, use a Git URL.
        </Note>
        <p>For the document review and merge, see <TopicLink id="foundation">Intention &amp; Foundation</TopicLink>.</p>
      </>
    ),
  },
  {
    id: 'foundation',
    category: 'Project setup',
    title: 'Intention & Foundation',
    summary: 'Create or update the project guidance used by future work.',
    content: (
      <>
        <Section title="Create the Intention & Foundation">
          <p>
            Intention &amp; Foundation is a shared, resumable coding-agent SDK conversation
            for the project, not a workflow run or a private thread. Start with the project's
            intention and choose Lean, Minimum, Shipped defaults, or All as document guidance.
            The preset is a reference rather than a checklist: the agent decides which documents
            are useful and updates them as the conversation progresses. You can attach files as
            read-only context.
          </p>
          <p>
            The agent uses the server&apos;s configured coding agent, runs in an isolated
            session worktree, and writes relevant `.intention/` documents incrementally. The
            conversation and document preview appear side by side on desktop and web. Starting
            a new session archives the previous idle session; documents are not automatically
            merged or published.
          </p>
        </Section>
        <Section title="Review or update Intention & Foundation">
          <p>
            Choose Intention &amp; Foundation on the project dashboard to open the active session and
            its document panel. Documents are previewed from the session worktree while a Grill
            is active and from the project repository otherwise. A new session starts a separate
            isolated worktree; it does not overwrite documents from an earlier session.
          </p>
        </Section>
        <Note title="Document presets">
          Lean, Minimum, Shipped defaults, and All list included and omitted document paths in
          the screen. They guide the conversation only; selecting another preset does not remove
          existing documents. See <TopicLink id="foundation">the Intention &amp; Foundation guide</TopicLink>
          for the exact paths.
        </Note>
      </>
    ),
  },
  {
    id: 'coding-agents',
    category: 'Project setup',
    title: 'Coding agents',
    summary: 'Sign an agent in on the server and choose which one does the work.',
    content: (
      <>
        <Section title="Sign in where the work runs">
          <p>
            Agents run on the Stedra server, so install and sign in to them there, not on the
            computer you use the app from. If you don&apos;t manage the server, ask its
            administrator to enable the agent you want.
          </p>
          <Table
            label="Supported coding agents"
            head={['Coding agent', 'Choose as', 'Sign in with', 'Or set']}
            rows={[
              ['Claude Code', <code>claude</code>, <code>claude auth login</code>, <code>ANTHROPIC_API_KEY</code>],
              ['GitHub Copilot', <code>copilot</code>, <code>copilot login</code>, <code>COPILOT_GITHUB_TOKEN</code>],
              ['Cursor', <code>cursor</code>, <code>cursor-agent login</code>, <code>CURSOR_API_KEY</code>],
              ['OpenAI Codex', <code>codex</code>, <code>codex login</code>, <code>CODEX_API_KEY</code>],
              ['Google Antigravity', <code>antigravity</code>, <code>agy login</code>, <code>GEMINI_API_KEY</code>],
            ]}
          />
          <p>
            Signing in to GitHub in a browser or editor does not sign in the Copilot CLI. Using
            Antigravity with a Gemini API key also needs{' '}
            <code>engines.antigravity.model_provider: gemini</code> in the server configuration.
            Keep tokens and keys out of workflow YAML and Git.
          </p>
        </Section>
        <Section title="Choose the agent">
          <Steps>
            <li>For a project, open Manage → Project settings, set Default engine and save. Work items set to auto use it.</li>
            <li>For one work item, pick a different agent in its Coding Agent field.</li>
            <li>A workflow or a single step can name its own engine and model, which overrides both.</li>
          </Steps>
          <p>
            With no choice made, auto uses the first ready agent: Claude Code, GitHub Copilot,
            Cursor, OpenAI Codex, then Google Antigravity.
          </p>
        </Section>
        <Note title="Drafting chat">
          All five agents can run workflows. The chat that drafts a new work item needs Claude
          Code or GitHub Copilot as the server&apos;s default engine; a project default alone does
          not enable it. Without it, use Edit and write the title and specification yourself.
        </Note>
      </>
    ),
  },
  {
    id: 'dashboard',
    category: 'Project dashboard',
    title: 'Dashboard and queue',
    summary: 'Find work that needs action and filter the project queue.',
    content: (
      <>
        <Section title="Find and filter work">
          <p>
            Open a project to see its queue. Each status tab is an independent toggle; All
            selects all statuses. Completed and Archived are off initially, so a finished item
            may be hidden until you enable its status. Search by key or title, choose Features or
            Bugs, and turn on Action needed to show items that need your role's attention. Its
            count excludes manual items you have not started yet and waiting-on-others items.
            Combine filters as needed; use Clear filters if nothing matches.
          </p>
          <p>
            The date range in the header changes time-based activity and spend, not the active
            project.             Expand the spend summary to see how much came from Intention &amp; Foundation,
            work items, and other activity. A project with no work items shows
            New / Import on desktop.
          </p>
        </Section>
        <Section title="Open an item and choose an action">
          <Steps>
            <li>Select the item key or title to see its run, files, and Activity.</li>
            <li>Use the row's available action for its current state: Start for a Pending item, Pause during a run, or Review Plan/Answer when a decision is needed. Retry, Resume, and Relaunch appear only when applicable. For a blocked item, use More actions → Mark Completed to close it manually with a reason; the verification report is preserved.</li>
            <li>Archive a Pending, Queued, or Stopped item to clear it from the usual queue without deleting its record; enable Archived to find and unarchive it later.</li>
          </Steps>
          <p>
            Show me on a project's For you row and Guide me on an eligible dashboard row point
            out the next step without taking it for you. These row tours are not on mobile.
            For creating a new item, see <TopicLink id="work-items">Create or import work</TopicLink>.
          </p>
        </Section>
        <Section title="Get notified when work needs you">
          <p>
            Needs your attention in the header lists work that needs you. The desktop app sends an operating
            system notification when new actionable work appears while its window is not focused;
            while it is focused, it shows an in-app toast instead. Existing items are not announced
            at startup or when you switch servers. The web app keeps the Needs your attention list but does not
            send operating system notifications.
          </p>
          <p>
            Open Needs your attention to begin with the first actionable item; use Next item to continue.
            The tour highlights controls and explains the action, but it never approves, starts,
            or changes work on your behalf.
          </p>
          <Note title="Operating system settings">
            Your operating system's notification settings can suppress desktop alerts. Needs your attention
            remains available in the app either way.
          </Note>
        </Section>
        <Note title="Keep context">
          Use the project switcher to move between repositories. Use the date range control to
          focus the dashboard on a period without changing the selected project.
        </Note>
      </>
    ),
  },
  {
    id: 'work-items',
    category: 'Work items and runs',
    title: 'Create or import work',
    summary: 'Create a feature or bug, or bring backlog issues into the queue.',
    content: (
      <>
        <Section title="Create a feature or bug">
          <Steps>
            <li>From a project dashboard, choose New / Import and select Create.</li>
            <li>Choose Feature or Bug and start with a rough idea in the chat. The assistant asks focused questions and proposes a title and specification. For features it covers the goal and acceptance criteria; for bugs it covers actual versus expected behavior and reproduction context. Unknowns stay explicit. This draft is lost when you leave the page.</li>
            <li>Review the proposed title and specification, then choose Confirm title and specification. Continuing the chat or switching type requires a new confirmation.</li>
            <li>Check Workflow. It follows the project's default for that item type unless you choose another. Execution parameters include Coding Agent (auto uses the project default), Priority, and any switches declared by the workflow.</li>
            <li>Choose Add only to save a Pending item outside the queue, or Add and start to try starting now and open the item page. A start error leaves the item created and shows why it did not run.</li>
          </Steps>
          <p>
            Prefer to write it yourself, or the chat is not available? Switch to Edit for a plain
            title and specification form. See <TopicLink id="coding-agents">Coding agents</TopicLink>.
          </p>
        </Section>
        <Section title="After creation">
          <p>
            Queued items wait for a run slot and are scheduled by priority, then age. On a
            queued item, Remove from Queue returns it to Pending; Start on a Pending item tries
            to run it. Before the first run, Edit can change its details or Delete can remove
            it. Once a run exists, inspect its pipeline and any Run history rather than editing
            its original specification. See <TopicLink id="runs-gates">Follow runs and answer gates</TopicLink>.
          </p>
        </Section>
        <Section title="Import backlog issues">
          <Steps>
            <li>A project Superuser adds each project-owned connection in Project settings → Integrations. The Stedra server prefers an authenticated GitHub `gh`, Atlassian `acli`, or Azure `az` CLI session on its own host, then falls back to `secret_env`. That field contains only the server environment-variable name, beginning `STEDRA_INTEGRATION_`, never the secret value. A desktop CLI login is not forwarded to a remote server. Jira account email is needed only for API-token fallback.</li>
            <li>Choose New / Import, then Import from upstream. Pick a complete project connection; separate connections to the same provider remain distinct.</li>
            <li>Search by source key or title and tick the issues to import; changing the selected connection clears the selection.</li>
            <li>Set Start mode to Manual to wait for a person to start each imported item, or Start automatically when capacity frees up to schedule by priority and age. Choose Import Selected to Queue.</li>
            <li>Return to the project dashboard to find the imported items. Their source keys and import actions are recorded on the item and in Activity.</li>
          </Steps>
        </Section>
        <Note title="Before starting a bug">
          Some workflows run the project's test command. If one is required but missing, a
          Superuser must add it in Project settings before the run can start.
        </Note>
        <Note title="Backlog connection status">
          Only complete project connections are available for import. A provider connection is
          complete when its CLI is installed on the server or its configured secret is available;
          Test connection verifies login and access. Incomplete connections remain in Project
          settings → Integrations, where a Superuser can correct provider settings or the
          environment-variable reference. Existing `STEDRA_INTEGRATION_` references are not
          migrated and are rejected; update the connection's `secret_env` name and the matching
          server environment variable manually. The settings UI never displays credential values. Jira
          supports an optional bounded JQL condition, Azure DevOps an optional
          project-scoped WIQL condition, and GitHub can include open (default), closed or all
          issue states. Jira Cloud, Azure DevOps and GitHub Issues are read-only adapters limited to
          `*.atlassian.net`, `dev.azure.com` or `*.visualstudio.com`, and `api.github.com`,
          respectively; they return at most 500 issues and exclude GitHub pull requests. Webhook
          URLs must use HTTPS to public addresses, redirects are not followed, and responses are
          limited to 5 MiB and 500 issues.
        </Note>
        <Note title="Reconfiguring older backlog hooks">
          The global `server.backlog_hooks` setting is retired and prevents the server from
          starting. Remove it from server configuration, then recreate each hook as a project
          connection in Project settings → Integrations. If `secret_env` is configured, the
          environment must contain its value and the name must start with
          `STEDRA_INTEGRATION_`. Jira, Azure DevOps and GitHub can use authenticated provider
          CLIs on the Stedra server instead; webhook authentication remains optional.
        </Note>
      </>
    ),
  },
  {
    id: 'runs-gates',
    category: 'Work items and runs',
    title: 'Follow runs and answer gates',
    summary: 'Track a run, review its changes, and respond when it pauses.',
    content: (
      <>
        <Section title="Track a run’s progress">
          <p>
            Open a work item by key or title. The header shows its status, branch, cost, and
            available actions. Pipeline groups workflow steps by stage; select a step to inspect
            its log and changes. The log updates during a live run; Pause stream stops only the
            displayed stream, not the run itself. Changed files and Activity sit below the
            run details. A work item with a branch shows current Git integration evidence.
            With sample data on,
            completed items may also show a placeholder test matrix.
          </p>
          <p>
            Pause requests a stop at the end of the current step. Resume continues a
            person-paused item; Retry or Relaunch starts another run when offered. Abort
            requires a reason. If a run fails or is blocked, read its reason callout before
            retrying; the action shown depends on its state and your role.
          </p>
        </Section>
        <Section title="Compare retries">
          <p>
            Run history appears after an item has multiple runs. Choose Run 1, Run 2, and so
            on to inspect each run's own pipeline, log, changes, and verification result
            where available; the newest run is selected initially. Older runs are for
            inspection. Switch to the latest run to review a current gate or take a run
            action. A completed execution is not necessarily a verified result: check the
            verification badge or failure reason.
          </p>
        </Section>
        <Section title="Review a decision request">
          <Steps>
            <li>Open an item marked Needs your decision and switch to its latest run if you were viewing an earlier one.</li>
            <li>Read the gate request, proposed resolutions, and the step's changed files or QA diff. Check what the workflow says will happen on rejection.</li>
            <li>Use the offered approval or rejection action; labels depend on the gate, such as Approve &amp; Plan and Reject (Abort). The optional Clarification override or abort reason is recorded in the audit trail.</li>
            <li>If an action is disabled, focus or hover it for the role requirement. A Tech lead or Superuser can make approval decisions; do not assume every workflow has a gate.</li>
          </Steps>
          <p>
            At a skills gate, review each proposed skill's purpose and source, then check only
            the ones you want. Select all and Clear all are available; Approve install requires
            at least one selection and installs only the checked skills. Skip installation
            continues without installing. The dashboard opens this full review for skills gates.
          </p>
        </Section>
        <Section title="Continue when a run needs Foundation input">
          <p>
            Intention &amp; Foundation conversations are separate from work-item runs. Use the
            project navigation to open the Grill; its turn status does not change a work item's
            run state.
          </p>
        </Section>
        <Note title="Mobile review">
          On a phone, the run page uses a vertical timeline and keeps gate decisions in a sticky
          action area. The detailed step log and authoring controls are intended for a wider
          screen. See <TopicLink id="mobile">Using Stedra on mobile</TopicLink>.
        </Note>
      </>
    ),
  },
  {
    id: 'review-merge',
    category: 'Work items and runs',
    title: 'Review and merge results',
    summary: 'Judge a review, fix failed checks, and find your finished changes.',
    content: (
      <>
        <Section title="Answer a review">
          <p>
            A run at a review waits until someone decides, however long that takes. Before you
            approve, ask: Is this what I meant? Is anything missing? Is it doing more than I
            asked? A wrong turn is cheapest to fix at the specification, before any code is
            written.
          </p>
          <p>
            See <TopicLink id="runs-gates">Follow runs and answer gates</TopicLink> for the
            controls.
          </p>
        </Section>
        <Section title="When the checks find a problem">
          <p>
            Stedra compares the code with the specification before it calls the work done. If
            something is still open, the work is not merged and the item says why.
          </p>
          <Table
            label="Verification outcomes"
            head={['Item shows', 'It means', 'What to do']}
            rows={[
              ['Buggy', 'A check still fails or a task is unfinished.', 'Read the reason, then choose Retry.'],
              ['Blocked', 'Something Stedra cannot provide is missing, such as a tool or a manual check.', 'Sort it out, then choose Retry.'],
            ]}
          />
        </Section>
        <Section title="Get your changes">
          <p>The finished work is committed on its own branch. Where it goes next depends on the project:</p>
          <Bullets>
            <li><strong>Pull request.</strong> With the built-in feature and bug workflows, a project on GitHub whose server has a signed-in <code>gh</code> gets a pull request. Review and merge it as usual.</li>
            <li><strong>Local merge.</strong> Otherwise Stedra fast-forwards the default branch in the server&apos;s repository. Nothing is pushed.</li>
            <li><strong>Left on its branch.</strong> If the default branch has moved, files there would be overwritten, or merging is turned off, nothing is merged. The run&apos;s output gives the reason and the commands to review and merge.</li>
          </Bullets>
        </Section>
      </>
    ),
  },
  {
    id: 'files-activity',
    category: 'Work items and runs',
    title: 'Files and activity',
    summary: 'Review changed files and follow what happened on a work item.',
    content: (
      <>
        <Section title="Review changed files">
          <Steps>
            <li>Open an item and select the run you want to inspect. Choose a pipeline step to see the changes and output for that step.</li>
            <li>In Changed files, select a path to inspect the file's current content; use the branch diff and change summary to understand the run's overall change. A step's file view and the overall diff answer different questions.</li>
            <li>At a gate, inspect the files or QA diff linked from its review before approving. To read project guidance instead, open the document rail in <TopicLink id="foundation">Intention &amp; Foundation</TopicLink>.</li>
          </Steps>
        </Section>
        <Section title="Follow the item’s history">
          <p>
            Activity shows the item's recorded actions in a timeline: who acted, what they did,
            and when. A note on a gate decision appears there, and denied actions are marked.
            Hover or focus a relative time for its absolute timestamp. For run output, select
            a step's log instead; for retries, switch runs in Run history.
          </p>
          <p>
            Where offered, View Traceability JSON opens structured traceability for the selected
            run. Use <TopicLink id="audit">Audit</TopicLink> to search recorded actions across
            items and projects or export filtered results.
          </p>
        </Section>
      </>
    ),
  },
  {
    id: 'workflows',
    category: 'Configuration and review',
    title: 'Workflows',
    summary: 'Preview, edit and publish YAML workflows, and choose a project default.',
    content: (
      <>
        <Section title="Edit and preview workflow YAML">
          <Steps>
            <li>Open Manage, then Workflows on a desktop or wide browser window. The list belongs to the active server; it can include built-in and server-installed workflows.</li>
            <li>Choose a workflow. Split View shows editable YAML beside a read-only graph preview; YAML Editor gives the source more room. Visual Builder and quick-add editing are not ready yet.</li>
            <li>Admins can edit YAML. After a short pause, the server validates it and updates the graph, inputs, hooks and inspector. Invalid YAML shows a field or line error and leaves the last valid preview labeled as such. Select a graph step to examine its command, inputs, gates and error handling.</li>
            <li>Choose Save &amp; Publish to validate the current text again, see progress, and either publish or read the specific error. An installed workflow updates in place; for a built-in, change both its workflow.id and workflow.name, then choose Save as new workflow. Unpublished changes require confirmation before switching workflows.</li>
          </Steps>
        </Section>
        <Section title="Choose default workflows for a project">
          <p>
            In <TopicLink id="roles-settings">Project settings</TopicLink>, a Superuser chooses
            the Feature workflow and Bug workflow when the server supports per-type defaults.
            The Create form starts with the selected project's default for the chosen type;
            you can pick another available workflow for that particular item. Its description
            appears under the picker when provided. The workflow's declared switches appear
            under Pipeline inputs, so changing workflows may change the form.
          </p>
        </Section>
        <Note title="Server-wide publishing">
          Only Admins can publish. These definitions are shared by all projects; this screen
          does not edit repo-local workflows. Running jobs keep their original definitions.
          See the workflow YAML reference in the project documentation for the full field
          specification and examples.
        </Note>
      </>
    ),
  },
  {
    id: 'audit',
    category: 'Configuration and review',
    title: 'Audit',
    summary: 'Search and export recorded actions across projects.',
    content: (
      <>
        <Section title="Search the audit log">
          <Steps>
            <li>Open <Link to="/audit" className={linkClass}>Audit</Link> from the header (or the mobile Menu). Start with All projects and Everyone to see everything your role permits.</li>
            <li>Choose Project, Person, or Action. Person includes named people and system actors; Another actor id lets you enter an exact id when needed.</li>
            <li>Enter a Work item key to follow one item. Set From and To to narrow the dates; text filters apply after a short pause. Use the page controls for more results.</li>
            <li>Choose Clear filters to return to the permitted overview. For one item's sequence, its <TopicLink id="files-activity">Activity</TopicLink> is usually faster.</li>
          </Steps>
        </Section>
        <Section title="Export filtered entries">
          <p>
            Set filters first, then choose Export CSV to download matching entries. The export
            follows the same visibility rules as the on-screen log. If no results appear,
            check the date bounds, project, work item key, and actor selection before exporting.
          </p>
        </Section>
        <Note title="Who can see entries">
          Admins can see every entry. Other users see their own entries and entries from projects
          where they are Superuser. A missing entry may be outside your role's visibility,
          not necessarily absent from the server.
        </Note>
      </>
    ),
  },
  {
    id: 'roles-settings',
    category: 'Configuration and review',
    title: 'Roles and settings',
    summary: 'See who can do what and change project or server settings.',
    content: (
      <>
        <Section title="Project roles">
          <Bullets>
            <li><strong>Member:</strong> create work, start, resume, and abort runs; start builds; and use Intention &amp; Foundation.</li>
            <li><strong>Tech lead:</strong> Member actions plus approvals, including work-item gate decisions.</li>
            <li><strong>Superuser:</strong> Tech lead permissions plus project settings, member management, and project audit visibility.</li>
            <li><strong>Admin:</strong> server-wide access, including registering projects and assigning Superusers.</li>
          </Bullets>
          <p>
            Each role includes the permissions below it. Everyone signed in can read every
            project. Actions that your role cannot perform are disabled and explain the required
            role when you focus or hover their tooltip. For example, a Member can prepare an
            item but cannot approve its gate; a Superuser can set a test command but a
            Tech lead cannot change project settings. A server rejection also displays its
            reason rather than silently taking the action.
          </p>
        </Section>
        <Section title="Project settings">
          <Steps>
            <li>Open the Manage menu, then Project settings. Anyone with access can inspect the configuration; editing it needs Superuser or Admin access.</li>
            <li>In Members, review who has which project role. A Superuser can manage project members; assigning a Superuser needs Admin access.</li>
            <li>In Project settings, set the Test command a test-running workflow needs, Allowed tools (empty means the agent defaults), and Default engine used when an item selects auto.</li>
            <li>Where supported, select separate Feature workflow and Bug workflow defaults. Choose Save for changes or Reset to discard unsaved edits; existing items keep their own selected workflow.</li>
          </Steps>
        </Section>
        <Section title="Server settings">
          <p>
            Open Manage and choose Server settings to review health and run capacity. An Admin
            can set capacity to a whole number from 1 to 50. This limits concurrent runs;
            it does not force a queued item to start before higher-priority or older work.
            To choose which workflow an item runs, use Project settings or the Create form,
            not the server capacity control.
          </p>
        </Section>
        <p>
          <Link to="/settings" className={linkClass}>Open server settings</Link>
        </p>
      </>
    ),
  },
  {
    id: 'mobile',
    category: 'Mobile and help',
    title: 'Using Stedra on mobile',
    summary: 'Review work on a phone and see when you need a wider screen.',
    content: (
      <>
        <Section title="What you can do on a phone">
          <Steps>
            <li>Open the browser app on a phone and select a server and project. The queue becomes work item cards with a compact status overview and an Action needed switch.</li>
            <li>Open an item card to see its status, vertical run timeline, changed files, and Activity. Follow the reason shown if it is blocked or waiting for input.</li>
            <li>When a gate is waiting on the latest run and your role allows it, review the request and use the sticky Reject or Approve actions. These are real decisions, not tour buttons.</li>
            <li>Use Menu to reach projects, Audit, Documentation, and Settings; the handbook's topic selector replaces its desktop sidebar.</li>
          </Steps>
        </Section>
        <Section title="When to switch to a wider screen">
          <p>
            The phone layout is a responsive web companion, not a native mobile app. Creating
            or editing work items, project setup, and the workflow viewer are not available
            there. Open the desktop app or a wider browser window to do authoring; a missing
            New / Import button on a phone is expected, not a permission problem. Desktop row
            tours and the detailed live step log also need a wider screen.
          </p>
        </Section>
        <p>For reviewing decisions on any screen, see <TopicLink id="runs-gates">Follow runs and answer gates</TopicLink>.</p>
      </>
    ),
  },
  {
    id: 'troubleshooting',
    category: 'Mobile and help',
    title: 'Troubleshooting and current limits',
    summary: 'Fix common problems and check what the app does not support yet.',
    content: (
      <>
        <Section title="Common problems and fixes">
          <Bullets>
            <li><strong>The app can&apos;t connect?</strong> Check that the Stedra server is running and that its URL in the server switcher is right. Sign in again if your session expired.</li>
            <li><strong>The coding agent is not found?</strong> Run <code>sted check</code> on the server, then check the agent&apos;s install and sign-in in <TopicLink id="coding-agents">Coding agents</TopicLink>.</li>
            <li><strong>Work finished but is not on the default branch?</strong> Look for a pull request or a branch. See <TopicLink id="review-merge">Review and merge results</TopicLink>.</li>
            <li><strong>Can't see a project?</strong> Check the active server in the header, then return to Projects. A new project also needs registration and setup before work can begin.</li>
            <li><strong>Can't take an action?</strong> Focus or hover the disabled control for the role required. On a phone, authoring controls are intentionally absent; use a wider window instead.</li>
            <li><strong>An item was created but will not start?</strong> Read its start error or reason callout. A workflow that runs tests needs a Test command in Project settings; a Superuser can add one. A queued item may also be waiting for capacity.</li>
            <li><strong>No backlog issues appear?</strong> Check that the selected project connection is complete, change the connection, or clear Search issues. A Superuser can review incomplete connections in Project settings → Integrations. GitHub, Jira and Azure DevOps sign-ins must be on the server host; a sign-in on your computer is not shared with it.</li>
            <li><strong>A run is waiting for input?</strong> Check the latest work-item run for a gate or another waiting state. Intention &amp; Foundation turns are separate from work-item runs.</li>
            <li><strong>A screen failed to load?</strong> Read the displayed error and use Try again when available. If the server is unreachable or sign-in has expired, reconnect or sign in before retrying.</li>
          </Bullets>
        </Section>
        <Section title="What the app does not support yet">
          <Bullets>
            <li>The workflow Visual Builder is disabled; edit workflows as YAML.</li>
            <li>Incomplete project backlog connections cannot be used to import issues until their provider settings and required environment-variable reference are available.</li>
            <li>Service blast radius and production disruption cannot be measured without a deployable map and linked production telemetry. The optional test matrix is sample data, not measured test results.</li>
            <li>Stack tags and project descriptions are kept on this device.</li>
            <li>AI Enhance is not available on the work-item form; write the specification yourself.</li>
          </Bullets>
        </Section>
        <p>For a first successful run, return to <TopicLink id="overview">Getting started</TopicLink>.</p>
      </>
    ),
  },
  {
    id: 'api-reference',
    category: 'Reference',
    title: 'API reference',
    summary: 'Explore the active server’s API docs or open its OpenAPI specification.',
    content: (
      <>
        <Section title="Active server API">
          <p>
            The interactive reference and machine-readable specification are served by the
            currently selected Stedra server. Open Interactive API docs to explore endpoints
            and request/response shapes in your browser; use OpenAPI specification (JSON) for
            tooling or offline inspection. These are server API references, not instructions
            for using the app, and they require an active server connection.
          </p>
          <ApiReferenceLinks />
        </Section>
        <Note title="No active server">
          If no server is selected, connect first. The links always point to your active
          server, so check the server switcher before sharing a reference with teammates.
        </Note>
      </>
    ),
  },
]

export const DEFAULT_DOCUMENTATION_TOPIC = 'overview'
