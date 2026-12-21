import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useConn, useRepos } from '@/api/queries'
import { platform } from '@/platform'
import { Badge, Button, Popover, PopoverAnchor, PopoverContent } from '@/ui'
import { usePendingHref } from './AdvisoryLists'
import { useStartTour } from './toTourStart'
import { useActionNeededNotifications } from './useActionNeededNotifications'
import { useAdvisory } from './useAdvisory'

/** The top bar's "Needs your attention": how many actions are needed; click starts the top available tour. */
export function AdvisoryButton() {
  const repos = useRepos()
  const { conn } = useConn()
  const names = (repos.data ?? []).map((r) => r.name)
  const { lists, loading, failed, nothing } = useAdvisory(names)
  useActionNeededNotifications({
    serverId: conn?.serverId ?? null,
    rows: lists.forYou,
    loading: repos.isPending || repos.data === undefined || loading,
    notifications: platform.desktopNotifications,
  })
  const startTour = useStartTour(lists)
  const pendingHref = usePendingHref()
  const [open, setOpen] = useState(false)
  // Rows without a tour (questions, stalled) would only open the item: a toured one goes first.
  const first = lists.forYou.find((r) => r.suggestion.tour) ?? lists.forYou[0]
  const label =
    lists.badge > 0
      ? `Needs your attention, ${lists.badge} action${lists.badge === 1 ? '' : 's'} needed`
      : 'Needs your attention'
  // Manual not-started items are counted, not rows: nothing to start a tour on, but not nothing either.
  const onlyPending = lists.forYou.length === 0 && lists.pending.length > 0
  const couldnt = failed.length > 0 && `Couldn't load ${failed.length} project${failed.length === 1 ? '' : 's'}.`
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverAnchor asChild>
        <Button
          variant="ghost"
          size="sm"
          aria-label={label}
          className="shrink-0"
          onClick={() => (first ? startTour(first) : setOpen((o) => !o))}
        >
          Needs your attention
          {lists.badge > 0 && <Badge variant="attention" aria-hidden>{lists.badge}</Badge>}
        </Button>
      </PopoverAnchor>
      <PopoverContent align="end" className="flex flex-col gap-1 text-sm">
        {repos.isPending || loading ? (
          <p role="status">Loading…</p>
        ) : repos.isError ? (
          <p>Couldn't load the projects.</p>
        ) : (
          <>
            {(nothing || onlyPending) && <p>Nothing needs you right now.</p>}
            {onlyPending &&
              lists.pending.map((p) => (
                <p key={p.repo}>
                  <Link to={pendingHref(p.repo)} onClick={() => setOpen(false)} className="hover:underline">
                    <em>{p.count}</em> not started yet in <em>{p.repo}</em>
                  </Link>
                </p>
              ))}
            {couldnt && <p className="text-muted">{couldnt}</p>}
          </>
        )}
      </PopoverContent>
    </Popover>
  )
}
