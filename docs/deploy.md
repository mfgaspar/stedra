# Deploying the Stedra server

The server ships as one container image built from the repository `Dockerfile`: the API, the
scheduler and every engine's CLI (Claude Code, GitHub Copilot, OpenAI Codex, Cursor and
Antigravity, each the latest at build time; rebuild to update them). The image is: non-root
(uid 10001), port 8765, state under `/data`, `GET /health`. Each engine signs in from an
environment variable (see [Secrets each server needs](#secrets-each-server-needs)); set only
the ones for the engines you use.

```mermaid
flowchart LR
  People["Browser and desktop app"] -->|HTTPS| Server["Stedra server<br/>API, scheduler, agents"]
  People -->|Sign in| Dex["Dex"]
  Dex --> IdP["Your identity provider"]
  Server -.->|Checks tokens| Dex
  Server --> Data[("/data<br/>database, repos, runs")]
  Server --> Models["Model providers and Git host"]
```

Sign-in uses [Dex](https://dexidp.io); with no `auth.issuer` configured only the shared token
works.

| Target | Files | Guide |
| --- | --- | --- |
| Docker Compose | `deploy/docker-compose/` | `deploy/docker-compose/README.md` |
| Kubernetes | `deploy/kubernetes/` | `deploy/kubernetes/README.md` |
| Helm | `deploy/helm/stedra/` | `deploy/helm/stedra/README.md` |

Before making a server reachable by other machines, read the
[secure environment architecture](secure-environment.md): private access over Tailscale,
company sign-in, and keeping coding agents in a separate, egress-restricted zone.

## Docker Compose

```sh
cd deploy/docker-compose
cp .env.example .env     # ANTHROPIC_API_KEY, GH_TOKEN, STEDRA_API_TOKEN, git identity
docker compose up -d --build
```

Dex and the server share one network namespace so `http://localhost:5556/dex` is the same issuer
for browsers and the server.
Both ports are published on `127.0.0.1` only; to serve other machines, put a TLS reverse proxy
in front (see `deploy/docker-compose/README.md`).

## Kubernetes

```sh
kubectl apply -f deploy/kubernetes/namespace.yaml
kubectl apply -f stedra-secret.yaml        # from stedra-secret.example.yaml
kubectl apply -k deploy/kubernetes
```

The issuer is the public Dex URL (`https://dex.example.com/dex`, through the ingress), reached by
browsers and the pod alike, so no network trick is needed.

## Helm

```sh
helm dependency update deploy/helm/stedra   # always first; fetches the declared Dex dependency
helm install shop deploy/helm/stedra -n stedra --create-namespace -f my-values.yaml
```

`helm dependency update` is needed before lint, template and install even when Dex is off, because Helm requires every declared dependency to be fetched (the repository URL in `Chart.yaml` is enough; no `helm repo add`). Set `secrets.apiToken` (or `secrets.existingSecret`), `auth.issuer`, `corsOrigins` and the
ingress host. Enable the bundled Dex subchart with `dex.enabled=true`.

## Secrets each server needs

| Variable | Purpose |
| --- | --- |
| `STEDRA_API_TOKEN` | Required. The shared service token (acts as `service`, an Admin). Generate: `openssl rand -hex 32`. No default anywhere. |
| `ANTHROPIC_API_KEY` | The Claude Code engine. |
| `GH_TOKEN` | The Copilot CLI engine; also authenticates GitHub HTTPS clones through a git credential helper that reads it when git asks, so it never reaches `.git/config` or a URL. |
| `CURSOR_API_KEY` | The Cursor engine (a Cursor API key). |
| `CODEX_API_KEY` | The OpenAI Codex engine (an OpenAI API key). |
| `GEMINI_API_KEY` | The Antigravity engine, signed in with a Gemini API key. Antigravity reads the key only when its model provider is `gemini`, so also set `engines: {antigravity: {model_provider: gemini}}` in the server config (Helm: `engines` in the values). |
| `DEX_ADMIN_PASSWORD_HASH` | Kubernetes manifests only: the bcrypt hash for Dex's password user. Dex doesn't start without it. |
| `GIT_USER_NAME`, `GIT_USER_EMAIL` | Identity for commits the engines make. |

Workflow commands and engines don't inherit these: each engine gets its own key only. See
[the environment of a run](cli.md) for `STEDRA_ENV_PASSTHROUGH`, and `credentials` there for what
webhook steps and project integrations may use. They still run as the server's user, so they can
read files that user can read; [Secure environment](secure-environment.md) describes the separate
runner that closes this.

## Updating the engine CLIs

The image installs pinned releases and fails to build when a download doesn't match its digest.

- **Claude Code, Copilot, Codex**: change the versions in `deploy/engines/package.json`, then run
  `npm install --package-lock-only --ignore-scripts` in that folder and commit both files.
- **Cursor**: take the version from `https://cursor.com/install` and both digests from
  `https://downloads.cursor.com/lab/<version>/linux/<x64|arm64>/agent-cli-package.tar.gz.sha256`.
- **Antigravity**: take the version and digests from the `linux_amd64` and `linux_arm64` manifests
  that `https://antigravity.google/cli/install.sh` reads.

Set the Cursor and Antigravity values in the `Dockerfile`, build, and try a run before you publish.

## Rotating secrets

The server reads `STEDRA_API_TOKEN` and the engine keys from its environment when it starts, and Dex reads its config when it starts. A changed value takes effect only once
the container or pod restarts; a restart stops runs in flight (they show Needs Attention,
"interrupted by a server restart", and can be retried), so rotate between runs where you can.

```mermaid
flowchart LR
  New["Create the new value"] --> Set["Update the secret"]
  Set --> Restart["Restart"]
  Restart --> Test["Check a run"]
  Test --> Revoke["Revoke the old value"]
```

- **Shared API token** (`STEDRA_API_TOKEN`): generate a new one (`openssl rand -hex 32`),
  restart, then update every script and CLI that sends it. There is one token, so the old one
  stops working at the restart.
- **Engine keys** (`ANTHROPIC_API_KEY`, `GH_TOKEN`, `CURSOR_API_KEY`, `CODEX_API_KEY`,
  `GEMINI_API_KEY`): create the new key with the provider,
  restart, check a run, then revoke the old key. `GH_TOKEN` is read by the git credential
  helper when git asks, so nothing else (no `.git/config`, no remote URL) holds the old one.
- **Dex static password**: put a new bcrypt hash
  (`htpasswd -nBC 10 "" | tr -d ':\n'`) in `staticPasswords` (Compose, Helm) or in the Secret's
  `DEX_ADMIN_PASSWORD_HASH` (Kubernetes), then restart Dex.
- **Dex client secrets**: Stedra's own clients (`stedra-desktop`, `stedra-web`) are public and
  have none. A connector's `clientSecret` (GitHub, a company OIDC IdP, LDAP's `bindPW`) is
  rotated at that provider first, then in the Dex config, then Dex restarts. People already
  signed in keep their tokens until they expire. Dex rotates its own signing keys; the server
  fetches the new keys when a token names one it hasn't seen.

### Docker Compose

```sh
cd deploy/docker-compose
$EDITOR .env                                  # new STEDRA_API_TOKEN / ANTHROPIC_API_KEY / GH_TOKEN
docker compose up -d --force-recreate stedra # the container re-reads .env only when recreated
$EDITOR dex.yml                               # new static password hash or connector secret
docker compose restart dex
```

### Kubernetes

```sh
kubectl -n stedra edit secret stedra-secrets  # or re-apply your stedra-secret.yaml
kubectl -n stedra rollout restart deployment/stedra
kubectl -n stedra edit configmap dex           # connector secret (the password hash is in the Secret)
kubectl -n stedra rollout restart deployment/dex
```

A changed Secret or ConfigMap does not restart a pod by itself: environment variables are read
once, when the container starts, so always follow with `rollout restart`.

### Helm

When the chart creates the Secret (no `secrets.existingSecret`), change the value and upgrade:

```sh
helm upgrade shop deploy/helm/stedra -n stedra -f my-values.yaml --set secrets.apiToken=<new>
```

The Deployment carries a `checksum/secret` annotation (a hash of the chart's Secret), so a
changed secret value changes the pod template and `helm upgrade` restarts the pod. With
`secrets.existingSecret` the chart can't see your Secret's contents: update it yourself, then
`kubectl -n stedra rollout restart deployment/<release>-stedra`. For the Dex subchart, change
`dex.config` and `helm upgrade`; if the Dex pod keeps running the old config, restart it with
`kubectl -n stedra rollout restart deployment/<release>-dex`.

## Sign-in for the app

Dex needs two public clients, and the server must accept both as token audiences:

```yaml
# dex.yml
web:
  allowedOrigins: ["https://stedra.example.com"]    # the web app's origin (token call from the browser)
staticClients:
  - id: stedra-desktop        # the desktop app
    name: Stedra desktop
    public: true
    redirectURIs: [http://127.0.0.1:53682/callback, http://localhost:53682/callback]   # exact match
  - id: stedra-web            # the web app
    name: Stedra web
    public: true
    redirectURIs: [https://stedra.example.com/callback]

# the Stedra server's config.yml
auth:
  issuer: https://dex.example.com
  client_ids: [stedra-desktop, stedra-web]
  public_client_id: stedra-desktop
server:
  cors_origins: [https://stedra.example.com]    # the web app's origin
```

The ready-made configs in this guide already have both clients, with
`http://localhost:5173` as the web origin.

The app renews the id token with the refresh token. It asks for the scopes
`openid profile email groups offline_access`.

| | Desktop app | Web app |
|---|---|---|
| Server list | its data folder | `localStorage` |
| Tokens | encrypted with Electron `safeStorage` | `sessionStorage`, gone when the tab closes |
| Client id | the one `GET /server` names, `stedra-desktop` by default | `stedra-web`, or `VITE_OIDC_CLIENT_ID` at build time |
| Comes back to | `http://127.0.0.1:53682/callback` | `<web origin>/callback` |
| Needs `cors_origins` | no | yes, on every server it talks to |

The desktop port is fixed because Dex matches redirect addresses exactly.

## Several servers, one Dex

Run one Dex and one server per team or product: a Docker Compose project, or one Helm release
(and namespace) per server. All servers set the same `auth.issuer`. Add each server's web origin
to the Dex client (`stedra-web` redirect URI `https://<server>/callback`) and to that server's
`corsOrigins`. The desktop client (`stedra-desktop`) needs nothing extra. Each server has its own
`STEDRA_API_TOKEN`, repos, members and work items.

```mermaid
flowchart TB
  Dex["One Dex"] --- A["Server: shop<br/>its own data and token"]
  Dex --- B["Server: payments<br/>its own data and token"]
  Desktop["Desktop app"] --> A
  Desktop --> B
```

## One server is one replica

A server owns a SQLite database and a scheduler, so it runs as exactly one replica
(`replicas: 1`, `strategy: Recreate`) on one `ReadWriteOnce` volume. Scale by adding servers,
not replicas. Concurrent work is capped by capacity (default 3 work item runs). The starting value is
`server.capacity` in `config.yml` (the Helm value `server.capacity`); an Admin's change through
`PUT /server/settings` (see `docs/api.md`) takes precedence once made.

## Keep the data

The Helm chart's data claim is annotated `helm.sh/resource-policy: keep`: `helm uninstall`
leaves it (and the database, audit trail and repos on it) in place. Delete it with
`kubectl delete pvc <name>` only when you mean to drop the server's data. To install a release
on a claim you manage, or on the one an earlier release left behind, set
`persistence.existingClaim=<name>`; the chart then creates no claim of its own.

## The first Admin

Dex password users carry no groups, so nobody is an Admin by group yet. Use a connector that
returns groups and add `stedra-admins` to the person's groups, or use the shared token (an Admin)
to make the first Superuser for a repo: `PUT /repos/<repo>/members/<email>` with
`{"role": "superuser"}`.

## Back up

Everything is in `/data` (repos, runs, the database, config). Stop writes, then copy it:
snapshot the volume, or `tar` it from a pod or container that mounts it (for Docker Compose, see
`deploy/docker-compose/README.md`). Dex's own state matters only for stored sessions; static
clients and users live in its config.
