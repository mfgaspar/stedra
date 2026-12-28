# HTTP API

`sted serve` serves a JSON API on `http://127.0.0.1:8765` by default. The full OpenAPI
document is served at `/openapi.json` (a copy is in [openapi.json](openapi.json)), with
interactive docs at `/docs`.

Runs started through the API execute inside the server. The server and the CLI share one
store (`~/.stedra`), so a run started by either can be followed, answered and resumed by
the other. Stopping the server marks the runs it was executing `failed`; resume them later.

## Authentication and roles

Without `auth.issuer`, the server works as it always has: with `server.token` set in
`~/.stedra/config.yml` (or `STEDRA_API_TOKEN` in the server's environment), every route
except `/health` and `/server` needs `Authorization: Bearer <token>`. Without a token, anyone
who can reach the port can start runs, so keep the default localhost binding unless you set
one. Every request then acts as `local`, with Admin rights.

### Sign-in

With an OpenID Connect issuer (Dex) configured, people sign in:

```yaml
auth:
  issuer: https://dex.example.com              # Dex issuer URL
  client_ids: [stedra-desktop, stedra-web]   # accepted token audiences
  public_client_id: stedra-desktop            # the client id GET /server tells clients
  admin_groups: [stedra-admins]               # token groups that make an Admin
  groups_claim: groups                         # default
server:
  name: Stedra                                 # what GET /server calls this server
  cors_origins: [https://stedra.example.com]   # browser origins allowed to call the API
  capacity: 3                                  # starting capacity; PUT /server/settings wins
  sample_data: false                           # sample test scores (--sample-data)
```

```mermaid
sequenceDiagram
  participant Client
  participant Dex
  participant Server as Stedra server
  Client->>Server: GET /server
  Server-->>Client: Issuer and client id
  Client->>Dex: Authorization code + PKCE
  Dex-->>Client: Id token
  Client->>Server: Bearer id token
  Server->>Dex: Fetch signing keys
  Server-->>Client: Response, by role
```

Clients sign in to Dex themselves (authorization code with PKCE) and send
`Authorization: Bearer <id token>`. The server checks the token's signature against the
issuer's keys, its issuer, audience (one of `client_ids`) and expiry. A person is known by
the token's issuer and `sub` (user id `<issuer>|<sub>`); their email and name are kept for
display. A person is an Admin while their token's groups include one of `admin_groups`.

A request with `server.token` still works and acts as `service`, with Admin rights (for
scripts). When a person is signed in, the server records the authenticated person's name on session
messages and audit events. Workflow runs they start carry their name in `started_by`.

### Roles

| Role | Scope | Can do |
|---|---|---|
| **Admin** | Whole server | Everything in every repo, plus: register and remove repos, name Superusers, read the whole audit trail |
| **Superuser** | One repo | Everything a Tech lead can, plus: assign Tech leads and Members in that repo, change that repo's settings, read that repo's audit |
| **Tech lead** | One repo | Everything a Member can, plus work-item gate decisions (also `resume` with a `choice`) |
| **Member** | One repo | Start, resume and abort workflow runs; use the Intention Foundation Grill; start builds |

Each role includes the ones below it. Everyone signed in can read every repo. Grill session
reads require `view`; creating or changing a session requires the project work role.

Every change made through the API writes an audit row (who, what, which repo and run), and
so does every refusal (`result: denied`), and a person's first sign-in each day.

- `401` `{"detail": "sign in required"}` without a token; `{"detail": "invalid token: …"}`
  for an expired, forged or foreign one.
- `403` names the role needed: `{"detail": "Approving needs the Tech lead role on app"}`,
  or `{"detail": "This needs the Admin role"}`.

### Server, me and members

| method and path | what it does |
|---|---|
| `GET /server` | no sign-in: `{name, version, auth: {enabled, issuer, client_id}, sample_data}`, what a client needs to connect; `sample_data` says whether the server serves [sample test scores](#dashboard-and-sample-test-matrix) |
| `GET /me` | `{id, name, email, admin, kind, repos: {"<repo>": "<role>"}}`; `kind` is `person`, `service` or `local` |
| `GET /users` | people who have signed in, `[{id, name, email, last_seen}]` (a Superuser of any repo, or Admin) |
| `GET /repos/{repo}/members` | the repo's members, highest role first; `pending` for one added by email who hasn't signed in |
| `PUT /repos/{repo}/members/{user_id or email}` | `{role}` (`superuser`, `tech_lead` or `member`): give a role, replacing an earlier one. The path names a signed-in user's id (from `GET /users`; 404 for an id nobody signed in with) or an email (someone not signed in yet). Superuser; naming a Superuser, or changing a Superuser's role, needs Admin (an Admin may demote the last one). A role given by email goes to the signed-in user with that email only when the identity provider verified it (`email_verified`) and no other verified user has it; otherwise it stays pending and binds when such a user signs in |
| `DELETE /repos/{repo}/members/{user_id or email}` | remove a member. Superuser; 404 when no member matches; 409 for the repo's last Superuser unless an Admin asks |

### Settings

| method and path | what it does |
|---|---|
| `GET /server/settings` | `{capacity, slots_in_use}` (any role); `capacity` is the Admin's value, else `server.capacity` from `config.yml`, else 3 |
| `PUT /server/settings` | `{capacity}`, a whole number from 1 to 50 (422 otherwise). Admin; audited as `server_settings` |
| `GET /repos/{repo}/settings` | `{test_command, allowed_tools, default_engine, feature_workflow, bug_workflow}` (any role) |
| `PUT /repos/{repo}/settings` | any of `{test_command, allowed_tools, default_engine, feature_workflow, bug_workflow}`; fields left out are kept, `test_command: null` clears it; `default_engine` is `auto`, `claude`, `copilot`, `cursor`, `codex` or `antigravity`; `feature_workflow` and `bug_workflow` (default `automated` and `bugfix`) are the workflows the repo's new features and bugs run unless they pick another, each one a work item can run (422 otherwise). Superuser; audited as `repo_settings` with the new values |

A repo's settings feed its work items' runs: `test_command` (a bug can't start without one),
`allowed_tools`, and `default_engine` for items whose engine is `auto`.

## Errors

Errors are JSON `{"detail": "..."}`:

| status | when |
|---|---|
| 401 | missing or wrong token; with sign-in, no token or an invalid one |
| 403 | the caller's role doesn't allow it (the detail names the role needed) |
| 404 | unknown repo, workflow, feature, run, step, or project integration (including an integration owned by another repo) |
| 409 | the feature already has an active run; the repo has an active root workflow; the run is in the wrong state; a workflow publish targets an existing ID or a stale revision; a project integration is incomplete; or the requested Grill session change is not valid in its current state |
| 422 | missing or invalid inputs, an invalid workflow, an unknown engine, a bad query value, or an unknown request field |

A run that starts returns 202 with the run brief plus `run_id` and any applicable `warnings`.

## Registering a repository

The project must be a Git repository. If it is new, run `git init`; if it already exists remotely,
clone it locally. Before registering it with the server, run `sted --help`, then `sted init` from
that checkout. This prepares and registers only the local checkout; it does not create a GitHub
repository or commit the files it adds, and the server does not need to be running for this step.

Server registration is separate. Before using a Git URL that the server will clone, commit and
push the files added by `sted init`. For a `path`, make sure the checkout on the server contains
the prepared files. Then register the server-side repository with `POST /repos`.

## Routes

| method and path | what it does |
|---|---|
| `GET /health` | `{status, version, active_runs}` |
| `GET /repos` | registered repos |
| `POST /repos` | `{path}` or `{url}`, optional `name`: register or clone (201) |
| `GET /repos/{repo}` · `DELETE /repos/{repo}?force=&delete_clone=` | show · unregister |
| `GET /workflows` · `GET /workflows/{id}` | the server's workflows, shared by every repo: built-in and installed in `$STEDRA_HOME/workflows` (no repo's own) · one's normalized `definition`, `effective_hooks`, original `yaml` and SHA-256 content `revision` |
| `POST /workflows/validate` | Admin: `{yaml}`; validate without writing, returning normalized `definition` and `effective_hooks` or 422 with YAML/schema diagnostics |
| `POST /workflows` | Admin: `{yaml, based_on}` where `based_on` is a built-in ID; create a server-wide copy with a different `workflow.id` and `workflow.name` (201); an existing ID is a 409 conflict |
| `PUT /workflows/{id}` | Admin: `{yaml, revision}`; update a server-installed workflow with unchanged ID; a stale revision is a 409 conflict, and a built-in cannot be updated |
| `DELETE /workflows/{id}?revision=<sha256>` | Admin: remove a server-installed workflow only when its revision still matches. Built-ins cannot be deleted; a server default or a project Feature/Bug default must be changed first (409). Audited as `delete_workflow` |
| `GET /repos/{repo}/workflows` | built-in and installed workflows, the server's and the repo's own (`.stedra/workflows`, which shadow a server one with the same id); `work_item: true` marks eligible workflows and `scope` is `feature`, `bug` or `both` |
| `GET /repos/{repo}/workflows/{id}` | definition (with `stages`, null when the workflow declares none, see [Stages](workflow-reference.md#stages)) and effective hooks |
| `GET /repos/{repo}/features` | features with run counts |
| `GET /repos/{repo}/features/{feature}` | paths, which spec files exist, worktree, runs, totals |
| `POST /repos/{repo}/runs` | `{workflow, feature?, inputs}`: start a run (202, with `warnings`). `test_command` or `allowed_tools` in `inputs` needs the Superuser role (they are the repo's settings), as on `/builds` and `/runs/{run}/resume`; an input that answers a gate in advance (`verdict_input`) needs the Tech lead role |
| `GET /runs?repo=&feature=&status=&since=&limit=` | root runs, newest first, with cost (`limit` 1 to 1000, default 50) |
| `GET /runs/{run}` | status, current step, `waiting` (the gate or questions step it's paused at; at a skills gate, `waiting.skills` lists eligible `{package, description}` suggestions; at a questions step, `waiting.questions` lists the pending questions it waits for), every step, totals and worktree |
| `GET /runs/{run}/steps/{exec_id}` | one step execution: totals, hooks, files, actions |
| `GET /runs/{run}/trace?step=` | actions per step, hooks nested |
| `GET /runs/{run}/changes?step=` | files and lines per step |
| `GET /runs/{run}/events?after=&limit=` | the event log, paged |
| `GET /runs/{run}/events?stream=true` | the event log as Server-Sent Events |
| `POST /runs/{run}/resume` | `{inputs?, choice?, selected_skills?}`: continue a paused or failed run (202). At a skills gate, `choice: "install"` requires a nonempty `selected_skills` array of eligible packages. A work item's run keeps the repo settings' `test_command` and `allowed_tools`, whatever `inputs` says |
| `POST /runs/{run}/gates/{step}` | `{choice, selected_skills?}`: answer the waiting gate and resume (202); `selected_skills` is required for skills installation |
| `POST /runs/{run}/abort` | `{reason?}`: abort. A work item's run needs a `reason` (422 without one), shown on the item with who aborted it |
| `GET /dashboard?since=&until=&all_time=` · `GET /repos/{repo}/dashboard?since=&until=&all_time=` | work item counts per status, spend and the items waiting for you, see [Dashboard](#dashboard-and-sample-test-matrix) |
| `GET /repos/{repo}/spend?since=&until=&all_time=` | project spend by activity |
| `GET /repos/{repo}/integrations` · `POST /repos/{repo}/integrations` | project settings permission: list or create a Jira, Azure DevOps, GitHub or webhook connection |
| `PUT /repos/{repo}/integrations/{integration_id}` · `DELETE /repos/{repo}/integrations/{integration_id}` | project settings permission: update or delete a connection owned by this project |
| `POST /repos/{repo}/integrations/{integration_id}/test` | project settings permission: test a connection without returning its backlog |
| `GET /repos/{repo}/backlog/providers` | complete project connection summaries `{id, kind, name, complete}` |
| `GET /repos/{repo}/backlog?provider=<integration-id>` | live backlog for the selected project connection |
| `GET /repos/{repo}/backlog/imported?provider=<integration-id>` | imported source keys for the selected project connection |
| `POST /repos/{repo}/work-items/import` | `{provider: "<integration-id>", source_keys, start_mode?, engine?, item_settings?, overrides?, request_id?}`: create work items from that connection's backlog (201); unknown, foreign or deleted connections return 404; incomplete connections return 409; `item_settings` maps each selected source key to its optional `workflow` and `engine`; per-item values override project defaults, and an explicit legacy batch `engine` takes precedence over the project engine when no item engine is set; each `overrides` entry maps a key to confirmed `{title, spec}`; `request_id` (UUID) makes a one-item request idempotent and conflicting reuse returns 409 |
| `POST /repos/{repo}/work-items/import/review` | `{provider: "<integration-id>", item, start_mode?, workflow?, engine?, request_id?}`: assess an item against the selected connection; unknown, foreign or deleted connections return 404; per-item workflow and engine override the project's type-specific workflow and coding-agent defaults; create it if ready, otherwise return the discussion reason |
| `GET /audit?repo=&user=&action=&work_item=&since=&until=&limit=&before=&format=` | the audit trail, see [Audit](#audit) |
| `GET /costs?repo=&feature=&run=&group_by=&from=&to=` | totals grouped by `step`, `run`, `feature`, `repo` or `day` |

Response bodies have the same shape as the matching CLI command's `--json` output.

Run-step summaries may include `pricing`, with `input_per_million_usd`,
`output_per_million_usd`, `cache_read_per_million_usd`, and `cache_write_per_million_usd`.
All rates are USD per million tokens. Known Claude models use the server's Claude pricing
table used for estimates; an unknown model returns `null`. Older server responses may omit
the field.

## Work items

A work item is a unit of work in one repo: a `feature` (runs the `automated` workflow, branch
label `feat/`) or a `bug` (runs `bugfix`, label `fix/`). Ids are `CB-<n>`, one sequence per
server. Everything is under `/repos/{repo}/work-items`; viewing needs no role, changing needs
Member, and the gate needs Tech lead. Every change writes one audit row (`work_item_create`,
`_edit`, `_delete`, `_start`, `_pause`, `_resume`, `_retry`, `_abort`, `_gate`, `_archive`,
`_unarchive`) carrying the
item's key, and the run's id when there is one.

`POST /repos/{repo}/work-item-draft/turn` takes
`{"type":"feature"|"bug","history":[{"role":"user"|"assistant","text":"..."}],"message":"...","previous_proposal":{"title":"...","spec":"..."}?,"source_context":{"provider":"...","source_key":"...","title":"...","type":"feature"|"bug","spec":"..."}?}`.
It requires the Member work permission and returns `{"reply":"...","proposal":null}` while
questions remain, or a proposed `{"title":"...","spec":"..."}` for review. The client
supplies the temporary conversation on each turn; the server does not save drafts or create
work items from this endpoint. When supplied, `source_context` is included only for that turn,
separately from chat history and marked as untrusted source data; it preserves the imported
issue's provider, source key, title, type and full specification. The drafting agent sees bounded
committed project context and has no workspace tools.

`POST /repos/{repo}/work-item-draft/turn-with-files` accepts multipart form fields `type`,
`history` (the same message list encoded as JSON), `message`, optional `previous_proposal` and
`source_context` (each encoded as JSON), and one or more `files`. Folder uploads preserve their relative paths.
It uses the same Member work permission, supported document types, and limits as Grill
attachments: 10 files, 10 MiB per file, and 25 MiB total. Invalid paths and file counts return
422; exceeded byte limits return 413. Files are staged in a request-scoped temporary directory
and deleted after the turn, including failures. The drafting agent may read only those files;
it cannot modify them or access other workspace paths. The browser keeps selected files only
for the current page and sends them again on follow-up turns. Only `POST /work-items` creates
the confirmed item.

| method and path | body | what it does |
|---|---|---|
| `GET ""?status=&type=&q=` | | items, newest first; `q` matches the key or the title (any case) |
| `POST ""` | `{type, title, spec, priority?, start_mode?, queued?, engine?, workflow?, inputs?, start?}` | create (201); `queued: true` adds it to the queue; `start: true` also starts it |
| `GET /{item}` | | the item plus `audit`, its audit entries newest first |
| `PATCH /{item}` | any of the create fields | edit a pending item |
| `DELETE /{item}` | | delete a pending item |
| `POST /{item}/start` | | start a pending item |
| `POST /{item}/pause` · `/resume` | | pause at the end of the current step · continue a run a person paused |
| `POST /{item}/retry` | | buggy or blocked: a new run on the item's feature of `<workflow>-retry` when the repo has that workflow (`automated-retry`, `bugfix-retry`), else of the item's workflow again; failed otherwise (a restart included): resume from the failed step |
| `POST /{item}/complete` | `{"reason"}` | manually complete a blocked item without changing its verification report; a blank reason is 422, and an item no longer blocked is 409 |
| `POST /{item}/abort` | `{reason}` | abort; a blank reason is 422 |
| `POST /{item}/archive` · `/unarchive` | | archive a pending, queued or stopped item · restore its original status; archived items must be unarchived before editing, deleting, starting or resuming |
| `POST /{item}/remove-from-queue` | | take an unstarted queued item out of the queue, leaving it pending and manually startable; 409 if no longer queued |
| `POST /{item}/gate` | `{choice, note?, selected_skills?}` | answer the gate its run waits at; `note` goes in the audit detail. At `skills-gate`, `install` requires a nonempty, distinct subset of `waiting.skills` packages; only those packages are installed and audited. `reject` skips installation |
| `GET /{item}/files` | | the files the item changed: `{branch, base, source, files: [{path, old_path, status, added, removed}], totals}`. Its branch against where the branch started (the oldest entry of its reflog, else its merge base with the default branch), read from its worktree while it has one (`source: "worktree"`, uncommitted edits and new files included), else from the branch's last commit (`"branch"`); `status` is git's letter (`A`, `M`, `D`, `R`…), `added`/`removed` null for a binary file; no files and `source: null` before the first run |
| `GET /{item}/files/content?path=` | | one of those files: `{path, source, size, binary, truncated, text}`, UTF-8 text cut at 512 KB (`truncated`), no text for a binary file; a deleted file as it was at the base (`source: "base"`). 422 for a path outside the project or in `.git`, 404 for no such file |

Fields: `priority` is `P0`, `P1` or `P2` (default `P2`); `start_mode` is `manual` (default) or
`auto`; `queued` is independent of start mode (defaults to true for `auto`, false for `manual`).
Only queued `auto` items start when capacity permits; `engine` is `auto` (default), `claude`, `copilot`, `cursor`, `codex` or `antigravity`; `workflow` is the workflow the
item runs, one with `work_item: true` and a matching `scope` in
`GET /repos/{repo}/workflows` (422 for any other),
by default the repo's `feature_workflow` or `bug_workflow` setting (out of the box `automated`
and `bugfix`; changing a pending item's `type` moves it to the new type's default unless it had
chosen another workflow); the item's spec
goes in the workflow's first required string input (`spec`, or `report` for `bugfix`).
`inputs` holds the boolean `with_checklist`, passed when the workflow declares it (the
`automated` workflow's `with_constitution` and `skip_clarify` are for `sted run`; switches
stored on older items other than `with_checklist` are ignored). An item's body adds `key`,
`label`, `status`, `queued`, `archived` (a reversible visibility flag), `reason`, `verification` (the latest run's checklist report, if any, including blocked tasks and next actions), `waiting_for` (`{kind, step_id, role}`), `run_id` (the latest
run), `run_status` (that run's status: `created`, `running`, `paused`, `failed`, `completed` or
`aborted`; null before the first run), `branch`, `current_step`, `progress` (`{step, of}`), `cost_usd` and `diff`
(`{files, added, removed}`), summed across every run's step executions (a file changed in
multiple steps counts multiple times). This activity total can differ from the net branch
diff returned by `GET /{item}/files`.

Bad input is 422; an action the status doesn't allow (editing a started item, starting twice,
retrying a running one) is 409. If `start: true` is refused (for example a bug whose repo has no
test command), the item stays pending and the 201 body carries `"start_error": "<message>"`.

| status | when |
|---|---|
| `pending` | not started and not queued |
| `queued` | not started and queued |
| `started` | its run is created or running |
| `needs_attention` | the run waits at a gate, a question or a message; failed for any reason but unconverged (a server restart included: `reason` is "interrupted by a server restart"); or an automatic start was refused |
| `stopped` | paused by a person, or aborted (`reason` says who and why) |
| `completed` | the run completed with successful verification (if required), or a member manually completed a blocked item |
| `blocked` | a completed run has unchecked tasks, all explicitly reported as blocked on prerequisites; resolve them, then retry verification |
| `buggy` | a completed run has unchecked tasks not all reported as blocked (`automated`), or the run failed at `converged-check` (older runs or `bugfix`) |

```mermaid
stateDiagram-v2
  direction LR
  [*] --> pending
  pending --> queued
  queued --> started: slot free
  pending --> started: by hand
  started --> needs_attention: gate, question, failure
  needs_attention --> started: answer or retry
  started --> stopped: pause or abort
  started --> completed
  started --> blocked
  started --> buggy
```

Archive does not change the derived status, run history or spend. The queue hides archived
items by default and offers an Archived filter for finding and unarchiving them.
Manual completion is recorded separately from run verification; the verification report
continues to show the blocked tasks and the audit trail records who completed the item and why.

### Capacity and the scheduler

Capacity (`GET`/`PUT /server/settings`; until an Admin sets it, `server.capacity` in
`config.yml`, default 3) caps how many work item runs may be
`created` or `running` at once; those are the slots in use. Paused runs (at a gate, a question
or by a person) don't hold a slot. The scheduler starts unarchived `auto` items that are `queued`, by
priority (`P0` first) and then age, while a slot is free. It looks every 30 seconds, and at once
when a run ends, an item is created, edited, unarchived, started or retried by hand, or capacity changes.
Its starts are audited as `work_item_start` by `scheduler`, with detail `{"auto": true}`, and
the run's `started_by` is `scheduler`. Starts by hand don't wait for a slot.

```mermaid
flowchart LR
  Queue["Queued auto items<br/>P0 first, then oldest"] --> Slot{"Slot free?"}
  Slot -->|Yes| Start["Start"]
  Slot -->|No| Wait["Wait: next run end,<br/>change or 30 s"]
  Wait --> Slot
  Start --> Held["Running holds a slot"]
  Held --> Free["Paused or finished<br/>frees it"]
```

If the scheduler's start is refused (for example a bug whose repo has no test command), the
item becomes `needs_attention` with the refusal as its `reason` (and `start_error`), and the
scheduler moves on to the next item. It doesn't try that item again until a person edits it
or starts it by hand, which clears the refusal.

```sh
curl -s -X POST $API/repos/shop/work-items -H 'content-type: application/json' \
  -d '{"type": "feature", "title": "Wishlist", "spec": "Customers can save products", "start": true}'
# {"key": "CB-1", "status": "started", "run_id": "run_…", …}
curl -s $API/repos/shop/work-items?status=needs_attention | jq '.[] | {key, reason, waiting_for}'
curl -s -X POST $API/repos/shop/work-items/CB-1/gate -H 'content-type: application/json' \
  -d '{"choice": "approve", "note": "Reviewed the plan"}'
```

## Dashboard and sample test matrix

`GET /dashboard` covers every repo, `GET /repos/{repo}/dashboard` one. Both take `since`
(inclusive) and `until` (exclusive) as ISO datetimes; the default window is the last 7 days
ending now. Set `all_time=true` to include spend from all recorded activity through now; when
set, it ignores `since` and `until`. Viewing needs no role.

```json
{"counts": {"pending": {"total": 2, "features": 1, "bugs": 1}, "queued": {...}, "started": {...}, "stopped": {...},
            "needs_attention": {...}, "completed": {...}, "blocked": {...}, "buggy": {...}, "archived": {...}},
 "spend_usd": 1.25,
 "attention": [{"key": "CB-4", "status": "needs_attention", "waiting_for": {"kind": "gate", "role": "tech_lead"}, "...": "..."}]}
```

`counts` has all derived statuses plus an `archived` bucket (zero when empty). Older
servers may omit `blocked`; the app treats that single missing count as zero until the
server is upgraded. Other missing status counts remain invalid responses. Archived
items count only in that bucket and do not appear in `attention`. `spend_usd` is the cost of work done in
the window on those repos. `attention` lists the `needs_attention` and `blocked` items the caller can act on:
those waiting for a role they hold (a gate needs Tech lead, a question or message needs
Member), and those waiting for nobody in particular (a refused start, a failed run) for any
member of the repo. An admin sees all of them.

`GET /repos/{repo}/spend` takes the same `since` and `until` window (or `all_time=true`) as the
project dashboard and breaks that project's spend down by root run:

```json
{"spend_usd": 0.95, "intention_foundation_usd": 0.34,
 "work_items_usd": 0.57, "other_usd": 0.04}
```

Work items include all their runs and retries, even when archived. Intention Foundation spend
comes only from Grill SDK turns. Other is project run spend not owned by a work item; all
amounts use the dashboard's step-cost accounting and date window.

**Project backlog integrations.** An Admin or project Superuser configures each connection with
`POST /repos/{repo}/integrations`; the matching `GET`, `PUT` and `DELETE` routes manage that
project's connections, and `POST .../{integration_id}/test` checks read access. Connections are
project-owned, so multiple connections of the same kind remain distinct and an ID from another
project or a deleted connection returns 404. Backlog route `provider` query/body values are
opaque integration IDs, not provider kinds. `GET /repos/{repo}/backlog/providers` exposes only
complete connections as `{id, kind, name, complete: true}`; incomplete connections remain
visible in project settings, but are unavailable for backlog reads and imports (409).

Create requests use `{kind, name, config, secret_env?}`. Example provider configuration fields:

| `kind` | `config` | Credentials |
|---|---|---|
| `jira` | `{"base_url":"https://<site>.atlassian.net","project_key":"PROJ","account_email":"name@example.com","jql_filter":"status = Open"}`; `account_email` is optional with CLI auth | Prefer a matching authenticated Atlassian CLI (`acli`) session; otherwise use `secret_env` (Jira API token), which requires `account_email` |
| `azure_devops` | `{"organization":"org","project":"project","wiql_query":"[System.State] = 'Active'"}` | Prefer Azure CLI (`az`) auth; otherwise use `secret_env` (PAT) |
| `github` | `{"owner":"org","repo":"repo","state":"closed"}` | Prefer GitHub CLI (`gh`) auth; otherwise use `secret_env` (token) |
| `webhook` | `{"url":"https://issues.example.com/api/issues","items_path":"issues","fields":{"source_key":"key","title":"summary","type":"kind","spec":"description"}}` | `secret_env` is optional (Bearer token) |

`secret_env` is the name of an environment variable, not the secret value. Use a variable name
matching `STEDRA_INTEGRATION_[A-Za-z0-9_]+`, and set its value in the Stedra server process
environment. References outside this namespace are rejected for every integration kind. On a server
with sign-in or a token, the operator must also list the name, or for CLI authentication what it may
read, under `credentials.integrations.<project>` in [config.yml](cli.md); otherwise saving a
`secret_env` returns 422 and the connection is incomplete. Jira,
Azure DevOps and GitHub can use their provider CLI on the same host as the Stedra server; when
that CLI is installed, its authentication is preferred over `secret_env`. If CLI authentication
is unavailable, the server falls back to `secret_env`. CLI credentials on a desktop are not
forwarded to a remote server. Previously saved `STEDRA_INTEGRATION_` references are not
migrated and are rejected; update the connection's `secret_env` name and the matching server
environment variable manually. A provider connection needs either an installed provider CLI or an
available secret to appear as complete; test the connection to verify login and access. Jira's
`account_email` is needed only for API-token fallback. Credential values are never returned by
integration or source-list routes. The cloud adapters
are read-only: Jira Cloud URLs must use `*.atlassian.net`, Azure DevOps uses
`dev.azure.com` or `*.visualstudio.com`, and GitHub reads Issues through `api.github.com`.
They return at most 500 issues; GitHub pull requests are excluded.

`jql_filter` and `wiql_query` are optional, single-condition filters up to 2,000 characters.
They are grouped under the configured Jira/Azure project constraint; they cannot change the
provider host, pagination or result limits. When omitted, the adapters keep their default
project query. GitHub `state` accepts `open`, `closed` or `all` and defaults to `open`; paging
limits and pull-request exclusion are unchanged.

By default, webhook URLs must use HTTPS without credentials, fragments or custom ports; at
request time their hostname must resolve only to public addresses. The demo server may set
`STEDRA_ALLOW_LOCAL_WEBHOOKS=1` to allow HTTP for literal loopback IPs (`127.0.0.1` or `::1`)
on its local fixture; requests are pinned to that loopback destination. Do not enable this
option in production. Requests do not follow redirects, time out after 10 seconds, and each
response is limited to 5 MiB and 500 items. `items_path` selects the JSON array and `fields`
maps `source_key`, `title`, `type` and `spec` (optional: `engine`, `source_url`) from each issue.

The retired `server.backlog_hooks` setting is rejected at startup. Remove it from server
configuration, then recreate each old hook as a project-owned webhook connection in project
settings (including its HTTPS URL, item mapping and optional `secret_env`). Sample mode no
longer exposes sample backlogs; it still provides placeholder test scores for completed items.

`POST /repos/{repo}/work-items/import` (needs the Member role) takes
`{"provider": "<integration-id>", "source_keys": [...], "start_mode"?, "item_settings"?}` and
creates one work item per key, with `source` set to the provider kind, `source_integration_id`
set to the selected connection ID, `source_key` to the key, and `source_url` when supplied.
`item_settings` is keyed by source key and may
select a work-item workflow and coding agent independently for each item. When a setting is
omitted, the project's saved `feature_workflow` or `bug_workflow` and `default_engine` apply;
the upstream item's workflow and engine are not import defaults. An explicit per-item choice
wins. The legacy batch `engine` applies when no per-item engine is supplied and takes precedence
over the project's `default_engine`. If an older project has no per-type workflow setting, the
server's type default applies. A workflow that is not a valid work-item workflow is 422. A key
that isn't in that connection's backlog is 422 and nothing is created. One `work_item_import`
audit row is written per call, with detail `{provider, integration_id, source_keys}`, and each
item gets its own `work_item_create` row (with its `work_item_id`, detail
`{source, source_integration_id, source_key, "import": true}`). Imported-key queries and
idempotency checks are connection-scoped.

`POST /repos/{repo}/work-items/import/review` takes the same integration ID in `provider`, uses
the matching provider kind for provenance, and shares the same project defaults when `workflow`
or `engine` is omitted. Its optional `workflow` and `engine` fields override those defaults for
that imported item. Idempotent request hashes include the integration ID, effective choices and
project defaults used to resolve omitted fields.

**Sample test matrix.** With sample data on, a `completed` work item's view carries
`scores` with `"placeholder": true` and `tests` (`unit`, `integration`, `e2e` and
`security_lint`, each as `{passed, total}`), also marked `"placeholder": true`. These counts
are made up and seeded by item id. No merge or blast-radius score is fabricated. Items in
any other status, and every item without sample data, have no `scores`.

**Current change assessment.** `GET /repos/{repo}/work-items/{key}/change-assessment`
requires view access and evaluates the current branch on demand, independently of any
selected run. It is not calculated for work-item list or dashboard requests.

```json
{
  "version": 1, "as_of": "2026-12-07T10:00:00Z",
  "merge": {
    "status": "diverged", "target_branch": "main",
    "target_sha": "<commit SHA>", "feature_sha": "<commit SHA>",
    "trial": "clean", "conflicting_paths": [],
    "uncommitted_changes": false,
    "reason": "Default branch advanced; Stedra requires a fast-forward"
  },
  "blast_radius": {"status": "unknown", "reason": "No deployable mapping configured"},
  "production_disruption": {
    "status": "unknown", "reason": "No linked deployment and production telemetry"
  }
}
```

`merge.status` is `fast_forward`, `diverged`, `already_integrated` or `unknown`.
`merge.trial` is `clean`, `conflicts`, `not_needed` or `unknown`. A clean trial on
diverged commits does **not** make a branch mergeable under Stedra's fast-forward-only
policy. The trial uses committed snapshots only: `uncommitted_changes` flags staged,
unstaged or untracked work in the feature checkout, and is `null` when no checkout can
be inspected. A missing branch/ref gives `unknown` with an explicit reason and null
SHA; an operational Git failure returns 503 with a diagnostic. The assessment does not
check CI, reviews, service topology, deployments, or production health.

## Audit

`GET /audit` returns the audit trail, newest first.

Who sees what: an **Admin** sees every entry. Anyone else sees their own entries (in any
repo) plus every entry of the repos where they are **Superuser**. As a narrow exception,
`execution_fallback` entries are also visible to callers allowed to read the linked run; this
does not expose other system-authored entries. Entries with no repo (`sign_in`,
`server_settings`) are therefore visible to Admins and to the person who made them.

| query | meaning |
|---|---|
| `repo` | one repo (id or name): all entries for an Admin or Superuser there; otherwise the caller's own and linked-run fallback entries |
| `user` | actor id (a person's id, `stedra`, `service`, `local` or `scheduler`) |
| `action` | an exact action, e.g. `work_item_gate` or `denied:approve` |
| `work_item` | a work item key, `CB-<n>` |
| `since`, `until` | timestamps, both inclusive |
| `limit` | 1 to 500, default 100 |
| `before` | an entry id: only older entries (the previous page's `next`) |
| `format` | `json` (default) or `csv` |

```
{"entries": [{"id": "aud_…", "ts": "2026-11-27T09:30:00.000000Z", "actor_id": "…",
              "actor_name": "Alice", "action": "work_item_start", "repo_id": "…",
              "work_item_id": "CB-3", "run_id": "run_…", "detail": {}, "result": "ok"}],
 "next": "aud_…"}
```

`next` is the id of the last entry when a full page came back, else `null`. With
`format=csv` the same cursor is the `X-Next-Before` response header (absent on the last page), so
an export of any size is read page by page with `before`; the page is sent as `text/csv` with `Content-Disposition: attachment;
filename="stedra-audit.csv"` (columns `id, ts, actor_id, actor_name, action, repo_id,
work_item_id, run_id, result, detail`); cells that start with `=`, `+`, `-`, `@`, a tab or a
carriage return get a leading `'` so spreadsheets do not read them as formulas.

When an engine or model request falls back, `execution_fallback` is recorded as actor
`stedra` (`Stedra`) with the run and repo ids and the associated work-item id when present.
Its detail contains `kind`, `requested`, `effective` and `reason`; model fallbacks also include
`engine`, and report `effective: "auto"` at selection time, before the engine chooses a model.
The ordinary action, work-item, date and pagination filters apply to these rows, as does an
explicit `user=stedra` filter.

Audited actions: `sign_in` (first sign-in each UTC day), `add_repo`, `remove_repo`,
`server_settings`, `repo_settings`, `member_set`, `member_remove`, `start_run`, `resume_run`,
`abort_run`, `decide_gate`, `grill_start`, `grill_change_preset`, `grill_attachment_upload`,
`start_build`, `work_item_create`,
`work_item_edit`, `work_item_delete`, `work_item_start`, `work_item_pause`,
`work_item_resume`, `work_item_retry`, `work_item_mark_completed`, `work_item_abort`, `work_item_gate`,
`work_item_import`, `execution_fallback`, and `denied:<action>` (`view`, `work`, `approve`, `manage_members`,
`repo_settings`, `admin`) with `result: "denied"` for each refusal.

## Intention Foundation Grill

The Grill is one shared, resumable SDK conversation per project. It is separate from workflow
runs; only feature and bug work starts workflows. All paths below are under `/repos/{repo}`.
Reads require `view`; writes require the project's work role. Grill actions are audited.

| method and path | body or query | response |
|---|---|---|
| `GET /grill/presets` | — | presets with `id`, `label`, `included_documents`, and `omitted_documents` |
| `GET /grill` | — | active `{session, turns, events, attachments, spend_usd}`, or `{session: null, spend_usd: 0}` |
| `GET /grill/sessions` | — | session history and per-session spend |
| `POST /grill/sessions/{id}/publish` | — | commits the session's `.intention/` and `.stedra/memory/` changes and merges its branch into the default branch (local, nothing pushed); `{branch, committed, merged}`. 409 while a turn runs, when the project folder is not on the default branch, or on a merge conflict |
| `POST /grill/sessions` | `{intention, preset?, coverage_mode?, custom_document_paths?}` | 201 session view; creates an isolated session worktree. `preset` defaults to `shipped-defaults`; `coverage_mode` is `optional` or `mandatory`, defaults to `optional`, and is fixed for the session |
| `GET /grill/sessions/{session_id}` | — | one session view, including turns, events, attachments, and spend |
| `PATCH /grill/sessions/{session_id}` | `{preset, custom_document_paths?}` | updated session metadata; changing guidance does not delete documents |
| `POST /grill/sessions/{session_id}/messages` | `{text, key?, attachments?}` or `Idempotency-Key` header | 202 turn; the key is required and repeated keys are idempotent |
| `POST /grill/sessions/{session_id}/attachments` | multipart `files` | 201 attachment metadata; files are read-only context for the agent |
| `POST /grill/sessions/{session_id}/stop` | — | stops the active SDK turn |
| `GET /grill/sessions/{session_id}/events?after_seq=` | — | resumable server-sent `grill_event` events |
| `GET /grill/documents` | — | current project documents, read from the active session worktree when available |
| `GET /grill/documents/content?path=` | — | document content in the active session, or 404 |
| `GET /grill/sessions/{session_id}/documents` | — | documents in that session's worktree |
| `GET /grill/sessions/{session_id}/documents/content?path=` | — | one document from that session's worktree |

`custom_document_paths` is an optional list of unique paths relative to `.intention/`; every path
must be in the shipped template catalog. Omitted or `null` uses the named preset's included paths;
`[]` is an explicit empty Custom selection. Session responses return `custom_document_paths`
(`null` for a named preset) and effective `document_paths`. On PATCH, omit this field to clear a
previous Custom selection and restore the named preset defaults. In Optional coverage, included
paths are priorities and other documents remain available. In Mandatory coverage, exactly the
included paths are required; not-included paths are not required but may be created when useful.
Changing guidance never deletes existing files. A new session archives the previous active
session and creates a separate worktree from the repo's default branch. The client should
inspect document content through the Grill document routes rather than treating a session as
a workflow run.

```bash
API=http://127.0.0.1:8765
curl -s -X POST $API/repos/shop/grill/sessions \
  -H 'content-type: application/json' \
  -d '{"intention": "A wishlist service for our shop", "preset": "shipped-defaults"}'
curl -s $API/repos/shop/grill | jq '.session, .spend_usd'
```

`POST /repos/{repo}/builds` remains `{spec, workflow?, feature?, inputs?}` and starts a
workflow run; see [Work items](#work-items).

## Example: a run with a review gate

```mermaid
sequenceDiagram
  participant You
  participant Server as Stedra server
  You->>Server: POST /repos/shop/runs
  Server-->>You: run_id
  Note over Server: specify runs, then pauses
  You->>Server: GET /runs/{run}
  Server-->>You: paused, waiting at review-spec
  You->>Server: POST /runs/{run}/gates/review-spec
  Note over Server: The run continues
  You->>Server: GET /costs?run={run}
```

```bash
API=http://127.0.0.1:8765

curl -s -X POST $API/repos -H 'content-type: application/json' \
  -d '{"path": "/work/shop"}'

RUN=$(curl -s -X POST $API/repos/shop/runs -H 'content-type: application/json' \
  -d '{"workflow": "full-cycle", "inputs": {"spec": "Wishlist for signed-in users"}}' \
  | jq -r .run_id)

curl -s $API/runs/$RUN | jq '{status, waiting}'
# {"status": "paused", "waiting": {"step_id": "review-spec", "message": "Review ...",
#  "options": ["approve", "reject"], ...}}

curl -s -X POST $API/runs/$RUN/gates/review-spec -H 'content-type: application/json' \
  -d '{"choice": "approve"}'

curl -s "$API/costs?run=$RUN&group_by=step" | jq '.groups[] | {key, cost_usd, changes}'
```

## Events

Each line of a run's event log is an event with a `type` (`run_started`, `step_started`,
`engine_event`, `hook_finished`, `gate_waiting`, `step_finished`, `run_paused`,
`run_finished`, …) and a `seq`, its position in the log.

- **Paged:** `GET /runs/{run}/events?after=<seq>&limit=500` returns
  `{run_id, events, next}`; pass `next` as `after` to continue.
- **Live:** `GET /runs/{run}/events?stream=true` is a Server-Sent Events stream. Each
  message has `id: <seq>`, `event: <type>` and the event as JSON in `data`. It ends with an
  `end` event once the run completes, pauses, fails or aborts; reconnect after a resume.
  Reconnecting with `Last-Event-ID` (or `after`) continues where you left off. A comment
  line is sent every 15 seconds when nothing happens.

```bash
curl -N "$API/runs/$RUN/events?stream=true"
```

Steps of a called workflow (`type: workflow`) are logged in that child run's own log; its
id is in `children` of `GET /runs/{run}`.
