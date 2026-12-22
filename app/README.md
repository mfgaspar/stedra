# Stedra app

The desktop (Electron) and web app for Stedra servers. See [docs/app.md](../docs/app.md) for
the screens, sign-in, several servers and what's sample or not built yet.

```sh
npm install
uv run python dev/demo_server.py                         # a seeded server, http://127.0.0.1:8765 (see dev/README.md)
VITE_COMPOSE_SERVER=http://127.0.0.1:8765 npm run dev    # web app, http://localhost:5173
npm run desktop:dev                                      # the desktop app over the dev server
npm run build                                            # web app -> dist/
npm run desktop:build                                    # desktop app, unpacked -> release/ (desktop:dist for installers)
npm test && npm run typecheck && npm run lint
npm run test:e2e                                         # Playwright; starts its own servers on 8767 and 4173
```

Code: `src/ui` (the Radix-based components, gallery at `/dev/ui` in `npm run dev`), `src/shell` (top bar,
switchers), `src/features/*` (one folder per screen), `src/api` (client, queries, servers and
sign-in), `electron/` (main process), `e2e/` (Playwright), `dev/` (demo server and fixtures).
