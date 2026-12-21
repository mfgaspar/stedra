import { ArrowLeftIcon, DesktopIcon } from '@radix-ui/react-icons'
import type { ReactNode } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { errorMessage } from '@/api/client'
import { useWorkItem } from '@/api/queries'
import { Breadcrumb, type Crumb } from '@/shell/Breadcrumb'
import { useDateRange } from '@/shell/dateRange'
import { projectPath } from '@/shell/format'
import { Page, ScreenSkeleton } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import { Button, EmptyState, Eyebrow, Panel, Tabs, TabsContent, TabsList, TabsTrigger } from '@/ui'
import { ImportPanel } from './ImportPanel'
import { WorkItemForm } from './WorkItemForm'

/** Screen 3b: create and import work items (/p/:repo/new) and edit a pending one (/p/:repo/items/:key/edit). */
export function WorkItemNewScreen() {
  const { repo = '', key } = useParams()
  const isMobile = useIsMobile()
  const range = useDateRange()
  const queue = projectPath(repo) + range.search

  if (isMobile && key) {
    return (
      <Page>
        <EmptyState
          icon={<DesktopIcon />}
          title="Edit work items from the desktop or a wider window"
          description="On a phone you can import upstream work items, follow the queue and act on items."
          action={<BackToQueue to={queue} />}
        />
      </Page>
    )
  }

  return key ? (
    <EditView repo={repo} itemKey={key} queue={queue} />
  ) : (
    <CreateView repo={repo} queue={queue} mobile={isMobile} />
  )
}

function BackToQueue({ to }: { to: string }) {
  return (
    <Button asChild variant="secondary">
      <Link to={to}>
        <ArrowLeftIcon aria-hidden />
        Back to Queue
      </Link>
    </Button>
  )
}

function Header({
  repo,
  trail,
  eyebrow,
  title,
  queue,
}: {
  repo: string
  trail: Crumb[]
  eyebrow: string
  title: ReactNode
  queue: string
}) {
  return (
    <header className="mb-1 flex flex-col gap-4">
      <Breadcrumb repo={repo} trail={trail} />
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-2">
          <Eyebrow>{eyebrow}</Eyebrow>
          <h1 className="text-heading font-semibold md:text-display">{title}</h1>
        </div>
        <BackToQueue to={queue} />
      </div>
    </header>
  )
}

function CreateView({ repo, queue, mobile }: { repo: string; queue: string; mobile: boolean }) {
  const [params, setParams] = useSearchParams()
  const tab = mobile || params.get('tab') === 'import' ? 'import' : 'create'
  const setTab = (next: string) =>
    setParams(
      (prev) => {
        const p = new URLSearchParams(prev)
        if (next === 'import') p.set('tab', 'import')
        else p.delete('tab')
        return p
      },
      { replace: true },
    )

  return (
    <Page fill className="desk:overflow-y-auto pb-4 md:pb-4">
      <Header
        repo={repo}
        trail={[{ label: 'New work item' }]}
        eyebrow="New work item"
        title="New Feature / Bug"
        queue={queue}
      />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList aria-label="How to add work">
          {!mobile && <TabsTrigger value="create">Create</TabsTrigger>}
          <TabsTrigger value="import">Import from upstream</TabsTrigger>
        </TabsList>
        {!mobile && (
          <TabsContent value="create" className="pt-1">
            <WorkItemForm repo={repo} />
          </TabsContent>
        )}
        <TabsContent value="import" className="pt-1">
          <ImportPanel repo={repo} />
        </TabsContent>
      </Tabs>
    </Page>
  )
}

function EditView({ repo, itemKey, queue }: { repo: string; itemKey: string; queue: string }) {
  const item = useWorkItem(repo, itemKey)
  const itemPath = projectPath(repo, `items/${encodeURIComponent(itemKey)}`)

  if (item.isPending) return <ScreenSkeleton />

  const header = (
    <Header
      repo={repo}
      trail={[{ label: itemKey, to: itemPath }, { label: 'Edit' }]}
      eyebrow="Edit work item"
      title={
        <>
          Edit <span className="font-mono">{itemKey}</span>
        </>
      }
      queue={queue}
    />
  )

  if (item.isError) {
    return (
      <Page>
        {header}
        <Panel title="Can't load the work item">
          <p className="font-mono text-sm text-critical-ink">{errorMessage(item.error)}</p>
          <Button className="mt-4" variant="secondary" onClick={() => void item.refetch()}>
            Try again
          </Button>
        </Panel>
      </Page>
    )
  }

  return (
    <Page fill className="desk:overflow-y-auto">
      {header}
      {(item.data.status === 'pending' || item.data.status === 'queued') ? (
        <WorkItemForm key={item.data.key} repo={repo} item={item.data} />
      ) : (
        <EmptyState
          title="Only pending items can be edited"
          description={`${itemKey} has already started; follow it on its page.`}
          action={
            <Button asChild variant="secondary">
              <Link to={itemPath}>Open {itemKey}</Link>
            </Button>
          }
        />
      )}
    </Page>
  )
}

export default WorkItemNewScreen
