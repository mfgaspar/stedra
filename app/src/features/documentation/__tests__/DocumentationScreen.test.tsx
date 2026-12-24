import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { demoServer, renderApp } from '@/test/render'
import { DocumentationScreen } from '../DocumentationScreen'

function mockMobileViewport() {
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: query.includes('max-width: 767px'),
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  )
}

afterEach(() => vi.restoreAllMocks())

describe('DocumentationScreen', () => {
  it('shows the handbook topics and preserves unrelated query params when a topic is selected', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(<DocumentationScreen />, { route: '/documentation?since=30d' })
    expect(await screen.findByRole('heading', { level: 2, name: 'Getting started' })).toBeInTheDocument()

    const topics = screen.getByRole('navigation', { name: 'Documentation topics' })
    expect(within(topics).getAllByRole('link')).toHaveLength(16)
    const connect = within(topics).getByRole('link', { name: /Connect to a server/ })
    expect(within(connect).getByText('Add a Stedra server, sign in, and choose where to work.')).toBeInTheDocument()
    expect(within(topics).getByRole('heading', { name: 'Project setup' })).toBeInTheDocument()
    await user.click(connect)

    await waitFor(() => expect(router.state.location.search).toBe('?since=30d&section=connect'))
    expect(await screen.findByRole('heading', { level: 2, name: 'Connect to a server' })).toBeInTheDocument()
    expect(within(topics).getByRole('link', { name: /Connect to a server/ })).toHaveAttribute('aria-current', 'page')
  })

  it('falls back to the overview for an unknown topic', async () => {
    renderApp(<DocumentationScreen />, { route: '/documentation?section=not-a-topic&since=30d' })

    expect(await screen.findByRole('heading', { level: 2, name: 'Getting started' })).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Documentation topics' })).toBeInTheDocument()
  })

  it('walks a newcomer through the first work item and links to the detailed guides', async () => {
    const user = userEvent.setup()
    const { router } = renderApp(<DocumentationScreen />, { route: '/documentation' })

    const quickstart = (await screen.findByRole('heading', { level: 3, name: 'Quickstart: your first work item' }))
      .closest('section')
    expect(quickstart).not.toBeNull()
    expect(within(quickstart!).getAllByRole('listitem')).toHaveLength(7)
    expect(within(quickstart!).getByText(/Add and start/)).toBeInTheDocument()
    expect(within(quickstart!).getByText(/if the workflow requests a decision/i)).toBeInTheDocument()

    await user.click(within(quickstart!).getByRole('link', { name: 'Create or import work' }))
    await waitFor(() => expect(router.state.location.search).toBe('?section=work-items'))
    expect(await screen.findByRole('heading', { level: 2, name: 'Create or import work' })).toBeInTheDocument()
  })

  it('allows pointer and keyboard resizing and remembers the documentation navigation width', async () => {
    const storageKey = 'stedra.documentation.navigation-width'
    localStorage.removeItem(storageKey)
    const user = userEvent.setup()
    const firstRender = renderApp(<DocumentationScreen />, { route: '/documentation' })

    const separator = await screen.findByRole('separator', { name: 'Resize documentation navigation' })
    const divider = separator.querySelector(':scope > span')
    expect(divider).toHaveClass('h-full', 'w-px', 'bg-line')
    expect(separator).toHaveAttribute('aria-valuemin', '180')
    expect(separator).toHaveAttribute('aria-valuemax', '420')
    expect(separator).toHaveAttribute('aria-valuenow', '230')

    separator.focus()
    await user.keyboard('{ArrowRight}')
    expect(separator).toHaveAttribute('aria-valuenow', '246')

    fireEvent.pointerDown(separator, { button: 0, clientX: 100, pointerId: 1 })
    fireEvent.pointerMove(separator, { clientX: 132, pointerId: 1 })
    fireEvent.pointerUp(separator, { pointerId: 1 })
    expect(separator).toHaveAttribute('aria-valuenow', '278')
    expect(localStorage.getItem(storageKey)).toBe('278')

    firstRender.unmount()
    renderApp(<DocumentationScreen />, { route: '/documentation' })
    expect(await screen.findByRole('separator', { name: 'Resize documentation navigation' })).toHaveAttribute('aria-valuenow', '278')
  })

  it('clamps and recovers saved documentation navigation widths', async () => {
    const storageKey = 'stedra.documentation.navigation-width'
    for (const [saved, expected] of [['not-a-width', '230'], ['999', '420'], ['-1', '180']]) {
      localStorage.setItem(storageKey, saved)
      const { unmount } = renderApp(<DocumentationScreen />, { route: '/documentation' })
      expect(await screen.findByRole('separator', { name: 'Resize documentation navigation' })).toHaveAttribute(
        'aria-valuenow',
        expected,
      )
      unmount()
    }
  })

  it('clamps keyboard resizing to the navigation width limits', async () => {
    localStorage.removeItem('stedra.documentation.navigation-width')
    const user = userEvent.setup()
    renderApp(<DocumentationScreen />, { route: '/documentation' })
    const separator = await screen.findByRole('separator', { name: 'Resize documentation navigation' })

    separator.focus()
    for (let step = 0; step < 10; step++) await user.keyboard('{ArrowLeft}')
    expect(separator).toHaveAttribute('aria-valuenow', '180')
    for (let step = 0; step < 20; step++) await user.keyboard('{ArrowRight}')
    expect(separator).toHaveAttribute('aria-valuenow', '420')
  })

  it('explains desktop action notifications and the web limitation', async () => {
    const user = userEvent.setup()
    renderApp(<DocumentationScreen />, { route: '/documentation' })

    await user.click(await screen.findByRole('link', { name: /Dashboard and queue/ }))

    expect(await screen.findByRole('heading', { level: 3, name: 'Get notified when work needs you' })).toBeInTheDocument()
    expect(screen.getByText(/The web app keeps the Needs your attention list but does not send operating system notifications\./)).toBeInTheDocument()
  })

  it('covers coding agent setup and where finished work goes', async () => {
    const user = userEvent.setup()
    renderApp(<DocumentationScreen />, { route: '/documentation?section=coding-agents' })

    const agents = await screen.findByRole('table', { name: 'Supported coding agents' })
    expect(within(agents).getAllByRole('row')).toHaveLength(6)

    await user.click(screen.getByRole('link', { name: /^Review and merge results/ }))
    expect(await screen.findByRole('heading', { level: 3, name: 'Get your changes' })).toBeInTheDocument()
  })

  it('links to the active server API docs and OpenAPI specification', async () => {
    renderApp(<DocumentationScreen />, {
      route: '/documentation?section=api-reference',
      servers: [{ ...demoServer, url: `${demoServer.url}/` }],
    })

    expect(await screen.findByRole('heading', { level: 2, name: 'API reference' })).toBeInTheDocument()
    const docsLink = screen.getByRole('link', { name: 'Interactive API docs' })
    const specLink = screen.getByRole('link', { name: 'OpenAPI specification (JSON)' })

    const baseUrl = demoServer.url.replace(/\/+$/, '')
    expect(docsLink).toHaveAttribute('href', `${baseUrl}/docs`)
    expect(specLink).toHaveAttribute('href', `${baseUrl}/openapi.json`)
    for (const link of [docsLink, specLink]) {
      expect(link).toHaveAttribute('target', '_blank')
      expect(link).toHaveAttribute('rel', 'noreferrer')
    }
  })

  it('prompts to connect when no active server is available for API docs', async () => {
    renderApp(<DocumentationScreen />, {
      route: '/documentation?section=api-reference',
      servers: [],
    })

    expect(await screen.findByText(/Connect to a server to open its API reference/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Interactive API docs' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'OpenAPI specification (JSON)' })).not.toBeInTheDocument()
  })

  it('uses a compact topic selector on mobile and updates the article', async () => {
    mockMobileViewport()
    const user = userEvent.setup()
    const { router } = renderApp(<DocumentationScreen />, { route: '/documentation?since=30d' })

    const selector = await screen.findByRole('combobox', { name: 'Documentation topic' })
    expect(screen.queryByRole('navigation', { name: 'Documentation topics' })).not.toBeInTheDocument()
    expect(screen.queryByRole('separator', { name: 'Resize documentation navigation' })).not.toBeInTheDocument()
    const quickstart = screen.getByRole('heading', { level: 3, name: 'Quickstart: your first work item' })
      .closest('section')
    expect(within(quickstart!).getByText(/creating work is not available in the phone layout/)).toBeInTheDocument()
    await user.click(selector)
    await user.click(await screen.findByRole('option', { name: 'Audit' }))

    await waitFor(() => expect(router.state.location.search).toBe('?since=30d&section=audit'))
    expect(await screen.findByRole('heading', { level: 2, name: 'Audit' })).toBeInTheDocument()
  })
})
