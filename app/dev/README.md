# Demo server

`demo_server.py` serves the **real** Stedra API (`create_app`) with a scripted fake engine and
seeded data, so the app can be developed without Dex, Claude or Copilot.

It is the command line only; the parts are in `demo/`: `base.py` (repo names, spec markers, the
step context), `engine.py` (the fake engine and which script each skill gets), `features.py`
(feature and bug skills), `repos.py` (the two demo git repos and server config), and `seed.py`
(the work items it seeds).

```sh
uv run python app/dev/demo_server.py                 # prefers 8765, prints both actual ports
uv run python app/dev/demo_server.py --idle          # started items never finish (tests)
uv run python app/dev/demo_server.py --sample-data   # placeholder test scores
uv run python app/dev/demo_server.py --log-level debug  # verbose server logging
```

| flag | default | what it does |
|---|---|---|
| `--port N` | `8765` when serving; available port with `--seed-only` | preferred API port; if 8765 is occupied, the demo selects an available port. `0` explicitly requests an available port |
| `--host H` | `127.0.0.1` | address to bind |
| `--home DIR` | a temp dir | the `STEDRA_HOME` to use. A temp home is deleted on exit; a `--home` is kept, and when it already holds a `config.yml` it is served as it is (no new repos, no seeding) |
| `--no-seed` | off | register the repos (with settings and members) but create no work items |
| `--idle` | off | `[demo:slow]` items wait forever, so `started` items stay started |
| `--sample-data` | off | serve a placeholder test matrix on completed items, as `sted serve --sample-data`. It does not provide sample backlog issues. Current-branch Git assessments are available independently of this flag. On a kept `--home` it applies on every start (`server.sample_data` in its `config.yml` works too) |
| `--real-engines` | off | only `billing-engine-v2` and `payments-api` get the fake engine; any other repo registered in the home runs the real Claude / Copilot engines (the demo kit's `serve.sh` serves its `todo-lite` this way, from the home `setup.sh` seeded) |
| `--seed-only` | off | with `--home`: make the two demo repos and their seeded items there (replacing earlier ones; other repos are kept), then exit. Uses an available API port by default so an open app connected to port 8765 cannot attach to the temporary seeder. Nothing is left running or `auto`: the slow items stay `pending`, so serving that home later starts no run on its own. The demo kit's `setup.sh` uses it with `--real-engines` and `--sample-data` |
| `--log-level` | `warning` | Uvicorn log level: `critical`, `error`, `warning`, `info`, `debug`, or `trace`; use `--log-level debug` for verbose server logs |

Ctrl-C stops it. Seeding runs in the background once the server is up and takes about a minute;
it prints a table of keys and states, then `Ready`.

## What it sets up

- `config.yml`: `defaults.engine: fake`, `server.cors_origins` for `http://localhost:5173`,
  `http://127.0.0.1:5173` and `http://localhost:4173` (Vite dev and preview), notifications off.
  No `auth.issuer`, so there is no sign-in: every request acts as `local`, an Admin
  (`GET /server` says `auth.enabled: false`).
- Two git repos in `<home>/demo-repos/`, registered as projects:
    - `billing-engine-v2`: a small Python billing service (money, invoices, proration, tax,
    webhooks, unittest tests) in four commits, with a constitution, so the constitution step is
    skipped.
  - `payments-api`: a smaller one.
- Repo settings on both: `test_command: python3 -m unittest discover -q`,
  `default_engine: claude`. Server capacity 2 (set at the end of seeding).
- Members of `billing-engine-v2` added by email (pending, as nobody signs in):
  `ana.silva@example.com` (Tech lead) and `rui.costa@example.com` (Member);
  `ana.silva@example.com` is Superuser of `payments-api`.
- The fake engine is registered as `fake`, `claude` and `copilot`.

`billing-engine-v2` has a project-owned webhook integration named `Planning API`; the seeder
creates or updates it through the integrations API, not in `config.yml`. When serving, the demo
starts a deterministic fixture on an available loopback port and prints its URL. A demo-only
transport routes that integration's fixed `https://planning.example.test/api/issues` URL to the
fixture, which returns `PLN-1` (feature) and `PLN-2` (bug). This does not change production
HTTPS or outbound-address validation. `--seed-only` stores the project integration but does not
start the fixture. Reviews of imported issues in the two demo repos use the scripted engine and
return Ready without calling a live model, including with `--real-engines`. Ctrl-C closes both
listeners.

Only complete project connections appear as backlog sources. The cloud adapters are read-only,
use the supported Jira Cloud, Azure DevOps and GitHub API hosts, and return at most 500 items;
webhook connections require HTTPS, do not follow redirects, and are limited to 5 MiB and 500
items. Credentials are configured by environment-variable name (`secret_env`); the actual value
must be set in the server process environment. The retired `server.backlog_hooks` setting is
rejected at startup: remove it from `config.yml` and recreate each connection in that project's
settings.

## Seeded work items

| status | items (billing-engine-v2 unless noted) |
|---|---|
| `pending` | 2 manual (a feature and a bug), 2 `auto` (created last, when the slow runs fill both slots), 1 in payments-api |
| `started` | a feature in `implement` and a bug in `fix`, both `[demo:slow]` |
| `needs_attention` | 2 billing features at `clarify-gate`, one feature in each repo at `skills-gate` with 2 selectable skills, a feature and a bug whose engine failed, a payments-api bug at `review-assessment` |
| `stopped` | one paused by a person (`paused by local`), one aborted with a reason |
| `completed` | 2 features (one on copilot) and a bug, plus one in payments-api |
| `buggy` | a feature and a bug that fail at `converged-check` |

Priorities are mixed P0/P1/P2. The seeder approves the gates of items not meant to stop there
(with a note, so `work_item_gate` audit rows exist).

Without `--idle`, the slow items finish after 2 to 5 minutes; their slots then free up and the
scheduler starts the two `auto` items, which stop at their review gate.

## Steering the fake engine

Put a marker in a work item's spec (the engine sees it in the specify/assess prompt and then
reads it back from the feature's `spec.md` / `assessment.md`):

| marker | behaviour |
|---|---|
| (none) | converge and complete |
| `[demo:gate]` | nothing different in the engine; the seeder just doesn't answer the gate |
| `[demo:skills]` | the fake finder writes two published skill suggestions with package, purpose, source and install count; the seeder approves the earlier clarify gate, then leaves this item at `skills-gate` |
| `[demo:fail]` | the engine fails in `implement` (a bug: in `fix`) → `needs_attention` |
| `[demo:unconverged]` | a feature keeps an open task in `tasks.md`; a bug's regression test keeps failing → `buggy`. **Retry** converges |
| `[demo:slow]` | `implement` / `fix` takes 2 to 5 minutes of steady output (forever with `--idle`) |

Every feature run waits at `clarify-gate` and every bug run at `review-assessment` (that is the
real workflow): answer the gate from the app (the work item API no longer takes
`skip_clarify`; `sted run automated -i skip_clarify=true` still does). Each step streams a few messages, tool
calls (`Read`, `Grep`, `Bash`, `Write`, `Edit`) with outputs, writes files
(`specs/NNN-name/spec.md`, `plan.md`, `tasks.md`, code and tests) and reports usage
($0.02 to $0.40 per step), with 0.3 to 1.2 s pauses.

The skills gates are **Reconcile subscription webhook invoices** in `billing-engine-v2`
(Stripe integration and Python unittest) and **Idempotent payment webhook retries** in
`payments-api` (Stripe integration and OpenAPI contracts). Each starts with nothing checked:
select one or both to approve, or skip installation. Approval uses the real `npx skills add`
command for each selected package in that feature's worktree, so it needs Node.js and network
access; the demo fake engine does not simulate the install. Existing `--home` data is not
reseeded on ordinary restart; use a fresh demo home to see the new examples.

## Demo the Intention Foundation Grill

Open **Intention Foundation** from the `billing-engine-v2` project and start with an intention.
The fake engine runs a short scripted Grill (`demo/grill.py`): each turn settles one thing, writes
a Foundation document under `.intention/` and asks the next question as a card. Stedra then
regenerates `.intention/index.md`, the panel shows the "not on main yet" warning, and **Publish
to main** merges them. With `--real-engines` the Grill on any repo runs the real Claude or
Copilot SDK (the skill and templates are installed into its worktree).

The same session can be started and queried through the API (replace `PORT` with the printed
port):

```sh
B='http://127.0.0.1:PORT'
curl -s -X POST "$B/repos/billing-engine-v2/grill/sessions" \
  -H 'content-type: application/json' \
  -d '{"intention":"A service that helps finance teams issue invoices","preset":"shipped-defaults"}'
curl -s "$B/repos/billing-engine-v2/grill" | jq '.session, .events'
```

## Fixtures

`fixtures/` holds real responses from a seeded demo server with sample data on (paths under
the temp home are replaced with `/home/demo/.stedra`). To regenerate them:

```sh
uv run python app/dev/demo_server.py --idle --sample-data   # wait for "Ready"
uv run python app/dev/capture_fixtures.py --url 'http://127.0.0.1:PORT'
```

`sse-sample.txt` is the first 30 lines of `GET /runs/{run}/events?stream=true` for a started
run.
