import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ThemeProvider, useTheme } from '../ThemeProvider'

const storageKey = 'stedra.theme.preference'

function mockSystemTheme(initial: boolean) {
  let matches = initial
  const listeners = new Set<(event: MediaQueryListEvent) => void>()
  const media = {
    get matches() {
      return matches
    },
    media: '(prefers-color-scheme: dark)',
    onchange: null,
    addEventListener: (_: string, listener: (event: MediaQueryListEvent) => void) => listeners.add(listener),
    removeEventListener: (_: string, listener: (event: MediaQueryListEvent) => void) => listeners.delete(listener),
    addListener: (listener: (event: MediaQueryListEvent) => void) => listeners.add(listener),
    removeListener: (listener: (event: MediaQueryListEvent) => void) => listeners.delete(listener),
    dispatchEvent: () => true,
  } as MediaQueryList
  vi.spyOn(window, 'matchMedia').mockReturnValue(media)
  return {
    set(dark: boolean) {
      matches = dark
      for (const listener of listeners) listener({ matches: dark } as MediaQueryListEvent)
    },
  }
}

function ThemeProbe() {
  const { theme, setTheme } = useTheme()
  return (
    <div>
      <output>{theme}</output>
      <button onClick={() => setTheme('light')}>Choose light</button>
      <button onClick={() => setTheme('dark')}>Choose dark</button>
    </div>
  )
}

function renderProbe() {
  return render(
    <ThemeProvider>
      <ThemeProbe />
    </ThemeProvider>,
  )
}

afterEach(() => {
  cleanup()
  localStorage.removeItem(storageKey)
  vi.restoreAllMocks()
})

describe('ThemeProvider', () => {
  it.each([
    [false, 'light'],
    [true, 'dark'],
  ] as const)('uses the operating-system %s preference when no choice is saved', async (systemDark, theme) => {
    mockSystemTheme(systemDark)
    renderProbe()

    expect(await screen.findByText(theme)).toBeInTheDocument()
    expect(document.documentElement).toHaveAttribute('data-theme', theme)
  })

  it('tracks operating-system changes until an explicit preference is chosen', async () => {
    const system = mockSystemTheme(false)
    renderProbe()
    expect(await screen.findByText('light')).toBeInTheDocument()

    act(() => system.set(true))
    expect(await screen.findByText('dark')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Choose light' }))
    expect(screen.getByText('light')).toBeInTheDocument()
    act(() => system.set(true))
    expect(screen.getByText('light')).toBeInTheDocument()
    expect(document.documentElement).toHaveAttribute('data-theme', 'light')
  })

  it('ignores an invalid saved preference and falls back to the operating system', async () => {
    localStorage.setItem(storageKey, 'sepia')
    mockSystemTheme(true)
    renderProbe()

    expect(await screen.findByText('dark')).toBeInTheDocument()
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark')
  })

  it('persists an explicit preference and uses it after remount despite operating-system changes', async () => {
    const system = mockSystemTheme(false)
    const first = renderProbe()
    fireEvent.click(await screen.findByRole('button', { name: 'Choose dark' }))
    expect(localStorage.getItem(storageKey)).toBe('dark')
    first.unmount()

    system.set(false)
    renderProbe()
    expect(await screen.findByText('dark')).toBeInTheDocument()
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark')
  })
})
