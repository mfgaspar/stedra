import { Preferences } from '@capacitor/preferences'
import type { UrlStore } from './mobile-shell'

const HOSTED_UI_URL_KEY = 'stedra-web-app-url'

export const preferenceUrlStore: UrlStore = {
  async load() {
    const { value } = await Preferences.get({ key: HOSTED_UI_URL_KEY })
    return value
  },
  async save(url) {
    await Preferences.set({ key: HOSTED_UI_URL_KEY, value: url })
  },
  async clear() {
    await Preferences.remove({ key: HOSTED_UI_URL_KEY })
  },
}
