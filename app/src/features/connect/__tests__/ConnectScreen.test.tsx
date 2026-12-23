import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { server } from '@/test/msw/server'
import { demoServer, renderApp } from '@/test/render'

describe('ConnectScreen', () => {
  it('adds a server by URL and lists it', async () => {
    const user = userEvent.setup()
    localStorage.setItem('stedra.theme.preference', 'dark')
    const { platform, router } = renderApp(null, { route: '/connect', servers: [] })
    localStorage.removeItem('stedra.theme.preference')
    expect(await screen.findByRole('heading', { name: 'Connect to a Stedra server.' })).toBeInTheDocument()
    expect(screen.getByLabelText('Server URL')).toHaveAttribute('placeholder', 'https://stedra.example.com')
    const wordmark = screen.getByRole('link', { name: 'Stedra' })
    expect(within(wordmark).queryByText('CB')).not.toBeInTheDocument()
    expect(wordmark.querySelector('img[src="/name-logo-dark.svg"]')).not.toBeNull()
    expect(within(wordmark).queryByText('Stedra')).not.toBeInTheDocument()
    expect(within(wordmark).getByText('Automate')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Server URL'), '127.0.0.1:8765')
    await user.click(screen.getByRole('button', { name: 'Connect' }))
    await waitFor(() => expect(platform.saved.servers).toHaveLength(1))
    expect(platform.saved.servers[0]).toMatchObject({ url: 'http://127.0.0.1:8765', name: 'Stedra demo' })
    // The first server without sign-in opens the app, on its project list.
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Projects' })).toBeInTheDocument()
  })

  it('shows why a server could not be added', async () => {
    server.use(http.get('http://nowhere.test/server', () => HttpResponse.error()))
    const user = userEvent.setup()
    renderApp(null, { route: '/connect', servers: [] })
    await user.type(await screen.findByLabelText('Server URL'), 'http://nowhere.test')
    await user.click(screen.getByRole('button', { name: 'Connect' }))
    expect(await screen.findByRole('alert')).toHaveTextContent("Can't reach http://nowhere.test")
  })

  it('lists known servers with their state and removes one', async () => {
    const user = userEvent.setup()
    const { platform } = renderApp(null, { route: '/connect' })
    const row = await screen.findByRole('listitem', { name: demoServer.name })
    expect(within(row).getByText('http://127.0.0.1:8765')).toBeInTheDocument()
    expect(within(row).getByText('Sign-in off')).toBeInTheDocument()
    expect(within(row).getByText('No sign-in needed')).toBeInTheDocument()
    await user.click(within(row).getByRole('button', { name: 'Remove' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(platform.saved.servers).toEqual([]))
  })
})
