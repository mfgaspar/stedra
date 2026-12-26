# Stedra server on Kubernetes

Plain manifests for the Stedra server plus [Dex](https://dexidp.io) for sign-in, applied with
Kustomize. They mirror `deploy/docker-compose`; for a templated install see `deploy/helm/stedra`.

## Install

1. Build the image from the repository `Dockerfile`, push it to a registry, and set `image:` in
   `stedra-deployment.yaml`.
2. Replace the example host names (`stedra.example.com`, `dex.example.com`) in
   `stedra-configmap.yaml`, `dex-configmap.yaml` and `ingress.yaml`; set the ingress class and
   TLS for your cluster.
3. Create the namespace and the Secret (it is not part of the kustomization on purpose):

   ```sh
   kubectl apply -f namespace.yaml
   cp stedra-secret.example.yaml stedra-secret.yaml     # keep it out of git; fill it in
   openssl rand -hex 32                                   # the value for STEDRA_API_TOKEN
   htpasswd -nBC 10 "" | tr -d ':\n'                     # DEX_ADMIN_PASSWORD_HASH (asks for the password)
   kubectl apply -f stedra-secret.yaml
   ```

   `STEDRA_API_TOKEN` is mandatory and has no default: the shared token acts as an Admin, and
   the pod does not start without the Secret. `DEX_ADMIN_PASSWORD_HASH` is mandatory too while
   Dex has its password user: Dex does not start without it. `ANTHROPIC_API_KEY` is for the Claude Code
   engine; `GH_TOKEN` is for the Copilot CLI and for cloning private GitHub repos.
4. `kubectl apply -k .`
5. `curl https://stedra.example.com/health`

## One issuer URL

Dex puts its issuer URL into every token and the server requires it to equal `auth.issuer`. In
Kubernetes the issuer is the public Dex URL, `https://dex.example.com/dex`, served by the
ingress. Browsers and the Stedra pod both reach it, so no network trick is needed (unlike the
Docker Compose setup). Keep `issuer` in `dex-configmap.yaml` and `auth.issuer` in
`stedra-configmap.yaml` identical, and add each web origin to `cors_origins` and each web
callback to the Dex client `redirectURIs`.

## Notes

- One server is one replica (`replicas: 1`, `strategy: Recreate`): the SQLite database and the
  scheduler have a single owner. The `ReadWriteOnce` PVC holds everything under `/data`.
- GitHub clones use a git credential helper (`GIT_CONFIG_*` env vars) that reads `$GH_TOKEN`
  when git asks. Kubernetes only expands `$(VAR)`, so the plain `$GH_TOKEN` in the manifest
  is passed through untouched.
- The pod runs as uid 10001 (`runAsNonRoot`, `fsGroup: 10001`).
- The Dex user `admin@example.com` has the password whose hash you put in the Secret. For a team,
  add a connector in `dex-configmap.yaml` and remove that user; see `docs/deploy.md` for the
  first Admin.
- The pod gets no ServiceAccount token (`automountServiceAccountToken: false`).
- Dex keeps its sqlite file on an `emptyDir`; people sign in again if its pod is rescheduled.
- Back up the PVC (volume snapshot, or `tar` from a pod that mounts it). See `docs/deploy.md`.
