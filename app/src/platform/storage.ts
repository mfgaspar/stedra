/** Browser storage that never throws (private windows, blocked site data, previews). */
export function safeStorage(kind: 'local' | 'session') {
  const store = (): Storage | null => {
    try {
      return kind === 'local' ? window.localStorage : window.sessionStorage
    } catch {
      return null
    }
  }
  return {
    get(key: string): string | null {
      try {
        return store()?.getItem(key) ?? null
      } catch {
        return null
      }
    },
    set(key: string, value: string) {
      try {
        store()?.setItem(key, value)
      } catch {
        /* storage unavailable: keep going without it */
      }
    },
    remove(key: string) {
      try {
        store()?.removeItem(key)
      } catch {
        /* ignore */
      }
    },
    getJson<T>(key: string): T | null {
      const raw = this.get(key)
      if (raw == null) return null
      try {
        return JSON.parse(raw) as T
      } catch {
        return null
      }
    },
    setJson(key: string, value: unknown) {
      this.set(key, JSON.stringify(value))
    },
  }
}

export const local = safeStorage('local')
export const session = safeStorage('session')

export const ACTIVE_SERVER_KEY = 'stedra.activeServer'

export function loadActiveServerId(): string | null {
  return local.get(ACTIVE_SERVER_KEY)
}

export function saveActiveServerId(id: string | null) {
  if (id) local.set(ACTIVE_SERVER_KEY, id)
  else local.remove(ACTIVE_SERVER_KEY)
}
