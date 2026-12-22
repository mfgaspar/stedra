import { ArrowLeftIcon } from '@radix-ui/react-icons'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ROLE_LABEL, useCan } from '@/api/access'
import { Breadcrumb } from '@/shell/Breadcrumb'
import { Page } from '@/shell/Page'
import { projectPath } from '@/shell/format'
import { Badge, Eyebrow, Tabs, TabsContent, TabsList, TabsTrigger } from '@/ui'
import { IntegrationsPanel } from './IntegrationsPanel'
import { MembersPanel } from './MembersPanel'
import { RepoSettingsForm } from './RepoSettingsForm'
import { RolesPanel } from './RolesPanel'

type Tab = 'members' | 'settings' | 'integrations'

/** Screen 7: project members and settings (/p/:repo/settings). */
export function RepoSettingsScreen() {
  const { repo = '' } = useParams()
  const { me } = useCan()
  const [params, setParams] = useSearchParams()
  const requestedTab = params.get('tab')
  const tab: Tab = requestedTab === 'settings' || requestedTab === 'integrations' ? requestedTab : 'members'
  const role = me?.repos[repo]

  return (
    <Page fill className="flex flex-col gap-4 desk:overflow-y-auto">
      <Breadcrumb repo={repo} trail={[{ label: 'Settings' }]} />
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1.5">
          <Eyebrow>Settings · {repo}</Eyebrow>
          <h1 className="text-heading font-semibold">Members and settings</h1>
          <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
            Your role here:{' '}
            {me?.admin ? <Badge>Admin</Badge> : role ? <Badge variant="outline">{ROLE_LABEL[role]}</Badge> : <Badge>none (read only)</Badge>}
          </p>
        </div>
        <Link
          to={projectPath(repo)}
          className="inline-flex min-h-11 items-center gap-2 font-mono text-xs font-semibold text-muted hover:text-ink"
        >
          <ArrowLeftIcon aria-hidden /> Back to the project
        </Link>
      </header>
      <div
        className={
          tab === 'members'
            ? 'grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_340px]'
            : 'grid grid-cols-1 items-start gap-4'
        }
      >
        <Tabs
          value={tab}
          onValueChange={(v) =>
            setParams(
              (prev) => {
                const next = new URLSearchParams(prev)
                if (v === 'members') next.delete('tab')
                else next.set('tab', v)
                return next
              },
              { replace: true },
            )
          }
        >
          <TabsList aria-label="Project settings">
            <TabsTrigger value="members">Members</TabsTrigger>
            <TabsTrigger value="settings">Repo settings</TabsTrigger>
            <TabsTrigger value="integrations">Integrations</TabsTrigger>
          </TabsList>
          <TabsContent value="members">
            <MembersPanel repo={repo} />
          </TabsContent>
          <TabsContent value="settings">
            <RepoSettingsForm repo={repo} />
          </TabsContent>
          <TabsContent value="integrations">
            <IntegrationsPanel repo={repo} />
          </TabsContent>
        </Tabs>
        {tab === 'members' && <RolesPanel className="lg:mt-14" />}
      </div>
    </Page>
  )
}

export default RepoSettingsScreen
