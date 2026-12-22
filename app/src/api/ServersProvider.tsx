import { useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from 'react'
import { platform as defaultPlatform } from '@/platform'
import type { ServerConn } from '@/platform/bridge'
import type { ApiClient } from './client'
import { ServerStore, type SessionState } from './servers'

const ServersContext = createContext<ServerStore | null>(null)

export interface ServersProviderProps {
  /** A ready-made store (tests); otherwise one is made for the platform. */
  store?: ServerStore
  children: ReactNode
}

function defaultServerUrl(): string | undefined {
  const url = import.meta.env.VITE_STEDRA_SERVER
  return typeof url === 'string' && url ? url : undefined
}

export function ServersProvider({ store: given, children }: ServersProviderProps) {
  const [store] = useState(
    () =>
      given ??
      new ServerStore({
        platform: defaultPlatform,
        defaultServerUrl: defaultServerUrl(),
        currentLocation: () => window.location.pathname + window.location.search,
      }),
  )
  useEffect(() => {
    void store.init()
  }, [store])
  // A sign-out, or a sign-in as (perhaps) someone else: nothing cached for the old person
  // (their /me and roles, their data) may show for the new one.
  const queryClient = useQueryClient()
  useEffect(
    () => store.onIdentityChange((id) => queryClient.removeQueries({ queryKey: ['srv', id] })),
    [store, queryClient],
  )
  return <ServersContext.Provider value={store}>{children}</ServersContext.Provider>
}

export function useServerStore(): ServerStore {
  const store = useContext(ServersContext)
  if (!store) throw new Error('useServerStore needs a <ServersProvider>')
  return store
}

/** The server list, the active server and each one's sign-in, plus the actions on them. */
export function useServers() {
  const store = useServerStore()
  const state = useSyncExternalStore(store.subscribe, store.getState)
  return useMemo(
    () => ({
      ready: state.ready,
      servers: state.servers,
      activeId: state.activeId,
      active: state.servers.find((s) => s.id === state.activeId) ?? null,
      session: (id: string | null | undefined): SessionState => store.session(id),
      add: (url: string) => store.add(url),
      rename: (id: string, name: string) => store.rename(id, name),
      remove: (id: string) => store.remove(id),
      setActive: (id: string | null) => store.setActive(id),
      signIn: (id: string, returnTo?: string) => store.signIn(id, returnTo),
      signOut: (id: string) => store.signOut(id),
    }),
    // state drives re-renders; store methods read the latest state themselves.
    [state, store],
  )
}

export interface ActiveConnection {
  server: ServerConn
  serverId: string
  session: SessionState
  api: ApiClient
}

/** The active server with its client, or null when there is none. */
export function useActiveServer(): ActiveConnection | null {
  const store = useServerStore()
  const state = useSyncExternalStore(store.subscribe, store.getState)
  const server = state.servers.find((s) => s.id === state.activeId)
  const session = server ? store.session(server.id) : 'not_needed'
  return useMemo(
    () => (server ? { server, serverId: server.id, session, api: store.client(server.id) } : null),
    [server, session, store],
  )
}

/** The active server's API client (null without a server). */
export function useApi(): ApiClient | null {
  return useActiveServer()?.api ?? null
}
