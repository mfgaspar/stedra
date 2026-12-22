import { DownloadIcon } from '@radix-ui/react-icons'
import { useMemo } from 'react'
import { seesWholeRepoAudit, useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import { useAudit, useExportAuditCsv, useRepos } from '@/api/queries'
import { Page, Pane } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import { Button, EmptyState, Eyebrow, Panel, Skeleton, toast } from '@/ui'
import { AuditFiltersBar } from './AuditFiltersBar'
import { AuditCards, AuditTable } from './AuditEntries'
import { useAuditFilters } from './useAuditFilters'

export const CSV_FILENAME = 'stedra-audit.csv'
/** Entries per page (Load older fetches the next one). */
export const PAGE_SIZE = 50

/** Save text as a file: a Blob behind a temporary link (works on the web and in Electron). */
export function saveTextFile(text: string, filename: string, type = 'text/csv') {
  const blob = new Blob([text], { type: `${type};charset=utf-8` })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.rel = 'noopener'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}

/** Screen 6: the audit trail (/audit). */
export function AuditScreen() {
  const isMobile = useIsMobile()
  const { me } = useCan()
  const f = useAuditFilters()
  const pageFilters = useMemo(() => ({ ...f.filters, limit: PAGE_SIZE }), [f.filters])
  const audit = useAudit(pageFilters)
  const repos = useRepos()
  const exportCsv = useExportAuditCsv()

  const repoNames = useMemo(() => Object.fromEntries((repos.data ?? []).map((r) => [r.id, r.name])), [repos.data])
  const entries = useMemo(() => audit.data?.pages.flatMap((p) => p.entries) ?? [], [audit.data])
  const deniedCount = entries.filter((e) => e.result === 'denied').length

  const superRepos = me ? Object.entries(me.repos).filter(([, r]) => r === 'superuser').map(([n]) => n) : []
  const repo = f.values.repo
  const scope = me?.admin
    ? 'You’re an Admin: you see every entry.'
    : repo
      ? seesWholeRepoAudit(me, repo)
        ? `You see every entry of ${repo} (Superuser).`
        : `You see only your own entries in ${repo}; its Superusers see all of them.`
      : superRepos.length
        ? `You see your own entries and every entry of ${superRepos.join(', ')} (Superuser).`
        : 'You see your own entries.'

  const onExport = async () => {
    try {
      const csv = await exportCsv.mutateAsync(f.filters)
      saveTextFile(csv, CSV_FILENAME)
      const rows = Math.max(0, csv.split('\n').filter(Boolean).length - 1)
      toast({ variant: 'success', title: 'Exported the audit', description: `${rows} rows in ${CSV_FILENAME}` })
    } catch {
      // The mutation cache shows the server's detail in a toast.
    }
  }

  return (
    <Page fill className="flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1.5">
          <Eyebrow>Audit trail</Eyebrow>
          <h1 className="text-heading font-semibold">Who did what</h1>
          <p className="max-w-3xl text-sm text-muted">
            Admins see every entry; everyone else sees their own entries and those of the projects where they are
            Superuser. {me && <span className="text-ink">{scope}</span>}
          </p>
        </div>
        <Button variant="secondary" onClick={() => void onExport()} loading={exportCsv.isPending}>
          <DownloadIcon />
          Export CSV
        </Button>
      </header>

      <Panel>
        <AuditFiltersBar f={f} />
      </Panel>

      <Pane role="region" aria-label="Audit results" className="flex flex-col gap-4">
        {audit.isError ? (
          <Panel title="Can't load the audit">
            <p role="alert" className="font-mono text-sm text-critical-ink">
              {errorMessage(audit.error)}
            </p>
          </Panel>
        ) : audit.isPending ? (
          <div role="status" aria-label="Loading the audit" className="flex flex-col gap-2">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : entries.length === 0 ? (
          <EmptyState
            title="No entries"
            description={f.active ? 'Nothing matches these filters.' : 'Nothing has been audited yet.'}
            action={
              f.active ? (
                <Button variant="secondary" size="sm" onClick={f.clear}>
                  Clear filters
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            {isMobile ? (
              <AuditCards entries={entries} repoNames={repoNames} />
            ) : (
              <Panel flush>
                <AuditTable entries={entries} repoNames={repoNames} />
              </Panel>
            )}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="font-mono text-xs text-muted" aria-live="polite">
                {entries.length} {entries.length === 1 ? 'entry' : 'entries'}
                {deniedCount > 0 && ` · ${deniedCount} denied`}
                {audit.hasNextPage ? ' · older entries available' : ' · that’s all'}
              </p>
              {audit.hasNextPage && (
                <Button variant="secondary" onClick={() => void audit.fetchNextPage()} loading={audit.isFetchingNextPage}>
                  Load older
                </Button>
              )}
            </div>
          </>
        )}
      </Pane>
    </Page>
  )
}

export default AuditScreen
