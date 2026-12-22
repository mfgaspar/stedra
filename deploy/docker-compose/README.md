# Stedra server with Docker Compose

Runs the Stedra server (API, scheduler, Claude Code and Copilot CLIs) plus
[Dex](https://dexidp.io) for sign-in.

## Start

```sh
cd deploy/docker-compose
cp .env.example .env     # fill in ANTHROPIC_API_KEY, GH_TOKEN, COMPOSE_API_TOKEN, git identity
docker compose up -d --build
curl http://localhost:8765/health
```

All state (repos, runs, the database, config) lives in the `compose-data` volume, mounted at
`/data`. `compose-config.yml` is mounted read-only at `/data/config.yml`.

`COMPOSE_API_TOKEN` is mandatory: `docker compose up` stops if it is empty, because the shared
token acts as an Admin. Generate one with `openssl rand -hex 32`. Never reuse a sample value.

## Only on this machine

Both ports are published on `127.0.0.1` only (`127.0.0.1:5556` for Dex, `127.0.0.1:8765` for
the API): Dex ships with a placeholder password and the API accepts the shared Admin token, so
neither should be reachable from the network as is. To serve other machines, keep these
bindings and put a reverse proxy with TLS (Caddy, nginx, Traefik) on the host in front of
them, for example `https://stedra.example.com` to `127.0.0.1:8765` and
`https://stedra.example.com/dex` to `127.0.0.1:5556`. Then change `issuer` in `dex.yml` and
`auth.issuer` / `cors_origins` in `compose-config.yml` to the public URL, and change the
bundled password first (see below).

## One issuer URL

Dex puts its issuer URL into every token, and the server requires it to equal `auth.issuer`.
Browsers reach Dex at `http://localhost:5556/dex`, so that is the only issuer used. For the
server to reach Dex under the same URL, the `compose` service shares the `dex` service's
network namespace (`network_mode: "service:dex"`): `localhost:5556` is Dex for both. The
Stedra API port (8765) is therefore published on the `dex` service. Nothing needs adding to
`/etc/hosts`. If you serve this on a real host name, change `issuer` in `dex.yml` and
`auth.issuer` / `cors_origins` in `compose-config.yml` together.

## Sign in

Clients sign in to Dex (`http://localhost:5556/dex`) with the client ids `compose-desktop`
(public client, callback `http://127.0.0.1:53682/callback`; Dex matches redirect URIs
exactly, so the desktop app listens on that fixed port) or `compose-web` (`http://localhost:5173/callback`).

The bundled user is `admin@example.com` with the placeholder password `change-me-admin`.
**Change it before real use**: put a new bcrypt hash in `staticPasswords` in `dex.yml`
(`htpasswd -bnBC 10 "" 'new-password' | tr -d ':\n'`), then `docker compose restart dex`.
For a team, use a real connector (LDAP, GitHub or generic OIDC; commented examples are in
`dex.yml`).

## Add a repo and create the first work item

With the shared token (an Admin):

```sh
export API=http://localhost:8765 TOKEN=<COMPOSE_API_TOKEN from .env>
curl -s -X POST $API/repos -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"url": "https://github.com/your-org/shop.git", "name": "shop"}'
curl -s -X POST $API/repos/shop/work-items -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"type": "feature", "title": "Add a health banner", "spec": "Show server health in the header"}'
```

Private GitHub repos clone over HTTPS with `GH_TOKEN`. Git is set up (through `GIT_CONFIG_*`
environment variables in `docker-compose.yml`) with a credential helper that reads `$GH_TOKEN`
when git asks for credentials. A URL rewrite (`insteadOf`) was rejected because it puts the
token into URLs that show up in `git remote -v`, logs and error messages; with the helper the
token stays in the environment and never reaches `.git/config` on the volume. See
`docs/api.md` for the full API.

## The first Admin

Dex password users cannot carry a `groups` value, so nobody is an Admin by group yet. Either:

- use a connector that returns groups and add `compose-admins` to the person's groups, or
- use the shared token (it acts as `service`, an Admin). Make the first Superuser for the repo
  added above:

```sh
curl -s -X PUT $API/repos/shop/members/admin@example.com -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"role": "superuser"}'
```

The role binds when that person first signs in (Dex vouches for its password users' emails;
a connector must report `email_verified` for the role to bind).

## Back up

Everything is in `/data`. Stop writes (`docker compose stop compose`), then:

```sh
docker run --rm -v docker-compose_compose-data:/data -v "$PWD":/backup debian:12-slim \
  tar czf /backup/compose-data.tgz -C /data .
docker compose start compose
```

(The volume name is prefixed by the project directory name; see `docker volume ls`.) Also back
up the `dex-data` volume if you rely on Dex's stored sessions.
