import { act, renderHook, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import type { ReactNode } from 'react'
import { expect, it } from 'vitest'
import { Providers } from '@/app/Providers'
import { createQueryClient } from '@/api/queries'
import { ServerStore } from '@/api/servers'
import { DEMO_URL } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { memoryPlatform } from '@/test/memoryPlatform'
import { demoServer } from '@/test/render'
import { EVENT_WINDOW, useGrillEvents } from '../api'

it('keeps a window of the latest events and widens it on demand', async () => {
  const total = EVENT_WINDOW + 10
  const body = Array.from({ length: total }, (_, index) => {
    const event = { id: `e${index + 1}`, seq: index + 1, kind: 'message', payload: {}, ts: '' }
    return `event: grill_event\ndata: ${JSON.stringify(event)}\n\n`
  }).join('')
  server.use(
    http.get(`${DEMO_URL}/repos/:repo/grill/sessions/:id/events`, () =>
      HttpResponse.text(body, { headers: { 'Content-Type': 'text/event-stream' } }),
    ),
  )
  const platform = memoryPlatform({ servers: [demoServer], activeId: demoServer.id })
  const store = new ServerStore({ platform })
  await store.init()
  const wrapper = ({ children }: { children: ReactNode }) => (
    <Providers store={store} queryClient={createQueryClient()}>
      {children}
    </Providers>
  )
  const { result, unmount } = renderHook(() => useGrillEvents('shop', 'session_1'), { wrapper })

  await waitFor(() => expect(result.current.ended).toBe(true))
  expect(result.current.trimmed).toBe(true)
  expect(result.current.events).toHaveLength(EVENT_WINDOW)
  expect(result.current.events.at(-1)?.seq).toBe(total)

  act(() => result.current.loadOlder())
  await waitFor(() => expect(result.current.events).toHaveLength(total))
  expect(result.current.trimmed).toBe(false)
  unmount()
  store.dispose()
})
