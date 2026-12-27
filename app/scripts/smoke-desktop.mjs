import assert from 'node:assert/strict'
import { existsSync, readdirSync } from 'node:fs'
import path from 'node:path'
import asar from '@electron/asar'
import { _electron as electron, expect } from '@playwright/test'

const [executablePath, serverUrl] = process.argv.slice(2)
if (!executablePath || !serverUrl || !process.env.STEDRA_USER_DATA) {
  throw new Error('Usage: STEDRA_USER_DATA=<fresh profile> node smoke-desktop.mjs <app> <server URL>')
}

const resources = path.resolve(
  path.dirname(executablePath),
  process.platform === 'darwin' ? '../Resources' : 'resources',
)
const bundledServer = /(?:^|[\\/])(?:sted(?:\.exe)?|_internal)(?:[\\/]|$)/i
const archive = path.join(resources, 'app.asar')
assert(existsSync(archive), `Missing packaged renderer at ${archive}`)
for (const member of [...readdirSync(resources, { recursive: true }), ...asar.listPackage(archive)]) {
  assert(!bundledServer.test(member), `Desktop contains a bundled server: ${member}`)
}

const app = await electron.launch({
  executablePath,
  args: process.platform === 'linux' ? ['--no-sandbox'] : [],
})
try {
  const page = await app.firstWindow()
  await expect(page).toHaveURL(/^app:\/\/stedra\//)
  await expect(page.getByRole('heading', { name: 'Add your first server' })).toBeVisible()
  await page.getByLabel('Server URL').fill(serverUrl)
  await page.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Projects', exact: true })).toBeVisible()
  await expect(page.getByRole('list', { name: 'Projects' }).getByText('release-smoke', {
    exact: true,
  })).toBeVisible()
} finally {
  await app.close()
}
