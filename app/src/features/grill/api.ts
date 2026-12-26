import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, NETWORK_ERROR } from '@/api/client'
import { useApiMutation, useApiQuery, useConn } from '@/api/queries'
import { abortableSleep, SseParser } from '@/api/sse'
import type {
  GrillAttachment,
  GrillCreateBody,
  GrillDocuments,
  GrillEvent,
  GrillPreset,
  GrillPresetOption,
  GrillSendBody,
  GrillSessionView,
} from '@/api/types'

const encode = encodeURIComponent
const repoPath = (repo: string) => `/repos/${encode(repo)}`
const activeKey = (server: string, repo: string) => ['srv', server, 'repo', repo, 'grill', 'active'] as const
const presetsKey = (server: string, repo: string) => ['srv', server, 'repo', repo, 'grill', 'presets'] as const
const sessionKey = (server: string, repo: string, id: string) =>
  ['srv', server, 'repo', repo, 'grill', 'session', id] as const
const documentsKey = (server: string, repo: string, id: string | null) =>
  ['srv', server, 'repo', repo, 'grill', 'documents', id] as const

export function useActiveGrill(repo: string) {
  return useApiQuery<GrillSessionView>(
    (server) => activeKey(server, repo),
    `${repoPath(repo)}/grill`,
    { enabled: !!repo, live: true },
  )
}

export function useGrillPresets(repo: string) {
  return useApiQuery<GrillPresetOption[]>(
    (server) => presetsKey(server, repo),
    `${repoPath(repo)}/grill/presets`,
    { enabled: !!repo },
  )
}

export function useGrillSession(repo: string, id: string | null) {
  return useApiQuery<GrillSessionView>(
    (server) => sessionKey(server, repo, id ?? ''),
    `${repoPath(repo)}/grill/sessions/${encode(id ?? '')}`,
    { enabled: !!repo && !!id, live: true },
  )
}

export function useGrillDocuments(repo: string, sessionId: string | null) {
  const suffix = sessionId ? `/sessions/${encode(sessionId)}` : ''
  return useApiQuery<GrillDocuments>(
    (server) => documentsKey(server, repo, sessionId),
    `${repoPath(repo)}/grill${suffix}/documents`,
    { enabled: !!repo, live: true },
  )
}

export function useGrillDocumentContent(repo: string, sessionId: string | null, path: string | null) {
  const suffix = sessionId ? `/sessions/${encode(sessionId)}` : ''
  return useApiQuery<{ path: string; text: string | null; binary: boolean; truncated: boolean }>(
    (server) => [...documentsKey(server, repo, sessionId), 'content', path],
    `${repoPath(repo)}/grill${suffix}/documents/content`,
    { enabled: !!repo && !!path, query: { path } },
  )
}

export function useStartGrill(repo: string) {
  return useApiMutation(
    (api, body: GrillCreateBody) =>
      api.post<GrillSessionView>(`${repoPath(repo)}/grill/sessions`, body),
    {
      errorTitle: "Couldn't start the Grill",
      silent: true,
      invalidate: (server) => [activeKey(server, repo)],
    },
  )
}

export function useUploadGrillAttachments(repo: string) {
  return useApiMutation(
    (api, value: { sessionId: string; files: File[] }) => {
      const form = new FormData()
      value.files.forEach((file) => {
        form.append('files', file, file.webkitRelativePath || file.name)
      })
      return api.postForm<GrillAttachment[]>(
        `${repoPath(repo)}/grill/sessions/${encode(value.sessionId)}/attachments`,
        form,
      )
    },
    { errorTitle: "Couldn't attach files", silent: true },
  )
}

export function useSendGrillMessage(repo: string) {
  return useApiMutation(
    (api, value: { sessionId: string } & GrillSendBody) =>
      api.post(`${repoPath(repo)}/grill/sessions/${encode(value.sessionId)}/messages`, {
        text: value.text,
        key: value.key,
        attachments: value.attachments,
      }),
    {
      errorTitle: "Couldn't send the message",
      silent: true,
      invalidate: (server, value) => [
        activeKey(server, repo),
        sessionKey(server, repo, value.sessionId),
      ],
    },
  )
}

export function useChangeGrillPreset(repo: string) {
  return useApiMutation(
    (api, value: {
      sessionId: string
      preset: GrillPreset
      custom_document_paths?: string[] | null
    }) =>
      api.patch(`${repoPath(repo)}/grill/sessions/${encode(value.sessionId)}`, {
        preset: value.preset,
        ...(value.custom_document_paths === undefined
          ? {}
          : { custom_document_paths: value.custom_document_paths }),
      }),
    {
      errorTitle: "Couldn't change the document guidance",
      silent: true,
      invalidate: (server) => [activeKey(server, repo)],
    },
  )
}

export function useStopGrill(repo: string) {
  return useApiMutation(
    (api, sessionId: string) =>
      api.post(`${repoPath(repo)}/grill/sessions/${encode(sessionId)}/stop`),
    {
      errorTitle: "Couldn't stop the Grill",
      silent: true,
      invalidate: (server, sessionId) => [
        activeKey(server, repo),
        sessionKey(server, repo, sessionId),
      ],
    },
  )
}

export interface GrillPublishResult {
  branch: string
  committed: string[]
  merged: boolean
}

/** Commit the session's documents and merge them into the default branch (local only). */
export function usePublishGrill(repo: string) {
  return useApiMutation(
    (api, sessionId: string) =>
      api.post<GrillPublishResult>(`${repoPath(repo)}/grill/sessions/${encode(sessionId)}/publish`),
    {
      errorTitle: "Couldn't publish the documents",
      invalidate: (server, sessionId) => [activeKey(server, repo), sessionKey(server, repo, sessionId)],
    },
  )
}

export interface GrillEventsState {
  /** The latest events, oldest first. */
  events: GrillEvent[]
  /** Earlier events were left out; `loadOlder` keeps more of them. */
  trimmed: boolean
  loadOlder: () => void
  live: boolean
  ended: boolean
  error: string | null
  reconnect: () => void
}

/** Events kept at first, and added by each `loadOlder`: a session can record any number. */
export const EVENT_WINDOW = 5_000
const BACKOFF_MS = [1_000, 2_000, 4_000, 8_000, 15_000]

const NO_HISTORY = { events: [], trimmed: false }

export function useGrillEvents(repo: string, sessionId: string | null): GrillEventsState {
  const { conn, enabled: connected } = useConn()
  const [{ events, trimmed }, setHistory] = useState<{ events: GrillEvent[]; trimmed: boolean }>(NO_HISTORY)
  const [live, setLive] = useState(false)
  const [ended, setEnded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [generation, setGeneration] = useState(0)
  const lastSeq = useRef(0)
  const limit = useRef(EVENT_WINDOW)
  const api = conn?.api
  const serverId = conn?.serverId
  const enabled = connected && !!api && !!repo && !!sessionId

  useEffect(() => {
    lastSeq.current = 0
    limit.current = EVENT_WINDOW
    setHistory(NO_HISTORY)
    setEnded(false)
    setError(null)
  }, [repo, sessionId, serverId])

  useEffect(() => {
    if (!enabled || !api || !sessionId) return
    const controller = new AbortController()
    const { signal } = controller
    let attempt = 0

    const run = async () => {
      while (!signal.aborted) {
        try {
          const res = await api.fetchRaw(
            'GET',
            `${repoPath(repo)}/grill/sessions/${encode(sessionId)}/events`,
            {
              query: { after_seq: lastSeq.current },
              headers: { Accept: 'text/event-stream' },
              signal,
            },
          )
          if (!res.body) throw new ApiError(NETWORK_ERROR, 'The Grill event stream has no body')
          setLive(true)
          const reader = res.body.getReader()
          const decoder = new TextDecoder()
          const parser = new SseParser()
          while (!signal.aborted) {
            const { value, done: streamDone } = await reader.read()
            if (streamDone) {
              setEnded(true)
              setLive(false)
              return
            }
            const batch: GrillEvent[] = []
            for (const message of parser.push(decoder.decode(value, { stream: true }))) {
              if (message.event !== 'grill_event') continue
              try {
                const event = JSON.parse(message.data) as GrillEvent
                if (typeof event.seq === 'number' && event.seq > lastSeq.current) {
                  lastSeq.current = event.seq
                  batch.push(event)
                }
              } catch {
                setError('The Grill event stream returned an unreadable event.')
              }
            }
            if (batch.length) {
              attempt = 0
              setHistory((current) => {
                const bySeq = new Map(current.events.map((event) => [event.seq, event]))
                batch.forEach((event) => bySeq.set(event.seq, event))
                const all = [...bySeq.values()].sort((a, b) => a.seq - b.seq)
                return {
                  events: all.slice(-limit.current),
                  trimmed: current.trimmed || all.length > limit.current,
                }
              })
            }
          }
        } catch (reason) {
          if (signal.aborted) return
          if (reason instanceof ApiError && reason.status !== NETWORK_ERROR && reason.status < 500) {
            setLive(false)
            setError(reason.detail)
            return
          }
        }
        setLive(false)
        if (signal.aborted) return
        await abortableSleep(BACKOFF_MS[Math.min(attempt, BACKOFF_MS.length - 1)], signal)
        attempt++
      }
    }

    void run()
    return () => {
      controller.abort()
      setLive(false)
    }
  }, [api, enabled, generation, repo, sessionId])

  const reconnect = useCallback(() => {
    setEnded(false)
    setError(null)
    setGeneration((value) => value + 1)
  }, [])

  // the stream only goes forward, so read it again from the start with a larger window
  const loadOlder = useCallback(() => {
    limit.current += EVENT_WINDOW
    lastSeq.current = 0
    setHistory(NO_HISTORY)
    reconnect()
  }, [reconnect])

  return { events, trimmed, loadOlder, live, ended, error, reconnect }
}
