import { expect, test, type Page } from '@playwright/test'

async function installGrillLayoutTestServer(page: Page) {
  const apiUrl = `http://127.0.0.1:${process.env.E2E_API_PORT ?? '8767'}`
  await page.addInitScript((url) => {
    const server = {
      id: 'grill-layout-test',
      url,
      name: 'Layout test server',
      version: 'test',
      auth: { enabled: false, issuer: null, client_id: null },
    }
    localStorage.setItem('stedra.servers', JSON.stringify([server]))
    localStorage.setItem('stedra.activeServer', server.id)
  }, apiUrl)
}

test('project queue uses full width and guides an eligible row without an Action needed panel', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 738 })
  await page.goto('/p/billing-engine-v2')
  const queue = page.getByRole('table', { name: 'Work item queue' })
  await expect(queue).toBeVisible()
  await expect(page.getByRole('region', { name: 'Action needed' })).toHaveCount(0)
  expect((await page.getByRole('region', { name: 'Queue' }).boundingBox())!.width).toBeGreaterThan(1200)
  await expect(page.getByRole('switch', { name: /^Action needed \(\d+\)$/ })).toBeVisible()
  // Rows that need action sort first; Guide me is in the first such row's menu.
  const row = queue.locator('tr[data-key]', { has: page.getByRole('button', { name: /^(Review|Answer|Approve)/ }) }).first()
  await expect(row).toBeVisible()
  const key = (await row.getAttribute('data-key'))!
  await row.getByRole('button', { name: `More actions for ${key}` }).click()
  await page.getByRole('menuitem', { name: 'Guide me' }).click()
  await expect(page).toHaveURL(new RegExp(`/p/billing-engine-v2/items/${key}$`))
  await expect(page.getByRole('dialog')).toBeVisible()
})

test('a pending item can be archived and unarchived from the project queue', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 738 })
  await page.goto('/p/billing-engine-v2?status=pending')
  const queue = page.getByRole('table', { name: 'Work item queue' })
  const first = queue.locator('tr[data-key]').first()
  await expect(first).toBeVisible()
  const key = await first.getAttribute('data-key')
  await first.getByRole('button', { name: `More actions for ${key}` }).click()
  await page.getByRole('menuitem', { name: 'Archive' }).click()
  await expect(queue.locator(`tr[data-key="${key}"]`)).toHaveCount(0)
  await page.getByRole('button', { name: /^Archived/ }).click()
  const archived = queue.locator(`tr[data-key="${key}"]`)
  await expect(archived.getByRole('button', { name: `Unarchive ${key}` })).toBeVisible()
  await expect(archived.getByText('Was Pending')).toBeVisible()
  await archived.getByRole('button', { name: `Unarchive ${key}` }).click()
  await expect(archived.getByRole('button', { name: `Unarchive ${key}` })).toHaveCount(0)
  await expect(archived).toBeVisible()
})

test('Projects only scrolls the card list when it overflows the desktop window', async ({ page }) => {
  let expectedProjectCount = 0
  await page.route((url) => url.pathname.endsWith('/repos'), async (route) => {
    const response = await route.fetch()
    const repos = (await response.json()) as Array<{ id: string; [key: string]: unknown }>
    const duplicates = Array.from({ length: 8 }, (_, index) => ({
      ...repos[0],
      id: `${repos[0].id}-scroll-${index}`,
    }))
    expectedProjectCount = repos.length + duplicates.length
    await route.fulfill({ response, json: [...repos, ...duplicates] })
  })
  await page.goto('/')
  if (await page.getByLabel('Server URL').count()) {
    await page.getByLabel('Server URL').fill(`http://127.0.0.1:${process.env.E2E_API_PORT ?? '8767'}`)
    await page.getByRole('button', { name: 'Connect' }).click()
  }
  await expect(page.getByRole('heading', { level: 1, name: 'Projects' })).toBeVisible()
  await expect(page.getByRole('list', { name: 'Projects' }).locator(':scope > li')).toHaveCount(expectedProjectCount)

  const scrollState = await page.evaluate(() => {
    const main = document.querySelector('#main')!
    const documentScroller = document.scrollingElement!
    return {
      mainOverflowY: getComputedStyle(main).overflowY,
      documentClientHeight: documentScroller.clientHeight,
      documentScrollHeight: documentScroller.scrollHeight,
      innerScrollers: Array.from(main.querySelectorAll('*'))
        .filter((element) => ['auto', 'scroll'].includes(getComputedStyle(element).overflowY))
        .map((element) => ({
          tag: element.tagName,
          className: typeof element.className === 'string' ? element.className : '',
          clientHeight: element.clientHeight,
          scrollHeight: element.scrollHeight,
        })),
    }
  })
  console.log('Projects main scroll state:', scrollState)
  expect(scrollState.mainOverflowY).toBe('hidden')
  expect(scrollState.documentScrollHeight).toBeLessThanOrEqual(scrollState.documentClientHeight)
  expect(scrollState.innerScrollers).toHaveLength(1)
  expect(scrollState.innerScrollers[0].tag).toBe('UL')
  expect(scrollState.innerScrollers[0].scrollHeight).toBeGreaterThan(scrollState.innerScrollers[0].clientHeight)
})

test('project settings lets the page scroll to the bottom of the form', async ({ page }) => {
  await page.setViewportSize({ width: 1270, height: 738 })
  await page.goto('/p/billing-engine-v2/settings?tab=settings')

  const save = page.getByRole('button', { name: 'Save' })
  await expect(save).toBeVisible()
  const initialBox = await save.boundingBox()
  expect(initialBox).toBeTruthy()
  expect(initialBox!.y + initialBox!.height).toBeGreaterThan(738)

  const pageContent = page.locator('main > div').first()
  const scrollBefore = await pageContent.evaluate((element) => element.scrollTop)
  await pageContent.evaluate((element) => {
    element.scrollTop = element.scrollHeight
  })
  const scrollAfter = await pageContent.evaluate((element) => element.scrollTop)
  expect(scrollAfter).toBeGreaterThan(scrollBefore)

  const finalBox = await save.boundingBox()
  expect(finalBox).toBeTruthy()
  expect(finalBox!.y + finalBox!.height).toBeLessThanOrEqual(738)

  await page.setViewportSize({ width: 1270, height: 1100 })
  const fitsWithoutScrolling = await pageContent.evaluate((element) => element.scrollHeight <= element.clientHeight)
  expect(fitsWithoutScrolling).toBe(true)
})

test('project setup can scroll to the launch action in a short desktop window', async ({ page }) => {
  await page.setViewportSize({ width: 1270, height: 738 })
  await page.goto('/p/billing-engine-v2/setup')

  const launch = page.getByRole('button', { name: /Launch (Project Factory|without importing)/ })
  await expect(launch).toBeVisible()
  expect((await launch.boundingBox())!.y).toBeGreaterThan(738)

  const content = page.locator('main > div').first()
  await content.evaluate((element) => { element.scrollTop = element.scrollHeight })
  expect(await content.evaluate((element) => element.scrollTop)).toBeGreaterThan(0)
  expect((await launch.boundingBox())!.y + (await launch.boundingBox())!.height).toBeLessThanOrEqual(738)
})

test('server settings can scroll when the desktop window is short', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 640 })
  await page.goto('/settings')

  const roles = page.getByText('Each role includes the ones below it.')
  await expect(roles).toBeVisible()
  const content = page.locator('main > div').first()
  await content.evaluate((element) => { element.scrollTop = element.scrollHeight })
  expect(await content.evaluate((element) => element.scrollTop)).toBeGreaterThan(0)
  expect((await roles.boundingBox())!.y + (await roles.boundingBox())!.height).toBeLessThanOrEqual(640)
})

test('Intention & Foundation shows the conversation and document panel on desktop', async ({ page }) => {
  await installGrillLayoutTestServer(page)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/p/billing-engine-v2/foundation')

  await expect(page.getByRole('heading', { level: 1, name: 'Intention & Foundation' })).toBeVisible()
  await expect(page.getByRole('textbox', { name: 'Project intention' })).toBeVisible()
  const conversation = page.getByRole('region', { name: 'Intention & Foundation conversation' })
  const documents = page.getByRole('region', { name: 'Intention & Foundation documents' })
  await expect(conversation).toBeVisible()
  await expect(documents).toBeVisible()
  expect((await documents.boundingBox())!.x).toBeGreaterThan((await conversation.boundingBox())!.x)
})

test('Intention & Foundation keeps a long conversation, documents, and composer usable at narrow desktop width', async ({ page }) => {
  await installGrillLayoutTestServer(page)
  await page.setViewportSize({ width: 1440, height: 900 })

  const sessionId = 'grill-layout-narrow'
  await page.route('**/repos/billing-engine-v2/grill', (route) =>
    route.fulfill({
      json: {
        session: {
          id: sessionId,
          status: 'active',
          version: 1,
          intention: 'Build a billing engine',
          preset: 'shipped-defaults',
          preset_label: 'Shipped defaults',
          document_paths: ['goal/problem.md'],
          engine: 'copilot',
          model: 'test-model',
          branch: 'intention-foundation/grill-layout-narrow',
          created_at: '2026-12-08T10:00:00Z',
          archived_at: null,
        },
        turns: [],
        events: Array.from({ length: 12 }, (_, index) => ({
          id: `message-${index}`,
          seq: index + 1,
          kind: 'message',
          at: `2026-12-08T10:00:${String(index).padStart(2, '0')}Z`,
          by: null,
          payload: {
            role: 'assistant',
            text: `Agent response ${index + 1}. This is a longer project discussion that should scroll inside the conversation panel rather than push the composer and document list below the viewport.`,
          },
        })),
        attachments: [],
        spend_usd: 0,
      },
    }),
  )
  await page.route(`**/repos/billing-engine-v2/grill/sessions/${sessionId}/documents`, (route) =>
    route.fulfill({
      json: {
        source: 'worktree',
        version: 'v1',
        documents: [{ path: '.intention/goal/problem.md', size: 20, modified: null }],
      },
    }),
  )
  await page.route(`**/repos/billing-engine-v2/grill/sessions/${sessionId}/events`, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      body: ': keepalive\n\n',
    }),
  )

  await page.goto('/p/billing-engine-v2/foundation')
  const conversation = page.getByRole('region', { name: 'Intention & Foundation conversation' })
  const documents = page.getByRole('region', { name: 'Intention & Foundation documents' })
  const log = page.getByRole('log', { name: 'Grill conversation' })
  const composer = page.getByRole('textbox', { name: 'Message the Grill' })
  const send = page.getByRole('button', { name: 'Send' })

  await expect(log.getByRole('article', { name: 'Agent message' })).toHaveCount(12)
  await expect(documents.getByRole('button', { name: 'goal/problem.md' })).toBeVisible()
  await expect(composer).toBeVisible()
  await expect(send).toBeVisible()

  for (const width of [1060, 800]) {
    await page.setViewportSize({ width, height: 800 })
    const conversationBox = await conversation.boundingBox()
    const documentsBox = await documents.boundingBox()
    const composerBox = await composer.boundingBox()
    const sendBox = await send.boundingBox()
    expect(conversationBox).toBeTruthy()
    expect(documentsBox).toBeTruthy()
    expect(composerBox).toBeTruthy()
    expect(sendBox).toBeTruthy()
    expect(documentsBox!.x).toBeGreaterThan(conversationBox!.x)
    expect(documentsBox!.y + documentsBox!.height).toBeLessThanOrEqual(800)
    expect(composerBox!.y + composerBox!.height).toBeLessThanOrEqual(800)
    expect(sendBox!.y + sendBox!.height).toBeLessThanOrEqual(800)

    const logSize = await log.evaluate((element) => ({
      clientHeight: element.clientHeight,
      scrollHeight: element.scrollHeight,
    }))
    expect(logSize.scrollHeight).toBeGreaterThan(logSize.clientHeight)
  }
})

test('Intention & Foundation can start a session and receive an SDK response', async ({ page }) => {
  await installGrillLayoutTestServer(page)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/p/billing-engine-v2/foundation')

  await page.getByRole('textbox', { name: 'Project intention' }).fill('Help finance teams manage invoices')
  const createdSession = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' &&
      new URL(response.url()).pathname.endsWith('/repos/billing-engine-v2/grill/sessions'),
  )
  await page.getByRole('button', { name: 'Start Grill' }).click()
  await expect(page.getByText('I’ll help shape the project guidance as we go.')).toBeVisible()
  const body = (await (await createdSession).json()) as {
    session: { branch: string } | null
  }
  if (!body.session) throw new Error('The server did not create an active Grill session.')
  expect(body.session.branch).toMatch(/^intention-foundation\/grill-/)
})

test('mobile Intention & Foundation prioritizes chat, keeps the composer reachable, and tucks documents away', async ({ page }) => {
  await installGrillLayoutTestServer(page)
  await page.setViewportSize({ width: 390, height: 800 })
  const sessionId = 'grill-layout-mobile'
  await page.route('**/repos/billing-engine-v2/grill', (route) =>
    route.fulfill({
      json: {
        session: {
          id: sessionId,
          status: 'active',
          version: 1,
          intention: 'Build a billing engine',
          preset: 'shipped-defaults',
          preset_label: 'Shipped defaults',
          document_paths: ['goal/problem.md'],
          coverage_mode: 'optional',
          engine: 'copilot',
          model: 'test-model',
          branch: `intention-foundation/${sessionId}`,
          created_at: '2026-12-08T10:00:00Z',
          archived_at: null,
        },
        turns: [],
        events: Array.from({ length: 16 }, (_, index) => ({
          id: `mobile-message-${index}`,
          seq: index + 1,
          kind: 'message',
          at: `2026-12-08T10:00:${String(index).padStart(2, '0')}Z`,
          by: null,
          payload: {
            role: 'assistant',
            text: `Agent response ${index + 1}. This is enough discussion to overflow the chat transcript without pushing the composer off screen.`,
          },
        })),
        attachments: [],
        spend_usd: 0,
      },
    }),
  )
  const documents = {
    source: 'worktree',
    version: 'v1',
    documents: [{ path: '.intention/goal/problem.md', size: 20, modified: null }],
  }
  await page.route(`**/repos/billing-engine-v2/grill/sessions/${sessionId}/documents`, (route) =>
    route.fulfill({ json: documents }),
  )
  await page.route('**/repos/billing-engine-v2/grill/documents', (route) =>
    route.fulfill({ json: documents }),
  )
  await page.route(`**/repos/billing-engine-v2/grill/sessions/${sessionId}/events`, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      body: ': keepalive\n\n',
    }),
  )

  await page.goto('/p/billing-engine-v2/foundation')

  await expect(page.getByRole('heading', { level: 1, name: 'Intention & Foundation' })).toBeVisible()
  const conversation = page.getByRole('region', { name: 'Intention & Foundation conversation' })
  const log = page.getByRole('log', { name: 'Grill conversation' })
  const composer = page.getByRole('textbox', { name: 'Message the Grill' })
  await expect(conversation).toBeVisible()
  await expect(log.getByRole('article', { name: 'Agent message' })).toHaveCount(16)
  await expect(composer).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Intention & Foundation documents' })).toHaveCount(0)
  await expect(page.getByText('Intention & Foundation documents', { exact: true })).toBeVisible()

  const logSize = await log.evaluate((element) => ({
    clientHeight: element.clientHeight,
    scrollHeight: element.scrollHeight,
  }))
  expect(logSize.scrollHeight).toBeGreaterThan(logSize.clientHeight)
  await log.evaluate((element) => { element.scrollTop = element.scrollHeight })
  expect(await log.evaluate((element) => element.scrollTop)).toBeGreaterThan(0)
  expect((await composer.boundingBox())!.y + (await composer.boundingBox())!.height).toBeLessThanOrEqual(800)

  await page.locator('summary').filter({ hasText: 'Intention & Foundation documents' }).click()
  await expect(page.getByRole('region', { name: 'Intention & Foundation documents' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'goal/problem.md' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
