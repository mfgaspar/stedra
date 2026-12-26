# Secure environment architecture

This document describes how to run a Stedra server and its coding agents on infrastructure that
is reachable from the internet, for a small, known group of users. It is a target architecture:
the [gap analysis](#8-gap-analysis-against-the-current-implementation) says what the current
code already supports, what can be done with configuration alone, and what still has to be
built. Read it with [Deploying the server](deploy.md), which covers the mechanics of the shipped
Docker Compose, Kubernetes and Helm deployments.

**In short:**

- Two isolated trust zones: the **server zone** (Stedra API, Dex, the store, Git, credentials)
  and the **agent zone** (coding engines and every command that runs repository code).
- **Nothing is published to the internet.** Users, the server and the agents meet on a
  private [Tailscale](https://tailscale.com) tailnet; access is granted by identity-based ACLs.
  No public IP, no open inbound port, no Tailscale Funnel.
- The agent zone can open connections **only to the Stedra server**. Model APIs, package
  registries and Git are reached through gateways the server zone runs and controls.
- Two independent authentication layers: the tailnet admits a device and user; Stedra then
  requires an OIDC sign-in (Dex in front of the company identity provider, with MFA).
- Agents never hold the server's Admin token, the database, other projects' files or, where
  the engine allows it, the model provider's API key.

## 1. Scope and threat model

### Assumptions

- A handful of users (a team, not the public), all of whom have a company identity.
- The machines run on a cloud provider or a hosted server, so the hosts themselves have an
  internet connection, but the service must not be discoverable or reachable from it.
- Repositories may be private and commercially sensitive.
- Coding agents execute tools, shell commands and tests chosen by a model. A model's choices
  can be steered by any text it reads: the repository, issue text, a dependency's README, a web
  page. **Treat everything that runs in the agent zone as untrusted code.**

### What we protect

| Asset | Where it lives | Why it matters |
| --- | --- | --- |
| Source code of registered repositories | Server zone (`/data/repos`), checked out per run in the agent zone | Confidentiality and integrity of the product |
| Model provider keys, `GH_TOKEN`, backlog credentials, and optional local provider CLI sessions | Server zone secrets or same-host CLI stores | Spend, and access to the Git host and backlogs |
| `STEDRA_API_TOKEN` (acts as an Admin) | Server zone secrets | Full control of the server |
| The store: SQLite database, audit trail, transcripts | Server zone (`/data`) | Integrity of records and gate decisions |
| Identities and sessions | Company IdP, Dex | Who may approve gates and administer projects |

### Threats we design against

1. **Internet attacker** scanning for exposed services or attacking the sign-in page.
2. **Compromised or prompt-injected agent** trying to exfiltrate code or secrets, reach other
   systems (cloud metadata, internal networks), tamper with the store or other projects, or
   escalate onto the server.
3. **Malicious dependency or test code** executed by `npm install`, `pytest`, a hook or a
   workflow shell step.
4. **Stolen user device or token.**
5. **Supply chain**: engine CLIs installed at their latest version at image build time.

Out of scope: a malicious tailnet administrator, a compromised identity provider, and
compromise of the model providers themselves.

## 2. Principles

1. **Zero inbound exposure.** No port of either zone is reachable from the internet. Remote
   access is an outbound, authenticated, encrypted overlay network.
2. **Identity at every hop.** The network admits identities, not IP ranges; the application
   admits signed-in users; each agent job carries its own short-lived, narrowly scoped token.
3. **Default-deny egress for agents.** The agent zone talks to one destination, the Stedra
   server. Everything else is refused at the host firewall, not only by policy inside the VM.
4. **Ephemeral, per-run sandboxes.** Each run gets a fresh, disposable environment that holds
   only that run's worktree and is destroyed afterwards.
5. **Secrets stay in the server zone.** Agents get capabilities (a gateway URL, a scoped job
   token), not credentials.
6. **Pull, don't push.** Agents fetch work from the server. The server never needs to open a
   connection into the agent zone, so the agent zone has no listening service either.
7. **Defense in depth.** Every boundary is enforced twice: once by Tailscale ACLs and once by
   a host or cloud firewall, so a single misconfiguration does not open the system.

## 3. Architecture overview

Two zones that share only one door, reached over a private network:

```mermaid
flowchart LR
  Users["Your devices"] -->|private tailnet| Server["Server zone<br/>API, sign-in, data, keys"]
  Agents["Agent zone<br/>coding agents, tests"] -->|claims jobs| Server
  Server -->|through gateways| Out["Models, packages, Git"]
```

In detail:

```mermaid
flowchart TB
    subgraph Users["User devices (tailnet: group:stedra-users)"]
        Web["Browser: Stedra web app"]
        Desk["Stedra desktop app"]
    end

    subgraph TS["Tailscale control plane"]
        ACL["ACL / grants policy<br/>Device approval, tailnet lock"]
    end

    subgraph ServerZone["Server zone (tag:stedra-server)"]
        Serve["tailscale serve :443<br/>(TLS, tailnet only)"]
        API["Stedra API + scheduler<br/>127.0.0.1:8765"]
        Dex["Dex OIDC<br/>127.0.0.1:5556"]
        Store[("Store /data<br/>SQLite, repos, transcripts")]
        GitSrv["Git endpoint<br/>(per-job scoped)"]
        LLM["Model gateway<br/>(injects provider keys)"]
        Pkg["Package proxy / mirror<br/>(allow-listed registries)"]
        Secrets["Secrets<br/>(provider keys, GH_TOKEN,<br/>API token)"]
        LocalCLI["Optional provider CLI sessions<br/>(local server host only)"]
        Serve --> API
        Serve --> Dex
        API --> Store
        API --> GitSrv
        LLM --> Secrets
        API --> Secrets
        API -. "local CLI auth only" .-> LocalCLI
    end

    subgraph AgentZone["Agent zone (tag:stedra-agent)"]
        Runner["Runner<br/>(outbound only)"]
        subgraph Sandbox["Per-run microVM / sandbox"]
            Engine["Coding engine CLI<br/>Claude, Copilot, Codex, Cursor, Antigravity"]
            Shell["Shell steps, hooks, tests"]
            WT["Run worktree"]
        end
        Runner --> Sandbox
    end

    IdP["Company IdP<br/>(Entra ID, MFA)"]
    Providers["Model providers"]
    Registries["npm, PyPI, ..."]
    GitHost["Git host"]

    Web -->|"WireGuard via tailnet"| Serve
    Desk -->|"WireGuard via tailnet"| Serve
    Runner -->|"claim jobs, stream events"| Serve
    Engine -->|"model calls"| Serve
    Shell -->|"packages"| Serve
    Dex -->|"OIDC"| IdP
    LLM -->|"HTTPS"| Providers
    Pkg -->|"HTTPS"| Registries
    API -->|"clone, fetch, push, PRs"| GitHost
    ACL -.->|"policy"| ServerZone
    ACL -.->|"policy"| AgentZone
    ACL -.->|"policy"| Users
```

`tailscale serve` on the server host terminates TLS with the tailnet's certificate for
`stedra.<tailnet>.ts.net` and routes paths to local services: `/` and the API to the Stedra
API, `/dex` to Dex, `/llm/` to the model gateway, `/pkg/` to the package proxy, `/git/` to the
Git endpoint. Every service listens on `127.0.0.1` only.

For local development, the Stedra server may use a provider CLI login stored on that same
host. The web or desktop client never reads or forwards those credentials. Remote servers should
use server-side secrets instead; a CLI login on the user's device is not available across the
network boundary.

### Physical layout

**Recommended: two hosts, two networks.** One VM for the server zone and one (or more) for the
agent zone, in separate subnets or virtual networks, with no public IP on either. The cloud
firewall (for example an Azure Network Security Group) on each allows outbound UDP 41641 and
TCP 443 only, for Tailscale's own coordination, DERP relays and peer traffic, and no inbound
rule at all. Tailscale then carries the only traffic between them.

**Minimum: one host.** If only one machine is available, run the server zone in a container and
each agent run in a hardware-isolated sandbox ([Kata Containers](https://katacontainers.io),
[Firecracker](https://firecracker-microvm.github.io) or [gVisor](https://gvisor.dev)) on a
separate network namespace whose only route is to the server's tailnet address. This keeps the
logical zones but shares a kernel or hypervisor; it is weaker and should be treated as a
stepping stone.

## 4. Network: the tailnet

### Why Tailscale

For a few known users, an overlay network is a better fit than a hardened public endpoint:

- Nothing is listening on the internet, so there is nothing to scan, brute-force or exploit
  pre-authentication. Connections are WireGuard, end to end.
- Membership comes from the company IdP (SSO with MFA), so leaving the company removes access.
- ACLs are expressed by user, group and tag, and are versioned as one policy file.
- `tailscale serve` provides valid TLS certificates without a public DNS record or a public
  certificate authority challenge against an exposed host.
- Works through NAT for laptops, phones (the responsive mobile companion) and cloud VMs.

### Tailnet settings

| Setting | Value | Reason |
| --- | --- | --- |
| Identity provider | Company SSO (Microsoft Entra ID / Okta / Google Workspace) with MFA | Same identity as Stedra sign-in |
| Device approval | On | A new device needs an admin's approval before it joins |
| [Tailnet lock](https://tailscale.com/kb/1226/tailnet-lock) | On, signing keys held by two admins | The coordination server alone cannot add nodes |
| Key expiry | On for user devices (for example 30 days); off only for the server node | Stolen devices age out |
| Funnel | **Disabled in the policy** (no `funnel` node attribute) | Nothing is published to the internet |
| Agent nodes | Joined with **ephemeral, pre-authorized, tagged** auth keys (`tag:stedra-agent`) | Nodes vanish when they go offline; tags, not a person, own them |
| Server node | Tagged `tag:stedra-server` | Access to it is granted by tag, not by who installed it |
| MagicDNS | On | The certificate and URLs use `stedra.<tailnet>.ts.net` |
| Tailscale SSH | On for the server and agent hosts, `check` mode, `group:stedra-admins` only | Admin shell access without an SSH port; re-authenticates periodically |
| Logging | Network flow logs and configuration audit logs on, streamed to the SIEM | Who reached what |

### Policy

The policy below grants exactly the flows in the [communication matrix](#communication-matrix).
Because Tailscale denies by default, no flow that is not listed is possible. Agents can reach
the server on 443 and nothing else; nothing can reach an agent.

```jsonc
{
  "groups": {
    "group:stedra-users":  ["alice@example.com", "bob@example.com"],
    "group:stedra-admins": ["alice@example.com"]
  },

  "tagOwners": {
    "tag:stedra-server": ["group:stedra-admins"],
    "tag:stedra-agent":  ["group:stedra-admins"]
  },

  "grants": [
    // people use the web and desktop apps (API, Dex sign-in)
    { "src": ["group:stedra-users"],  "dst": ["tag:stedra-server"], "ip": ["tcp:443"] },

    // agents claim jobs, call the model gateway, fetch packages and Git: one port, one host
    { "src": ["tag:stedra-agent"],    "dst": ["tag:stedra-server"], "ip": ["tcp:443"] }

    // deliberately absent: anything -> tag:stedra-agent, agent -> agent,
    // server -> users, and any route to the internet through an exit node
  ],

  "ssh": [
    {
      "action": "check",
      "src":    ["group:stedra-admins"],
      "dst":    ["tag:stedra-server", "tag:stedra-agent"],
      "users":  ["ops"]
    }
  ],

  "nodeAttrs": [],          // no "funnel" attribute: Funnel cannot be turned on
  "autoApprovers": {},      // no auto-approved subnet routes or exit nodes

  "tests": [
    { "src": "alice@example.com", "accept": ["tag:stedra-server:443"], "deny": ["tag:stedra-agent:22"] },
    { "src": "tag:stedra-agent",  "accept": ["tag:stedra-server:443"], "deny": ["tag:stedra-server:22", "tag:stedra-agent:443"] }
  ]
}
```

Keep the policy in Git, change it by pull request and apply it with the Tailscale GitOps action
so that the `tests` block runs on every change.

### Communication matrix

| From | To | Port | Carried over | Authentication | Purpose |
| --- | --- | --- | --- | --- | --- |
| User device | Server `/`, `/repos`, ... | 443 | Tailnet, TLS | Tailnet identity + Dex ID token | App and API |
| User device | Server `/dex` | 443 | Tailnet, TLS | Tailnet identity, then IdP SSO + MFA | Sign-in |
| Runner | Server `/runners/...` | 443 | Tailnet, TLS | Runner credential, then per-job token | Claim jobs, stream events, report results |
| Sandbox | Server `/git/...` | 443 | Tailnet, TLS | Per-job token | Fetch the base, push the run's branch only |
| Sandbox | Server `/llm/...` | 443 | Tailnet, TLS | Per-job token | Model calls (gateway adds the provider key) |
| Sandbox | Server `/pkg/...` | 443 | Tailnet, TLS | Per-job token | Allow-listed package registries |
| Server: Dex | Company IdP | 443 | Internet, TLS | OIDC client secret | Upstream sign-in |
| Server: model gateway | Model providers | 443 | Internet, TLS | Provider API keys | Model traffic |
| Server: package proxy | Registries | 443 | Internet, TLS | none or registry token | Packages |
| Server: API | Git host, backlogs, webhooks | 443 | Internet, TLS | `GH_TOKEN`, backlog tokens | Clone, push, PRs, import, notifications |
| Admin | Any Stedra host | 22 (Tailscale SSH) | Tailnet | Tailscale SSH `check` | Operations |

The server zone's own egress is also restricted, by the cloud firewall or an egress proxy, to
the destinations in the last four rows plus Tailscale's coordination and DERP servers and the
OS package mirror.

## 5. Server zone

### Components

- **Stedra API and scheduler** (`sted serve`), bound to `127.0.0.1:8765` with
  `server.host: 127.0.0.1`. Exactly one replica, as today. It owns the store, gates, audit,
  Git operations against the Git host, PRs, webhooks and backlog imports. With the runner split
  it **schedules** engine and shell work but no longer **executes** it.
- **Dex**, bound to `127.0.0.1:5556`, issuer `https://stedra.<tailnet>.ts.net/dex`. The
  password database is disabled (`enablePasswordDB: false`, no `staticPasswords`); the only
  connector is the company IdP (`oidc` or `microsoft` type) returning groups, and MFA is
  enforced by the IdP's conditional access policy.
- **Git endpoint**: a smart-HTTP Git service in front of the server's bare repositories that
  authorizes each request against the job token: read the run's base commit, push only to that
  run's branch (`refs/heads/<feature branch>`), no tags, no force-push to anything else.
- **Model gateway**: a TLS-terminating reverse proxy (for example
  [LiteLLM](https://docs.litellm.ai) or an Envoy/nginx route per provider) that accepts the
  per-job token, swaps it for the real provider key, enforces per-run spend and rate limits and
  logs request metadata. Engines that accept a custom base URL point at it
  (`ANTHROPIC_BASE_URL` for Claude Code, a custom `model_providers` entry for Codex). Engines
  that do not are given an `HTTPS_PROXY` to a forward proxy in the server zone that allows only
  their provider's hostnames; those engines must then hold a provider key, which should be a
  dedicated, spend-capped key for the agent zone only.
- **Package proxy**: a caching mirror or allow-listing proxy for the registries projects need
  (Verdaccio, devpi, Artifactory, Nexus or a forward proxy with a host allow-list). Agents set
  `npm_config_registry`, `PIP_INDEX_URL`, `UV_INDEX_URL`, and so on, to `/pkg/...`.
- **Secrets**: provider keys, `GH_TOKEN`, backlog tokens, Dex connector secret and
  `STEDRA_API_TOKEN` in a secret manager (Azure Key Vault, or Kubernetes Secrets with
  encryption at rest), loaded into the server zone processes only.

### Hardening

- Host firewall (nftables or the cloud firewall): **inbound** allow only on `tailscale0`, only
  TCP 443 (and 22 for Tailscale SSH, which is handled by `tailscaled`); drop everything on the
  physical interface. **Outbound** as listed above.
- The container runs as the existing non-root user (uid 10001), with a read-only root
  filesystem, `/data` as the only writable volume, `no-new-privileges`, all capabilities
  dropped.
- Pin images by digest and pin engine CLI versions in the image (the `Dockerfile` currently
  installs each CLI's latest version at build time). Rebuild on a schedule, scan the image,
  and roll forward deliberately.
- Encrypt `/data` at rest (managed disk encryption) and its backups; test restores.
- `STEDRA_API_TOKEN` is for break-glass and automation only: keep it in the secret manager,
  never in a shell history or a client, and rotate it on any suspicion (see
  [Rotating secrets](deploy.md#rotating-secrets)).
- `server.cors_origins` lists only the tailnet origin of the web app. Remove the `localhost`
  origins used for development.
- Turn on the optional OpenTelemetry export and ship server logs, Dex logs, gateway logs and
  Tailscale flow logs to one place, alongside Stedra's own audit trail.

## 6. Agent zone

### Runner and job lifecycle

The runner is a small, unprivileged daemon on each agent host. It makes outbound calls only,
like a self-hosted CI runner, and starts one sandbox per job.

```mermaid
sequenceDiagram
    autonumber
    participant U as Reviewer
    participant S as Stedra server
    participant R as Runner (agent host)
    participant X as Run sandbox
    participant G as Model gateway (server zone)

    R->>S: Register once (one-time registration token, tailnet identity tag:stedra-agent)
    S-->>R: Runner credential (bound to the node)
    loop Long poll
        R->>S: Claim job (runner credential)
    end
    S-->>R: Job: step spec, base commit, engine, limits, job token (expires, one run)
    R->>X: Create fresh microVM, inject job token and gateway URLs only
    X->>S: git fetch base (job token)
    X->>G: Model calls (job token, gateway adds provider key)
    X->>S: Packages via /pkg (job token)
    X->>S: Stream engine events and transcript
    X->>S: git push run branch (job token, branch-scoped)
    X-->>R: Exit status
    R->>S: Report result, release job
    R->>X: Destroy sandbox and its disk
    S->>U: Gate: review changes, evidence and cost
    U->>S: Approve or reject (OIDC session)
```

The job token is minted by the server for one step execution: it names the run, the repository
and the branch it may push, the gateways it may use and a spend budget, and it expires when the
step's time limit does. The server revokes it when the step ends, fails or is aborted. A token
taken out of a sandbox is therefore worth one branch of one project for a short time.

The server treats everything that comes back as untrusted input: it validates event payloads,
caps sizes, reads changed files from the pushed branch itself rather than trusting a reported
list, and never executes pushed content on the server. Gates, merges, PR creation and webhooks
stay on the server and act only on records the server verified.

### Sandbox hardening

- **Isolation**: one microVM per job (Firecracker, Kata Containers or Cloud Hypervisor), or at
  least gVisor. Not a plain container on the server's kernel. No Docker socket, no host mounts
  other than the job's scratch disk.
- **Ephemeral**: created from a pinned, signed image; destroyed with its disk after the job.
  Nothing persists between runs, so a compromised run cannot poison the next one.
- **Contents**: the engine CLIs, Git, language toolchains and the run's worktree. Not the
  store, not `config.yml`, not other projects' repositories or worktrees, not the Stedra
  server code's data.
- **Environment**: an explicit allow-list: `STEDRA_RUN_ID`, `STEDRA_REPO`,
  `STEDRA_FEATURE`, the job token, the gateway and package proxy URLs, the Git identity. No
  inherited server environment.
- **Process**: non-root user, read-only root filesystem except the worktree and a temp
  directory, `no-new-privileges`, seccomp default profile, all capabilities dropped.
- **Resources**: CPU, memory, disk, process count and wall-clock limits per job, in addition
  to Stedra's own turn and cost limits.
- **Engine permissions**: inside a sandbox like this the sandbox is the security boundary, so
  permissive engine modes (Copilot `allow-all`, Antigravity `skip`, Codex `workspace-write`
  with network) are acceptable. Use `disallowed_tools` for anything that should never happen
  regardless, such as reading outside the worktree.

### Egress enforcement

Tailscale ACLs stop the agent reaching other tailnet nodes, but an agent host still has an
internet route for Tailscale itself. Close it at the host firewall, outside the sandbox, where
the job cannot change it:

```nft
# /etc/nftables.conf on an agent host (sketch)
table inet stedra {
  chain output {
    type filter hook output priority 0; policy drop;
    oif "lo" accept
    ct state established,related accept
    # Tailscale's own transport: coordination, DERP and WireGuard peers
    udp dport 41641 accept
    tcp dport 443 meta skuid "root" accept   # tailscaled runs as root; sandboxes never do
    udp dport 3478 accept                     # STUN for NAT traversal
    # over the tailnet, only the Stedra server's tailnet address, only 443
    oifname "tailscale0" ip daddr <stedra-server-100.x.y.z> tcp dport 443 accept
    oifname "tailscale0" ip6 daddr <stedra-server-fd7a:...> tcp dport 443 accept
  }
  chain forward {
    type filter hook forward priority 0; policy drop;
    # sandbox interfaces may reach the Stedra server through tailscale0, nothing else
    iifname "fc-*" oifname "tailscale0" ip daddr <stedra-server-100.x.y.z> tcp dport 443 accept
    ct state established,related accept
  }
}
```

Also:

- Block the cloud metadata endpoint (`169.254.169.254`) for everything except the host agent
  that needs it, and give the agent hosts a cloud identity with no permissions.
- Resolve DNS for sandboxes with a resolver that answers only the server's MagicDNS name, so
  DNS cannot be used as a covert channel.
- Do not use an exit node or subnet router on agent hosts.

The matching cloud firewall rule (outbound UDP 41641 and TCP 443 to Tailscale's published
ranges only, if the provider supports it) gives a second, independent layer.

## 7. Authentication and authorization

```mermaid
flowchart LR
  Person["Person and device"] --> Net{"Tailnet<br/>company SSO + MFA"}
  Net --> Oidc{"Stedra sign-in<br/>Dex OIDC"}
  Oidc --> Role{"Project role"}
  Role --> Act["Action, audited"]
```

| Layer | Who | Mechanism | Notes |
| --- | --- | --- | --- |
| Network | People | Tailscale via company SSO + MFA, device approval, key expiry | Users outside `group:stedra-users` cannot reach the server at all |
| Network | Agents | Tagged, ephemeral, pre-authorized auth keys | Generated per agent host by an admin or the host's provisioning; short expiry |
| Application | People | Dex OIDC (PKCE) in front of the company IdP; `auth.issuer` set; password DB off | ID tokens are verified against the issuer's keys (`src/stedra/access/oidc.py`) |
| Application | People: roles | `admin_groups` from IdP groups; per-project roles (Superuser, ...) | Gates and administration follow the roles in [the app guide](app.md) |
| Application | Runners | Runner credential from a one-time registration token; bound to the node identity | Revocable per runner |
| Application | Jobs | Short-lived job token: one run, one branch, one budget | Used by Git, model gateway and package proxy |
| Application | Automation | `STEDRA_API_TOKEN` | Break-glass only; never given to agents or clients |

Optionally, the server can also check the `Tailscale-User-Login` header that `tailscale serve`
adds, and refuse requests whose tailnet user does not match the OIDC identity. This binds a
session to a device a user owns. It is defense in depth, not a replacement for OIDC, because
headers are only trustworthy for connections that really arrive through `tailscale serve`.

Sign-in URLs on the tailnet:

- Issuer: `https://stedra.<tailnet>.ts.net/dex` (set in `dex.yml` and `auth.issuer`).
- Web client `stedra-web`: redirect `https://stedra.<tailnet>.ts.net/callback`.
- Desktop client `stedra-desktop`: the fixed loopback callback, unchanged.

## 8. Gap analysis against the current implementation

What the code does today, checked against this architecture:

| # | Today | Risk | Needed |
| --- | --- | --- | --- |
| 1 | Engines and shell steps run as **child processes of the server**, in the same container, on the same `/data` volume (`src/stedra/engines/cli_agent.py`, `src/stedra/runner/steps/shell.py`). | A compromised run can read or change the SQLite store, audit trail, `config.yml` and other projects' repositories and worktrees. | The runner split in [section 6](#6-agent-zone): a runner protocol (register, claim, events, result), job tokens, and a Git endpoint. |
| 2 | Child processes get an **allow-listed environment** (`src/stedra/core/child_env.py`), and on Linux can't read the server's through `/proc`. An engine still holds its own provider key. | A prompt-injected tool call can read that key, and files of the server's user such as `config.yml`. | The model gateway (gap 4) and the runner split (gap 1). Keep the Admin token in the environment, not in `config.yml`. |
| 3 | Skills call the **local `sted` CLI**, which opens the store under `STEDRA_HOME` directly (`RunContext.env` in `src/stedra/runner/runner.py`). | Agents need write access to the store. | In the agent zone, the CLI talks to the server API with the job token instead of opening the store. |
| 4 | Engines reach model providers **directly** with keys in their environment. | Keys are exposed to agents; egress cannot be limited to the server. | Model gateway and package proxy; engine base-URL / proxy settings per engine. |
| 5 | The Docker Compose example ships a **placeholder Dex password** and enables the password DB. | Weak sign-in if exposed. | Configuration only: company IdP connector, `enablePasswordDB: false`. |
| 6 | One shared **Admin token** with no scopes or expiry. | High-value credential. | Configuration: keep it out of every client and agent. Code: scoped, expiring service tokens. |
| 7 | Engine CLIs are **pinned** by version and digest (`Dockerfile`, `deploy/engines`). | Pins go stale. | Update them deliberately ([Updating the engine CLIs](deploy.md#updating-the-engine-clis)). |
| 8 | Hooks, webhooks and PR steps run on the server. | Webhooks and PRs belong there; **hooks that run repository code** do not. | Hooks that execute commands move to the runner with shell steps. |

What is already in place and should be kept: OIDC verification with issuer, audience, key
rotation and refetch limits; per-project roles and admin groups; the audit trail; loopback
default bind with a warning when serving elsewhere without a token; HTTPS-only outbound URLs
for webhooks by default (`secure_outbound_url`), with a demo-only opt-in for literal loopback
HTTP; a Git credential helper that keeps `GH_TOKEN` out of `.git/config`; one feature per
branch and worktree.

## 9. Rollout plan

```mermaid
flowchart LR
  P1["Phase 1<br/>Private access and real sign-in<br/>configuration only"] --> P2["Phase 2<br/>Contain the agent on the server host<br/>small code changes"]
  P2 --> P3["Phase 3<br/>Separate agent zone<br/>the target"]
```

### Phase 1: private access and real sign-in (configuration only)

Gets the server off the internet and behind company identity, with no code change.

1. Create the server VM with no public IP; cloud firewall: no inbound, outbound to Tailscale,
   the IdP, model providers, registries and the Git host.
2. Join it to the tailnet as `tag:stedra-server`; apply the policy in
   [section 4](#policy) with device approval, tailnet lock and Funnel disabled.
3. Run the shipped Docker Compose deployment, still bound to `127.0.0.1`, and publish it with
   `tailscale serve --bg --https=443 http://127.0.0.1:8765` plus a `/dex` route to `:5556`.
4. Switch Dex to the company IdP connector, disable the password DB, set the tailnet issuer,
   redirect URIs and `cors_origins`. Make the first Admin through `admin_groups`.
5. Pin engine CLI versions; move secrets to the secret manager.

**Residual risk after phase 1:** agents still run inside the server zone (gaps 1 to 4). Use
only trusted repositories, keep engine keys spend-capped, and restrict the server container's
egress to the destinations above.

### Phase 2: contain the agent inside the server host (small code changes)

1. Allow-listed environment for engine and shell child processes (gap 2).
2. Model gateway and package proxy in the server zone; point engines at them (gap 4).
3. Run each engine and shell step in a per-run sandbox on the same host (gVisor or Kata) that
   mounts only that run's worktree, with egress only to the gateways.

### Phase 3: separate agent zone (the target)

1. Runner protocol, job tokens, Git endpoint and API-backed CLI for skills (gaps 1 and 3).
2. Dedicated agent host(s) as `tag:stedra-agent`, joined with ephemeral keys; host firewall as
   in [Egress enforcement](#egress-enforcement); one microVM per job.
3. Remove engine CLIs and provider keys from the server image.
4. Optional: bind OIDC sessions to the tailnet identity; scoped service tokens (gap 6).

## 10. If Tailscale is not an option

In order of preference:

1. **[Headscale](https://headscale.net)**: the same model with a self-hosted coordination
   server, when data sovereignty rules out Tailscale's SaaS control plane. Clients are the
   standard Tailscale clients; ACLs use the same policy format. Some features (for example
   tailnet lock, `tailscale serve` certificates) differ; check before relying on them.
2. **Identity-aware tunnel** such as Cloudflare Tunnel with Cloudflare Access (or an
   equivalent zero-trust access proxy): the server dials out, so there is still no inbound
   port, and the proxy requires SSO + MFA before any request reaches Stedra. Agents connect
   with service tokens through the same tunnel. Traffic is decrypted at the provider's edge,
   which some policies forbid.
3. **Plain WireGuard** with a small, static peer list: strong, but key distribution, revocation
   and ACLs are manual; reasonable for two or three fixed users.
4. **Public HTTPS reverse proxy** (last resort): a single 443 port with TLS, mutual TLS client
   certificates for every device and runner, IP allow-listing where possible, rate limiting and
   a WAF in front of Dex and the API. All other recommendations in this document still apply.

## 11. Residual risks

- **Exfiltration through allowed channels.** An agent can still send code to the model
  provider (that is how it works) and can encode data into model requests or pushed branches.
  The gateway's request logs, per-run spend limits and human review at gates reduce, but do
  not remove, this risk. Use providers and contracts that match the data's classification.
- **Malicious changes in the pushed branch.** Isolation protects the infrastructure, not the
  product. Reviews, CI and release controls remain required before anything ships.
- **Package proxy as a channel.** An allow-listed registry still serves arbitrary packages;
  prefer a curated mirror for sensitive projects.
- **Tailnet administration** is now a security-critical role: protect admin accounts with
  phishing-resistant MFA and keep tailnet lock keys with more than one person.
- **Single server instance.** The store is a single SQLite file on one volume: availability
  depends on that host and on tested backups.

## 12. Operations checklist

- [ ] No public IP or inbound cloud firewall rule on any Stedra host.
- [ ] Tailnet: SSO + MFA, device approval, tailnet lock, Funnel disabled, policy tests pass.
- [ ] Server services bound to `127.0.0.1`; `tailscale serve` is the only listener.
- [ ] Dex: company IdP connector, password DB disabled, issuer and redirect URIs on the tailnet name.
- [ ] `cors_origins` contains only the tailnet web origin.
- [ ] `STEDRA_API_TOKEN` in the secret manager only; rotation date recorded.
- [ ] Engine CLI versions and image digests pinned; image scanned.
- [ ] Agent hosts: default-deny egress at the host firewall, metadata endpoint blocked, no exit node.
- [ ] One ephemeral sandbox per job; environment allow-list; no store or other repositories mounted.
- [ ] Model gateway and package proxy enforce per-job tokens and spend limits.
- [ ] Logs from Stedra audit, server, Dex, gateways and Tailscale collected together.
- [ ] `/data` encrypted, backed up, restore tested.
- [ ] Quarterly: review tailnet members, Stedra roles and admin groups; rotate secrets.
