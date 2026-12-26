# Stedra Helm chart

Installs one Stedra server (one replica, one volume at `/data`) and, optionally, Dex.

```sh
helm dependency update deploy/helm/stedra        # first, always (see below)
helm install shop deploy/helm/stedra -n stedra --create-namespace \
  --set image.repository=ghcr.io/your-org/stedra-server --set image.tag=1.0.0 \
  --set secrets.apiToken=$(openssl rand -hex 32) \
  --set secrets.anthropicApiKey=... --set secrets.ghToken=... \
  --set auth.issuer=https://dex.example.com/dex \
  --set corsOrigins={https://shop.example.com} \
  --set ingress.enabled=true,ingress.host=shop.example.com \
  --set 'ingress.tls[0].secretName=shop-tls,ingress.tls[0].hosts[0]=shop.example.com'
```

- `helm dependency update` is required before `helm lint`, `helm template` and `helm install`,
  even with `dex.enabled=false`: Helm needs every dependency declared in `Chart.yaml` fetched
  into `charts/`. No `helm repo add` is needed, since the repository URL in `Chart.yaml`
  (`https://charts.dexidp.io`) is enough. It needs network access once. `charts/` and
  `Chart.lock` are generated and git-ignored; they are not committed.
- `secrets.apiToken` has no default: with neither it nor `secrets.existingSecret` the chart
  refuses to render. To keep tokens out of Helm values, create a Secret with the keys
  `STEDRA_API_TOKEN`, `ANTHROPIC_API_KEY`, `GH_TOKEN`, `GIT_USER_NAME`, `GIT_USER_EMAIL` and set
  `secrets.existingSecret`.
- `ingress.tls` is required with `ingress.enabled=true`: requests carry tokens, so the chart
  refuses to render an HTTP-only ingress. When a proxy in front of the ingress terminates TLS and
  refuses or redirects plain HTTP, set `ingress.tlsTerminatedUpstream=true` instead. ingress-nginx
  redirects HTTP to HTTPS once `tls` is set; for another controller set its redirect through
  `ingress.annotations`.
- `auth.issuer` is the public Dex URL (browsers and the pod both reach it). Leave it empty for
  token-only access. With `dex.enabled=true` the Dex subchart (version range `0.19.x`) is
  installed; configure it under `dex.config` and make its `issuer` equal `auth.issuer`.
- One release is one server. For several servers sharing one Dex, install one release per
  server and add each web origin to the Dex client; see `docs/deploy.md`.
- The data volume (database, audit, repos, runs) outlives the release: its claim carries
  `helm.sh/resource-policy: keep`, so `helm uninstall` leaves the `<release>-stedra-data`
  claim in place; delete it with `kubectl delete pvc` once you mean to. To mount a claim you manage, or the one an earlier release left, set
  `persistence.existingClaim=<name>`: the chart then creates no claim.
- `server.capacity` (default 3) is the server's starting capacity, written to `config.yml` as
  `server.capacity`. An Admin's change through `PUT /server/settings` takes precedence once
  made, and survives upgrades.
