import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig, devices } from '@playwright/test'

/**
 * `npm run test:e2e` starts both servers itself:
 *
 * 1. the demo server (`app/dev/demo_server.py --idle`, seeded into a fresh home under the OS
 *    temp dir, wiped at each start: about a minute; Playwright waits for its "Ready" line),
 *    on E2E_API_PORT (default 8767);
 * 2. a production build of the web app pointed at it (`VITE_STEDRA_SERVER`), served by
 *    `vite preview` on E2E_WEB_PORT (default 4173; the demo server's CORS list allows
 *    http://localhost:4173).
 *
 * Both are always started fresh (no reuse), because the tests change the seeded data (they
 * approve a gate). Stop anything already listening on those ports first.
 */
const API_PORT = Number(process.env.E2E_API_PORT ?? 8767)
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 4173)
const API_URL = `http://127.0.0.1:${API_PORT}`
const HOME = join(tmpdir(), `stedra-e2e-home-${API_PORT}`)

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: 'list',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      name: 'demo server',
      command: `rm -rf '${HOME}' && uv run python app/dev/demo_server.py --port ${API_PORT} --idle --home '${HOME}'`,
      cwd: '..',
      wait: { stdout: /Ready: http/ },
      timeout: 240_000,
      reuseExistingServer: false,
      stdout: 'ignore',
      stderr: 'pipe',
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
    },
    {
      name: 'web app',
      command: `npx vite build --outDir dist-e2e --logLevel warn && npx vite preview --outDir dist-e2e --port ${WEB_PORT} --strictPort`,
      env: { VITE_STEDRA_SERVER: API_URL },
      url: `http://localhost:${WEB_PORT}`,
      timeout: 120_000,
      reuseExistingServer: false,
    },
  ],
})
