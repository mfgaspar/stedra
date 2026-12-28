# Stedra app

The desktop (Electron) and web app for Stedra servers. See [docs/app.md](../docs/app.md) for
the screens, sign-in, several servers and what's sample or not built yet.
The source-only iOS/Android hosted-web launcher is documented in [mobile/README.md](../mobile/README.md).

To install without a checkout, use the [prebuilt Desktop download](../docs/app.md#download-and-install).
It connects to a separately installed Stedra Server.

```sh
npm install
uv run python dev/demo_server.py                         # a seeded server, http://127.0.0.1:8765 (see dev/README.md)
VITE_STEDRA_SERVER=http://127.0.0.1:8765 npm run dev    # web app, http://localhost:5173
npm run desktop:dev                                      # the desktop app over the dev server
npm run build                                            # web app -> dist/
npm run desktop:build                                    # desktop app, unpacked -> release/ (desktop:dist for installers)
npm test && npm run typecheck && npm run lint
npm run test:e2e                                         # Playwright; starts its own servers on 8767 and 4173
```

Code: `src/ui` (the Radix-based components, gallery at `/dev/ui` in `npm run dev`), `src/shell` (top bar,
switchers), `src/features/*` (one folder per screen), `src/api` (client, queries, servers and
sign-in), `electron/` (main process), `e2e/` (Playwright), `dev/` (demo server and fixtures).

## Run and package from source

Everything runs from `app/` (`npm install` first).

```sh
# 1. a Stedra server to talk to: the demo server, seeded, no sign-in (see dev/README.md)
uv run python app/dev/demo_server.py            # from the repo root, http://127.0.0.1:8765

# 2. the web app in dev mode against it
cd app
VITE_STEDRA_SERVER=http://127.0.0.1:8765 npm run dev   # http://localhost:5173
```

`VITE_STEDRA_SERVER` only seeds the server list on first start; without it, the app opens on
Connect and you add the server's URL there. The demo server allows the origins
`http://localhost:5173`, `http://127.0.0.1:5173` and `http://localhost:4173`.

To try the app with a real project and coding engine instead of seeded data, follow the
[Todo Lite demo](dev/README.md).

| Command | What it does |
|---|---|
| `npm run dev` | web app with hot reload on `http://localhost:5173` |
| `npm run desktop:dev` | Vite plus Electron loading it (hot reload in the window) |
| `npm run desktop` | Electron against an already running `npm run dev` |
| `npm run build` | type-check and build the web app into `app/dist/` (static files, serve them from any web server; routes are client-side, so send unknown paths to `index.html`) |
| `npm run preview` | serve `app/dist/` on `http://localhost:4173` |
| `npm run desktop:build` | build and package the desktop app, unpacked, into `app/release/` |
| `npm run desktop:dist` | create the unsigned installer for the current desktop platform |

Installer formats:

- macOS: DMG and ZIP.

- Windows: NSIS.

- Linux: AppImage.

The packaged app loads its bundle over its own `app://stedra` protocol. `STEDRA_DEV_URL`
points Electron at another dev server, `STEDRA_USE_DIST=1` makes an unpackaged run use
`app/dist/`, and `STEDRA_USER_DATA` moves its data folder. The window's minimum size is
1024 px wide. The browser favicon, notification, and installer icons use the mark from
`design/brand/stedra-logo-vectorized.svg` (without its wordmark and tagline) on a rounded
cream tile.

On macOS, development runs use the Stedra Dock icon but may still be named Electron by
the Dock; packaged builds use the Stedra name. After changing the source logo, run
`npm run icons:generate` from `app/` to refresh `app/public/icon.svg` and
`app/build/icon.{png,icns,ico}`.

## Testing

From `app/`:

| Command | What it runs |
|---|---|
| `npm test` | unit and component tests (Vitest, Testing Library, MSW handlers built from real demo-server responses) |
| `npm run typecheck`, `npm run lint` | TypeScript and ESLint |
| `npm run test:e2e` | Playwright smoke tests in `app/e2e/` |

`npm run test:e2e` starts its own servers: the demo server with `--idle` on port 8767 (a fresh
home in the OS temp folder; seeding takes about a minute) and a build of the web app pointed at
it, served by `vite preview` on port 4173. Those ports must be free (`E2E_API_PORT` and
`E2E_WEB_PORT` change them; the demo server only allows `http://localhost:4173` as a preview
origin). It needs `uv` and the Playwright browser (`npx playwright install chromium`). The tests
check the dashboard counts and queue, approve a clarify gate from the quick review and see the
item move on, the current-branch assessment of a completed item without sample data,
the gate decision in the audit trail,
and the phone layout at 390 × 844.

## Design system

The look follows [`design/DESIGN.md`](../design/DESIGN.md): paper and ink colours, 1 px hairlines and no shadows, a
4 px radius on controls, Archivo for headings and prose, JetBrains Mono for controls, labels and
numbers, one primary button per row, red only for destructive actions and errors.

- **Tokens:** `app/src/styles/tokens.css` is the canonical token source, exposed to Tailwind v4
  by `@theme` in `globals.css` as utilities (`bg-paper`, `text-ink`, `border-line`, …).
- **Components:** `app/src/ui/` wraps Radix primitives (dialog, dropdown menu, select, tabs,
  tooltip, popover, toast, …) with our styling and CVA variants; import them from `@/ui`.
  `Tip` explains disabled controls.
- **Gallery:** `/dev/ui` shows every component and state (`http://localhost:5173/dev/ui`). It exists
  only in the dev server (`npm run dev`), not in production builds.
