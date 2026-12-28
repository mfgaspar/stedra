import '@fontsource/archivo/400.css'
import '@fontsource/archivo/500.css'
import '@fontsource/jetbrains-mono/400.css'
import { openHostedUi } from './browser'
import brandLogo from '../../app/public/name-logo.svg'
import brandLogoDark from '../../app/public/name-logo-dark.svg'
import { mountMobileShell } from './mobile-shell'
import { preferenceUrlStore } from './preferences'
import './styles.css'

const root = document.querySelector<HTMLDivElement>('#app')
if (!root) throw new Error('The Stedra mobile app root is missing')

root.innerHTML = `
  <main class="shell">
    <img id="brand-logo" class="brand" src="${brandLogo}" alt="Stedra" />
    <section class="panel" aria-labelledby="setup-title">
      <h1 id="setup-title">Connect your Stedra app</h1>
      <p class="intro">Enter the address where the Stedra web app is hosted. You can change it later.</p>
      <form id="url-form" novalidate>
        <label for="hosted-url">Stedra web app URL</label>
        <input
          id="hosted-url"
          name="hosted-url"
          type="url"
          inputmode="url"
          autocomplete="url"
          autocapitalize="none"
          spellcheck="false"
          aria-describedby="url-help"
          placeholder="https://stedra.example.com"
          required
        />
        <p id="url-help" class="help">This is the web app address, not your Stedra server/API address.</p>
        <p id="error" class="error" role="alert" hidden></p>
        <p id="status" class="status" role="status" aria-live="polite" hidden></p>
        <div class="actions">
          <button id="save-url" class="button button-secondary" type="submit">Save address</button>
          <button id="open-app" class="button button-primary" type="button" disabled>Open Stedra</button>
          <button id="clear-url" class="button button-ghost" type="button" hidden>Forget address</button>
        </div>
      </form>
    </section>
    <p class="footnote">Your Stedra server connection and sign-in are managed by the web app.</p>
  </main>
`

const colorScheme = window.matchMedia('(prefers-color-scheme: dark)')
const applyTheme = () => {
  document.documentElement.dataset.theme = colorScheme.matches ? 'dark' : 'light'
  const logo = root.querySelector<HTMLImageElement>('#brand-logo')
  if (logo) logo.src = colorScheme.matches ? brandLogoDark : brandLogo
}
applyTheme()
colorScheme.addEventListener('change', applyTheme)

void mountMobileShell(root, preferenceUrlStore, openHostedUi, import.meta.env.DEV).catch((error: unknown) => {
  const errorNote = root.querySelector<HTMLElement>('#error')
  if (!errorNote) throw error
  errorNote.textContent = error instanceof Error ? error.message : 'The setup screen could not be opened.'
  errorNote.hidden = false
})
