import { useCallback, useState } from 'react'
import { useActiveServer } from '@/api/ServersProvider'
import { local } from '@/platform/storage'

/**
 * What the wizard keeps about a project that the server has no field for: stack tags and
 * description. Local only, per server and repo.
 */
export interface ProjectMeta {
  tags: string[]
  description: string
}

export const EMPTY_META: ProjectMeta = { tags: [], description: '' }

export const metaKey = (serverId: string, repo: string) => `stedra.projectMeta.${serverId}.${repo}`

export function loadMeta(serverId: string, repo: string): ProjectMeta {
  const saved = local.getJson<Partial<ProjectMeta>>(metaKey(serverId, repo))
  return {
    tags: Array.isArray(saved?.tags) ? saved.tags.filter((t) => typeof t === 'string') : [],
    description: typeof saved?.description === 'string' ? saved.description : '',
  }
}

export function saveMeta(serverId: string, repo: string, meta: ProjectMeta) {
  local.setJson(metaKey(serverId, repo), meta)
}

/**
 * The project's local metadata. Before the repo exists (`repo` undefined) it lives in state;
 * once it exists every change is written through. `adopt(repo)` writes the draft for a repo
 * that was just created.
 */
export function useProjectMeta(repo: string | undefined) {
  const serverId = useActiveServer()?.serverId
  const [state, setState] = useState<{ key: string | null; meta: ProjectMeta }>(() => ({
    key: serverId && repo ? metaKey(serverId, repo) : null,
    meta: serverId && repo ? loadMeta(serverId, repo) : EMPTY_META,
  }))
  // A different repo (resume another project) reloads what was saved for it.
  const key = serverId && repo ? metaKey(serverId, repo) : null
  let meta = state.meta
  if (key && key !== state.key && serverId && repo) {
    meta = loadMeta(serverId, repo)
    setState({ key, meta })
  }

  const update = useCallback(
    (patch: Partial<ProjectMeta>) => {
      setState((cur) => {
        const next = { ...cur.meta, ...patch }
        if (serverId && repo) saveMeta(serverId, repo, next)
        return { ...cur, meta: next }
      })
    },
    [serverId, repo],
  )

  const adopt = useCallback(
    (name: string) => {
      if (serverId) saveMeta(serverId, name, state.meta)
    },
    [serverId, state.meta],
  )

  return { meta, update, adopt }
}
