import { ArrowRightIcon } from '@radix-ui/react-icons'
import { useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useCan } from '@/api/access'
import { errorMessage } from '@/api/client'
import { useAddRepo, useRepo } from '@/api/queries'
import type { AddRepoBody } from '@/api/types'
import { projectPath } from '@/shell/format'
import { Page } from '@/shell/Page'
import { useIsMobile } from '@/shell/useIsMobile'
import {
  Button,
  Eyebrow,
  Field,
  Input,
  Textarea,
  Tip,
  ToggleGroup,
  ToggleGroupItem,
  toast,
} from '@/ui'
import { ChipInput } from './ChipInput'
import { useProjectMeta } from './projectMeta'
import { StepTransition, WizardOnMobile, WizardSteps } from './WizardSteps'

type Target = 'path' | 'url'

/** Screen 1: new project, metadata and Intention Foundation (/new-project, `?repo=` resumes one). */
export function ProjectNewScreen() {
  const mobile = useIsMobile()
  if (mobile) return <WizardOnMobile />
  return <ProjectNew />
}

function ProjectNew() {
  const [params] = useSearchParams()
  const repoName = params.get('repo') ?? undefined
  const navigate = useNavigate()
  const { can } = useCan()
  const repo = useRepo(repoName)
  const exists = !!repoName && !!repo.data
  const { meta, update, adopt } = useProjectMeta(repoName)
  const addRepo = useAddRepo()

  const [name, setName] = useState('')
  const [target, setTarget] = useState<Target>('path')
  const [path, setPath] = useState('')
  const [url, setUrl] = useState('')
  const [nameError, setNameError] = useState<string | null>(null)
  const [targetError, setTargetError] = useState<string | null>(null)

  const admin = can('admin')

  const create = (e: FormEvent) => {
    e.preventDefault()
    if (exists || addRepo.isPending) return
    const n = name.trim()
    const t = (target === 'path' ? path : url).trim()
    setNameError(n ? null : 'Give the project a name')
    setTargetError(t ? null : target === 'path' ? 'Give the path of the repo on the server' : 'Give the git URL to clone')
    if (!n || !t) return
    const body: AddRepoBody = target === 'path' ? { path: t, name: n } : { url: t, name: n }
    addRepo.mutate(body, {
      onSuccess: (created) => {
        adopt(created.name)
        toast({ variant: 'success', title: `Project ${created.name} created` })
        navigate(projectPath(created.name, 'foundation'))
      },
    })
  }

  const forwardReason = !exists ? 'Create the project first' : undefined

  const saveAndExit = () => {
    navigate(exists && repoName ? projectPath(repoName) : '/')
  }

  return (
    <Page fill className="desk:overflow-y-auto">
      <StepTransition step="1">
        <div className="flex flex-col gap-8">
          <header className="flex flex-col gap-4">
            <WizardSteps current={1} />
            <div className="flex flex-col gap-2">
              <Eyebrow>New project</Eyebrow>
              <h1 className="text-display font-semibold">
                {exists ? repo.data?.name : 'Set up a project.'}
              </h1>
              <p className="max-w-2xl text-muted">
                A project is a repo on the Stedra server. Register it, then use Intention &amp; Foundation
                to shape the project documents through a conversation with your coding agent.
              </p>
            </div>
          </header>

          {repoName && repo.isError && (
            <p role="alert" className="font-mono text-sm text-critical-ink">
              Can’t open {repoName}: {errorMessage(repo.error)}
            </p>
          )}

          <div className="grid gap-6 lg:grid-cols-[minmax(300px,360px)_1fr]">
            {/* Metadata column */}
            <form onSubmit={create} className="flex flex-col gap-5" aria-label="Project details" noValidate>
              <Field label="Project Name" required={!exists} error={nameError} hint={exists ? undefined : 'Becomes the repo name on the server'}>
                <Input
                  value={exists ? (repo.data?.name ?? '') : name}
                  readOnly={exists}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="billing-engine-v2"
                  autoComplete="off"
                />
              </Field>

              <div className="flex flex-col gap-2">
                <span id="target-label" className="font-mono text-xs font-semibold">
                  Repository Target
                </span>
                {exists ? (
                  <p className="rounded-control border border-line bg-paper px-4 py-3 font-mono text-xs break-all">
                    {repo.data?.origin_url ?? repo.data?.path}
                  </p>
                ) : (
                  <>
                    <ToggleGroup
                      aria-labelledby="target-label"
                      value={target}
                      onValueChange={(v) => setTarget(v as Target)}
                      className="self-start"
                    >
                      <ToggleGroupItem value="path">Existing path</ToggleGroupItem>
                      <ToggleGroupItem value="url">Git URL</ToggleGroupItem>
                    </ToggleGroup>
                    {target === 'path' ? (
                      <Field label="Path on the server" error={targetError} hint="A git repo on the server machine, not this computer">
                        <Input value={path} onChange={(e) => setPath(e.target.value)} placeholder="/srv/repos/billing-engine-v2" />
                      </Field>
                    ) : (
                      <Field label="Git URL" error={targetError} hint="The server clones it">
                        <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/acme/billing-engine-v2.git" />
                      </Field>
                    )}
                  </>
                )}
              </div>

              <Field label="Stack Tags" hint="Enter or comma adds a tag. Kept on this device only.">
                <ChipInput value={meta.tags} onChange={(tags) => update({ tags })} placeholder="python, fastapi…" noun="tag" />
              </Field>

              <Field label="Project Description" hint="Kept on this device only.">
                <Textarea
                  rows={4}
                  value={meta.description}
                  onChange={(e) => update({ description: e.target.value })}
                  placeholder="What the project is for"
                />
              </Field>

              {!exists && (
                <div className="flex flex-col gap-2">
                  <Tip content={admin.allowed ? undefined : admin.reason}>
                    <Button type="submit" variant="primary" disabled={!admin.allowed} loading={addRepo.isPending}>
                      Create project
                    </Button>
                  </Tip>
                  {addRepo.isError && (
                    <p role="alert" className="font-mono text-xs text-critical-ink">
                      {errorMessage(addRepo.error)}
                    </p>
                  )}
                </div>
              )}
            </form>

            <Placeholder
              title="Intention & Foundation"
              text={exists ? 'Continue the project conversation in Intention & Foundation.' : 'Create the project to start Intention & Foundation.'}
            />
          </div>

          <footer className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-5">
            <Button variant="secondary" onClick={saveAndExit}>
              {exists ? 'Save & Exit' : 'Cancel setup'}
            </Button>
            <Tip content={forwardReason}>
              <Button
                variant="primary"
                disabled={!exists}
                onClick={() => repoName && navigate(projectPath(repoName, 'foundation'))}
              >
                Open Intention &amp; Foundation <ArrowRightIcon />
              </Button>
            </Tip>
          </footer>
        </div>
      </StepTransition>
    </Page>
  )
}

function Placeholder({ title, text }: { title: string; text: string }) {
  return (
    <section className="flex flex-col gap-2 rounded-sm border border-dashed border-line-strong p-6">
      <Eyebrow as="h2">{title}</Eyebrow>
      <p className="text-sm text-muted">{text}</p>
    </section>
  )
}

export default ProjectNewScreen
