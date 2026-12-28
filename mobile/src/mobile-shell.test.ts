import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { UrlStore } from './mobile-shell'
import { mountMobileShell } from './mobile-shell'

function makeStore(initial: string | null = null): UrlStore & { value: string | null } {
  return {
    value: initial,
    async load() {
      return this.value
    },
    async save(url) {
      this.value = url
    },
    async clear() {
      this.value = null
    },
  }
}

function createRoot(): HTMLDivElement {
  const root = document.createElement('div')
  root.innerHTML = `
    <form id="url-form">
      <input id="hosted-url" />
      <p id="error" role="alert" hidden></p>
      <p id="status" role="status" hidden></p>
      <button id="save-url" type="submit">Save address</button>
      <button id="open-app" type="button">Open Stedra</button>
      <button id="clear-url" type="button">Forget address</button>
    </form>
  `
  return root
}

async function submit(root: HTMLElement): Promise<void> {
  root.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
  await vi.waitFor(() =>
    expect(
      root.querySelector<HTMLElement>('#status')!.hidden && root.querySelector<HTMLElement>('#error')!.hidden,
    ).toBe(false),
  )
}

describe('mobile app setup', () => {
  beforeEach(() => {
    document.body.replaceChildren()
  })

  it('shows setup when no hosted UI address has been saved', async () => {
    const root = createRoot()
    await mountMobileShell(root, makeStore(), vi.fn(), false)

    expect(root.querySelector<HTMLInputElement>('#hosted-url')!.value).toBe('')
    expect(root.querySelector<HTMLButtonElement>('#open-app')!.disabled).toBe(true)
    expect(root.querySelector<HTMLButtonElement>('#clear-url')!.hidden).toBe(true)
  })

  it('loads a saved address and enables opening it', async () => {
    const root = createRoot()
    await mountMobileShell(root, makeStore('https://stedra.example.com'), vi.fn(), false)

    expect(root.querySelector<HTMLInputElement>('#hosted-url')!.value).toBe('https://stedra.example.com')
    expect(root.querySelector<HTMLButtonElement>('#open-app')!.disabled).toBe(false)
    expect(root.querySelector<HTMLButtonElement>('#clear-url')!.hidden).toBe(false)
  })

  it('shows and associates an invalid saved address with its field', async () => {
    const root = createRoot()
    await mountMobileShell(root, makeStore('http://stedra.example.com'), vi.fn(), false)

    expect(root.querySelector<HTMLElement>('#error')!.textContent).toContain('saved address is invalid')
    expect(root.querySelector<HTMLInputElement>('#hosted-url')!.getAttribute('aria-invalid')).toBe('true')
    expect(root.querySelector<HTMLButtonElement>('#clear-url')!.hidden).toBe(false)
  })

  it('saves a normalized valid address', async () => {
    const root = createRoot()
    const store = makeStore()
    await mountMobileShell(root, store, vi.fn(), false)
    root.querySelector<HTMLInputElement>('#hosted-url')!.value = ' https://stedra.example.com/app/?x=1 '

    await submit(root)

    expect(store.value).toBe('https://stedra.example.com/app')
    expect(root.querySelector<HTMLButtonElement>('#open-app')!.disabled).toBe(false)
  })

  it('does not save an invalid address and displays the validation error', async () => {
    const root = createRoot()
    const store = makeStore()
    await mountMobileShell(root, store, vi.fn(), false)
    root.querySelector<HTMLInputElement>('#hosted-url')!.value = 'http://stedra.example.com'

    await submit(root)

    expect(store.value).toBeNull()
    expect(root.querySelector<HTMLElement>('#error')!.textContent).toContain('Use https://')
  })

  it('keeps the form usable and reports preference failures', async () => {
    const root = createRoot()
    const store = makeStore()
    store.save = vi.fn().mockRejectedValue(new Error('storage unavailable'))
    await mountMobileShell(root, store, vi.fn(), false)
    root.querySelector<HTMLInputElement>('#hosted-url')!.value = 'https://stedra.example.com'

    await submit(root)

    expect(root.querySelector<HTMLElement>('#error')!.textContent).toContain('storage unavailable')
    expect(root.querySelector<HTMLButtonElement>('#open-app')!.disabled).toBe(true)
  })

  it('clears the saved address', async () => {
    const root = createRoot()
    const store = makeStore('https://stedra.example.com')
    await mountMobileShell(root, store, vi.fn(), false)

    root.querySelector<HTMLButtonElement>('#clear-url')!.click()
    await vi.waitFor(() => expect(store.value).toBeNull())

    expect(root.querySelector<HTMLInputElement>('#hosted-url')!.value).toBe('')
    expect(root.querySelector<HTMLButtonElement>('#open-app')!.disabled).toBe(true)
  })

  it('reports a browser launch failure and retains the saved address', async () => {
    const root = createRoot()
    const store = makeStore('https://stedra.example.com')
    const openHostedUi = vi.fn().mockRejectedValue(new Error('browser unavailable'))
    await mountMobileShell(root, store, openHostedUi, false)

    root.querySelector<HTMLButtonElement>('#open-app')!.click()
    await vi.waitFor(() => expect(root.querySelector<HTMLElement>('#error')!.hidden).toBe(false))

    expect(openHostedUi).toHaveBeenCalledWith('https://stedra.example.com')
    expect(root.querySelector<HTMLElement>('#error')!.textContent).toContain('browser unavailable')
    expect(store.value).toBe('https://stedra.example.com')
  })
})
