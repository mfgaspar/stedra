import { validateHostedUiUrl } from './hosted-url'

export interface UrlStore {
  load(): Promise<string | null>
  save(url: string): Promise<void>
  clear(): Promise<void>
}

function message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

export async function mountMobileShell(
  root: HTMLElement,
  store: UrlStore,
  openHostedUi: (url: string) => Promise<void>,
  allowLoopbackHttp: boolean,
): Promise<void> {
  const form = root.querySelector<HTMLFormElement>('#url-form')
  const input = root.querySelector<HTMLInputElement>('#hosted-url')
  const error = root.querySelector<HTMLElement>('#error')
  const status = root.querySelector<HTMLElement>('#status')
  const openButton = root.querySelector<HTMLButtonElement>('#open-app')
  const clearButton = root.querySelector<HTMLButtonElement>('#clear-url')

  if (!form || !input || !error || !status || !openButton || !clearButton) {
    throw new Error('The Stedra mobile setup screen is incomplete')
  }

  let savedUrl: string | null = null
  let hasStoredUrl = false

  const clearMessages = () => {
    error.hidden = true
    error.textContent = ''
    status.hidden = true
    status.textContent = ''
    input.removeAttribute('aria-invalid')
    input.setAttribute('aria-describedby', 'url-help')
  }

  const showError = (text: string) => {
    status.hidden = true
    status.textContent = ''
    error.textContent = text
    error.hidden = false
  }

  const showStatus = (text: string) => {
    error.hidden = true
    error.textContent = ''
    status.textContent = text
    status.hidden = false
  }

  const showValidationError = (text: string) => {
    showError(text)
    input.setAttribute('aria-invalid', 'true')
    input.setAttribute('aria-describedby', 'url-help error')
  }

  const updateActions = () => {
    openButton.disabled = savedUrl === null || input.value.trim() !== savedUrl
    clearButton.hidden = !hasStoredUrl
  }

  try {
    const storedUrl = await store.load()
    if (storedUrl) {
      hasStoredUrl = true
      input.value = storedUrl
      try {
        savedUrl = validateHostedUiUrl(storedUrl, allowLoopbackHttp)
        input.value = savedUrl
      } catch (cause) {
        showValidationError(`The saved address is invalid. ${message(cause, 'Enter a valid web app URL.')}`)
      }
    }
  } catch (cause) {
    showError(`Could not load the saved address. ${message(cause, 'Try entering it again.')}`)
  }

  updateActions()

  input.addEventListener('input', () => {
    clearMessages()
    updateActions()
  })

  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    clearMessages()

    let url: string
    try {
      url = validateHostedUiUrl(input.value, allowLoopbackHttp)
    } catch (cause) {
      showValidationError(message(cause, 'Enter a valid web app URL.'))
      return
    }

    try {
      await store.save(url)
    } catch (cause) {
      showError(`Could not save the address. ${message(cause, 'Try again.')}`)
      return
    }

    savedUrl = url
    hasStoredUrl = true
    input.value = url
    updateActions()
    showStatus('Address saved.')
  })

  openButton.addEventListener('click', async () => {
    if (!savedUrl || input.value.trim() !== savedUrl) return
    clearMessages()
    try {
      await openHostedUi(savedUrl)
    } catch (cause) {
      showError(`Could not open Stedra. ${message(cause, 'Check the address and try again.')}`)
    }
  })

  clearButton.addEventListener('click', async () => {
    clearMessages()
    try {
      await store.clear()
    } catch (cause) {
      showError(`Could not forget the address. ${message(cause, 'Try again.')}`)
      return
    }

    savedUrl = null
    hasStoredUrl = false
    input.value = ''
    updateActions()
    showStatus('Saved address removed.')
  })
}
