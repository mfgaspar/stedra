import { useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { errorMessage } from '@/api/client'
import type { SessionState } from '@/api/servers'
import { useServers } from '@/api/ServersProvider'
import type { ServerConn } from '@/platform/bridge'
import { sessionLabel, StatusDot } from '@/shell/StatusDot'
import { Wordmark } from '@/shell/Wordmark'
import {
  Badge,
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogTrigger,
  Eyebrow,
  Field,
  Input,
  toast,
} from '@/ui'

/**
 * Screen 0: the servers this app knows, sign-in per server, and adding one by URL. Laid out
 * as DESIGN.md's sign-in panel: eyebrow, 36 px Archivo heading, one 640 px column.
 */
export function ConnectScreen() {
  const { ready, servers, activeId } = useServers()
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-header items-center border-b border-line bg-paper px-4 lg:px-6">
        <Wordmark to="/" />
      </header>
      <main id="main" className="mx-auto flex w-full max-w-[640px] flex-col gap-10 px-4 py-12 md:py-16">
        <div className="flex flex-col gap-3">
          <Eyebrow>Connect</Eyebrow>
          <h1 className="text-display font-semibold">Connect to a Stedra server.</h1>
          <p className="text-muted">
            Add each server you work with. Sign-in is per server; a server without sign-in is used as it is.
          </p>
        </div>

        {ready && servers.length > 0 && (
          <section aria-labelledby="servers-heading" className="flex flex-col gap-3">
            <h2 id="servers-heading" className="font-mono text-xs font-semibold tracking-wider uppercase">
              Servers
            </h2>
            <ul className="flex flex-col gap-3">
              {servers.map((s) => (
                <ServerRow key={s.id} server={s} active={s.id === activeId} />
              ))}
            </ul>
          </section>
        )}

        <AddServerForm first={ready && servers.length === 0} />
      </main>
    </div>
  )
}

function ServerRow({ server, active }: { server: ServerConn; active: boolean }) {
  const { session, setActive, signIn, signOut } = useServers()
  const navigate = useNavigate()
  const state: SessionState = session(server.id)
  const [busy, setBusy] = useState(false)

  const open = () => {
    setActive(server.id)
    navigate('/')
  }
  const doSignIn = async () => {
    setBusy(true)
    try {
      setActive(server.id)
      await signIn(server.id, '/')
    } catch (err) {
      toast({ variant: 'error', title: `Couldn't sign in to ${server.name}`, description: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className="flex flex-col gap-3 rounded-sm border border-line bg-card p-4" aria-label={server.name}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="flex items-center gap-2 font-mono text-sm font-bold">
            <span className="truncate">{server.name}</span>
            {active && <Badge variant="outline">Active</Badge>}
          </p>
          <p className="truncate font-mono text-xs text-muted">{server.url}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
          <Badge variant="neutral" className="tabular-nums">
            v{server.version}
          </Badge>
          <Badge variant={server.auth.enabled ? 'info' : 'neutral'}>
            {server.auth.enabled ? 'Sign-in on' : 'Sign-in off'}
          </Badge>
          <span className="inline-flex items-center gap-1.5">
            <StatusDot session={state} />
            {sessionLabel[state]}
          </span>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {state === 'signed_out' ? (
          <>
            <Button variant="primary" size="sm" loading={busy} onClick={() => void doSignIn()}>
              Sign in
            </Button>
            <Button variant="secondary" size="sm" onClick={open}>
              Open
            </Button>
          </>
        ) : (
          <>
            <Button variant="primary" size="sm" onClick={open}>
              Open
            </Button>
            {(state === 'signed_in' || state === 'reconnecting') && (
              <Button variant="secondary" size="sm" onClick={() => void signOut(server.id)}>
                Sign out
              </Button>
            )}
          </>
        )}
        <div className="ml-auto flex gap-1">
          <RenameDialog server={server} />
          <RemoveDialog server={server} />
        </div>
      </div>
    </li>
  )
}

function RenameDialog({ server }: { server: ServerConn }) {
  const { rename } = useServers()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState(server.name)
  const [error, setError] = useState<string | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await rename(server.id, name)
      setOpen(false)
    } catch (err) {
      setError(errorMessage(err))
    }
  }
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o)
        if (o) {
          setName(server.name)
          setError(null)
        }
      }}
    >
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm">
          Rename
        </Button>
      </DialogTrigger>
      <DialogContent title={`Rename ${server.name}`} description="The name is only shown in this app." size="sm">
        <form onSubmit={(e) => void submit(e)}>
          <Field label="Name" error={error ?? undefined} required>
            <Input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
          </Field>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="ghost">Cancel</Button>
            </DialogClose>
            <Button type="submit" variant="primary">
              Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function RemoveDialog({ server }: { server: ServerConn }) {
  const { remove } = useServers()
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm">
          Remove
        </Button>
      </DialogTrigger>
      <DialogContent
        title={`Remove ${server.name}?`}
        description="The app forgets this server and your sign-in to it. Nothing changes on the server."
        size="sm"
      >
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">Cancel</Button>
          </DialogClose>
          <DialogClose asChild>
            <Button variant="danger" onClick={() => void remove(server.id)}>
              Remove
            </Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function AddServerForm({ first }: { first: boolean }) {
  const { add, setActive } = useServers()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [url, setUrl] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const conn = await add(url)
      setUrl('')
      setActive(conn.id)
      toast({ variant: 'success', title: `Connected to ${conn.name}` })
      if (first && !conn.auth.enabled) navigate('/')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="add-heading" className="flex flex-col gap-4">
      <h2 id="add-heading" className="font-mono text-xs font-semibold tracking-wider uppercase">
        {first ? 'Add your first server' : 'Add a server'}
      </h2>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" aria-label="Add a server">
        <Field label="Server URL" hint="For example http://127.0.0.1:8765" error={error ?? undefined}>
          <Input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://stedra.example.com"
            inputMode="url"
            autoComplete="url"
            spellCheck={false}
            autoFocus={first || params.get('add') === '1'}
          />
        </Field>
        <div>
          <Button type="submit" variant="primary" loading={busy} disabled={!url.trim()}>
            Connect
          </Button>
        </div>
      </form>
    </section>
  )
}

export default ConnectScreen
