import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { renderApp } from '@/test/render'
import { server } from '@/test/msw/server'

vi.mock('@monaco-editor/react', () => ({
  default: ({ value }: { value: string }) => <pre data-testid="monaco">{value}</pre>,
  loader: { config: () => {} },
}))
vi.mock('@/lib/monaco', () => ({ JSON_THEME: 'test', YAML_THEME: 'test', defineThemes: () => {} }))

const REPO = 'billing-engine-v2'

describe('Changed files on a work item', () => {
  it('lists what the item changed and shows a file’s content when clicked', async () => {
    const user = userEvent.setup()
    const key = fixtures.items.completed.key
    renderApp(null, { route: `/p/${REPO}/items/${key}` })
    const panel = await screen.findByRole('region', { name: 'Changed files' })
    const rows = await within(panel).findAllByRole('button', { name: /, (added|modified)$/ })
    expect(rows.map((r) => r.getAttribute('aria-label'))).toEqual([
      'assets/logo.png, added',
      'src/export.py, modified',
      'tests/test_export.py, added',
    ])
    expect(within(panel).getByText(/017-csv-export · its worktree/)).toBeInTheDocument()
    expect(within(rows[0]).getByText('binary')).toBeInTheDocument()
    expect(within(rows[1]).getByText('+12')).toBeInTheDocument()

    await user.click(rows[1])
    const sheet = await screen.findByRole('dialog', { name: 'src/export.py' })
    expect(within(sheet).queryByRole('tab', { name: 'Markdown' })).not.toBeInTheDocument()
    expect(within(sheet).queryByRole('tab', { name: 'Raw content' })).not.toBeInTheDocument()
    expect(await within(sheet).findByLabelText('File content')).toHaveTextContent('def export():')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    await user.click(rows[0])
    const binary = await screen.findByRole('dialog', { name: 'assets/logo.png' })
    expect(await within(binary).findByText(/binary file \(2\.0 KB\)/)).toBeInTheDocument()
  })

  it('renders a very long list in steps', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files`, () => HttpResponse.json({
        ...fixtures.itemFiles,
        files: Array.from({ length: 450 }, (_, i) => ({ path: `f${i}.txt`, old_path: null, status: 'A', added: 1, removed: 0 })),
        totals: { files: 450, added: 450, removed: 0 },
      })),
    )
    renderApp(null, { route: `/p/${REPO}/items/${fixtures.items.completed.key}` })
    const panel = await screen.findByRole('region', { name: 'Changed files' })
    expect(await within(panel).findByText('200 of 450 files')).toBeInTheDocument()
    expect(within(panel).getAllByRole('listitem')).toHaveLength(200)
    await user.click(within(panel).getByRole('button', { name: 'Show more' }))
    await user.click(within(panel).getByRole('button', { name: 'Show more' }))
    expect(within(panel).getAllByRole('listitem')).toHaveLength(450)
    expect(within(panel).queryByRole('button', { name: 'Show more' })).not.toBeInTheDocument()
  })

  it('renders Markdown files and provides raw content', async () => {
    const user = userEvent.setup()
    const key = fixtures.items.completed.key
    server.use(
      http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files`, () => HttpResponse.json({
        ...fixtures.itemFiles,
        files: [{ path: 'docs/review.md', old_path: null, status: 'M', added: 1, removed: 0 }],
        totals: { files: 1, added: 1, removed: 0 },
      })),
      http.get(`${DEMO_URL}/repos/:repo/work-items/:key/files/content`, ({ request }) => {
        const path = new URL(request.url).searchParams.get('path') ?? ''
        return HttpResponse.json({
          path, source: 'worktree', size: 36, binary: false, truncated: false,
          text: '# Review notes\n\n**Approved** content.',
        })
      }),
    )
    renderApp(null, { route: `/p/${REPO}/items/${key}` })
    const panel = await screen.findByRole('region', { name: 'Changed files' })
    await user.click(await within(panel).findByRole('button', { name: 'docs/review.md, modified' }))

    const sheet = await screen.findByRole('dialog', { name: 'docs/review.md' })
    expect(await within(sheet).findByRole('heading', { name: 'Review notes' })).toBeVisible()
    expect(within(sheet).getByText('Approved').tagName).toBe('STRONG')
    await user.click(within(sheet).getByRole('tab', { name: 'Raw content' }))
    expect(within(sheet).getByRole('tabpanel')).toHaveTextContent('**Approved** content.')
  })
})
