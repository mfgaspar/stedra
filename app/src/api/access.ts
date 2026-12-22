import { useCallback } from 'react'
import { useMe } from './queries'
import type { Me, Role } from './types'

/**
 * The server's actions (stedra.access.principal.Action) that can be refused. The server's
 * `read_repo_audit` is left out: it is never refused, it only decides how much of a repo's
 * audit someone sees (seesWholeRepoAudit).
 */
export type AccessAction = 'view' | 'work' | 'approve' | 'manage_members' | 'repo_settings' | 'admin'

export interface Access {
  allowed: boolean
  /** Why not, in the server's words ("Approving needs the Tech lead role on app"); null when allowed. */
  reason: string | null
}

export const ROLE_RANK: Record<Role, number> = { member: 0, tech_lead: 1, superuser: 2 }
export const ROLE_LABEL: Record<Role, string> = { member: 'Member', tech_lead: 'Tech lead', superuser: 'Superuser' }

/** The lowest role that may act; null: anyone signed in; 'admin': Admins only. */
const NEEDS: Record<AccessAction, Role | 'admin' | null> = {
  view: null,
  work: 'member',
  approve: 'tech_lead',
  manage_members: 'superuser',
  repo_settings: 'superuser',
  admin: 'admin',
}

const LABEL: Record<AccessAction, string> = {
  view: 'This',
  work: 'Changing work',
  approve: 'Approving',
  manage_members: 'Managing members',
  repo_settings: 'Changing repo settings',
  admin: 'This',
}

/** The refusal message the server would give (stedra.access.principal.refusal). */
export function refusal(action: AccessAction, repo?: string | null): string {
  const needed = NEEDS[action]
  if (needed === null || needed === 'admin') return `${LABEL[action]} needs the Admin role`
  return `${LABEL[action]} needs the ${ROLE_LABEL[needed]} role${repo ? ` on ${repo}` : ''}`
}

/**
 * Whether `me` may do `action` on `repo` (a repo **name**; omitted: on any repo), mirroring
 * the server's `can`. Admin may do everything; each role includes the ones below it.
 */
export function canDo(me: Me | null | undefined, action: AccessAction, repo?: string | null): Access {
  const needed = NEEDS[action]
  if (needed === null) return { allowed: true, reason: null }
  if (!me) return { allowed: false, reason: 'Sign in first' }
  if (me.admin) return { allowed: true, reason: null }
  if (needed === 'admin') return { allowed: false, reason: refusal(action, repo) }
  const held = repo ? [me.repos[repo]].filter(Boolean) : Object.values(me.repos)
  const ok = held.some((r) => ROLE_RANK[r as Role] >= ROLE_RANK[needed])
  return ok ? { allowed: true, reason: null } : { allowed: false, reason: refusal(action, repo) }
}

/**
 * Whether `me` holds at least `role` on `repo` (a repo name); an Admin always does. Unlike
 * `canDo`, it takes the role itself, for work waiting on a specific role (a gate's).
 */
export function holdsRole(me: Me | null | undefined, repo: string, role: Role): boolean {
  if (!me) return false
  if (me.admin) return true
  const held = me.repos[repo]
  return !!held && ROLE_RANK[held] >= ROLE_RANK[role]
}

/**
 * Whether `me` sees every audit entry of `repo` (a repo name): an Admin or a Superuser there
 * does; anyone else filtering by that repo gets only their own entries in it.
 */
export function seesWholeRepoAudit(me: Me | null | undefined, repo: string): boolean {
  return !!me && (me.admin || me.repos[repo] === 'superuser')
}

/**
 * `can(action, repo)` for the person signed in to the active server. While /me loads,
 * everything but `view` is not allowed (reason "Loading your roles…").
 */
export function useCan() {
  const me = useMe()
  const data = me.data
  const loading = me.isPending
  const can = useCallback(
    (action: AccessAction, repo?: string | null): Access => {
      if (!data && loading && NEEDS[action] !== null) return { allowed: false, reason: 'Loading your roles…' }
      return canDo(data, action, repo)
    },
    [data, loading],
  )
  return { can, me: data ?? null, loading }
}
