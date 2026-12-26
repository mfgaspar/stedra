import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { renderApp } from '@/test/render'
import { WorkflowsScreen } from '../WorkflowsScreen'
import { lineOfStep, readableDefinition, stepIds } from '../graph'
import { DEMO_URL, fixtures } from '@/test/msw/handlers'
import { server } from '@/test/msw/server'
import { stringify } from 'yaml'

vi.mock('@/lib/monaco', () => ({ JSON_THEME: 'test', YAML_THEME: 'test', defineThemes: () => {} }))
vi.mock('@monaco-editor/react', () => ({
  default: ({
    value,
    onChange,
    options,
  }: {
    value: string
    onChange?: (text: string) => void
    options: { readOnly: boolean; ariaLabel: string }
  }) => (
    <>
      <pre data-testid="yaml-editor">{value}</pre>
      <textarea
        aria-label={options.ariaLabel}
        value={value}
        readOnly={options.readOnly}
        onChange={(e) => onChange?.(e.target.value)}
      />
    </>
  ),
  loader: { config: () => {} },
}))

const route = '/workflows'
const render = (search = '') => renderApp(<WorkflowsScreen />, { route: route + search, path: '/workflows' })

const nodeIds = (container: HTMLElement) =>
  within(container)
    .getAllByRole('button', { name: / step / })
    .map((b) => b.getAttribute('data-step-id'))

describe('WorkflowsScreen', () => {
  it('retries loading the workflow list after a request failure', async () => {
    let attempts = 0
    server.use(
      http.get(`${DEMO_URL}/workflows`, () => {
        attempts++
        return attempts === 1
          ? HttpResponse.error()
          : HttpResponse.json(fixtures.workflows.filter((w) => w.source !== 'repo'))
      }),
    )
    const user = userEvent.setup()
    render()

    expect(await screen.findByRole('heading', { name: "Can't load the workflows" })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('list', { name: 'Workflow steps' })).toBeInTheDocument()
    expect(attempts).toBe(2)
  })

  it('retries loading the selected workflow after a request failure', async () => {
    let attempts = 0
    server.use(
      http.get(`${DEMO_URL}/workflows/automated`, () => {
        attempts++
        return attempts === 1
          ? HttpResponse.error()
          : HttpResponse.json({
              ...fixtures.workflowAutomated,
              yaml: stringify(readableDefinition(fixtures.workflowAutomated.definition), { lineWidth: 100 }),
              revision: 'fixture-r1',
            })
      }),
    )
    const user = userEvent.setup()
    render()

    expect(await screen.findByRole('heading', { name: "Can't load this workflow" })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('list', { name: 'Workflow steps' })).toBeInTheDocument()
    expect(attempts).toBe(2)
  })

  it('draws the automated workflow’s steps in order, with if, gate and do-while nodes', async () => {
    render()
    const graph = await screen.findByRole('list', { name: 'Workflow steps' })
    expect(nodeIds(graph)).toEqual(stepIds(fixtures.workflowAutomated.definition.steps))
    expect(nodeIds(graph).slice(0, 7)).toEqual([
      'constitution',
      'constitution-run',
      'specify',
      'clarify',
      'clarify-run',
      'clarify-gate',
      'plan',
    ])
    expect(screen.getByRole('button', { name: 'if step clarify' })).toHaveTextContent('{{ not inputs.skip_clarify }}')
    const gate = screen.getByRole('button', { name: 'gate step clarify-gate' })
    expect(gate).toHaveTextContent('approve')
    expect(gate).toHaveTextContent('on_reject: abort')
    const loop = screen.getByRole('button', { name: 'do-while step converge-loop' })
    expect(loop).toHaveTextContent('max_iterations: 3')
    expect(nodeIds(screen.getByRole('list', { name: 'Loop body of converge-loop' }))).toEqual([
      'converge',
      'open-tasks',
      'gaps-check',
      'implement-remaining',
      'remaining-tasks',
    ])
    expect(screen.getByRole('button', { name: 'command step analyze' })).toHaveTextContent('continue_on_error')
    expect(screen.getByRole('button', { name: 'command step specify' })).toHaveTextContent('model: {{ inputs.reasoning }}')
  })

  it('fills the Step Inspector with the selected node', async () => {
    const user = userEvent.setup()
    const { router } = render()
    await user.click(await screen.findByRole('button', { name: 'command step implement' }))
    const dl = screen.getByLabelText('Step implement')
    expect(within(dl).getByText('stedra-implement')).toBeInTheDocument()
    expect(within(dl).getByText('{{ inputs.code }}')).toBeInTheDocument()
    expect(within(dl).getByText('allowed_tools')).toBeInTheDocument()
    expect(router.state.location.search).toContain('step=implement')
    expect(screen.getByRole('button', { name: 'command step implement' })).toHaveAttribute('aria-pressed', 'true')

    await user.click(screen.getByRole('button', { name: 'gate step clarify-gate' }))
    const gate = screen.getByLabelText('Step clarify-gate')
    expect(within(gate).getByText('approve · reject')).toBeInTheDocument()
    expect(within(gate).getByText('abort')).toBeInTheDocument()
  })

  it('shows webhook targets and configured payload in the graph and inspector', async () => {
    const user = userEvent.setup()
    server.use(http.get(`${DEMO_URL}/workflows/automated`, () => HttpResponse.json({
      ...fixtures.workflowAutomated,
      definition: {
        ...fixtures.workflowAutomated.definition,
        steps: [{
          id: 'notify', type: 'webhook', url: 'https://example.com/hooks',
          payload: { event: '{{ inputs.spec }}' }, token_env: 'WEBHOOK_TOKEN',
        }],
      },
    })))
    render()
    const node = await screen.findByRole('button', { name: 'webhook step notify' })
    expect(node).toHaveTextContent('https://example.com/hooks')
    await user.click(node)
    const inspector = screen.getByLabelText('Step notify')
    expect(within(inspector).getByText('https://example.com/hooks')).toBeInTheDocument()
    expect(within(inspector).getByText('{"event":"{{ inputs.spec }}"}')).toBeInTheDocument()
    expect(within(inspector).getByText('WEBHOOK_TOKEN')).toBeInTheDocument()
  })

  it('disables visual authoring while keeping an editable YAML and graph preview', async () => {
    const user = userEvent.setup()
    render()
    const save = await screen.findByRole('button', { name: 'Save as new workflow' })
    expect(save).toBeDisabled()
    expect(await screen.findByRole('textbox', { name: 'Workflow YAML' })).not.toHaveAttribute('readonly')
    expect(screen.getByRole('radio', { name: 'Visual Builder' })).toBeDisabled()
    expect(screen.queryByRole('group', { name: 'Quick add' })).not.toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Workflow steps' })).toBeInTheDocument()
    await user.hover(screen.getByRole('radio', { name: 'Visual Builder' }).parentElement!)
    expect(await screen.findByRole('tooltip')).toHaveTextContent("Visual editing isn't ready yet")
  })

  it('switches between Split and YAML views without enabling Visual Builder', async () => {
    const user = userEvent.setup()
    const { router } = render()
    // Split (default): graph and YAML.
    await screen.findByRole('list', { name: 'Workflow steps' })
    expect(await screen.findByTestId('yaml-editor')).toHaveTextContent('schema_version')
    expect(screen.getByRole('radio', { name: 'Split View' })).toHaveAttribute('aria-checked', 'true')

    await user.click(screen.getByRole('radio', { name: 'YAML Editor' }))
    expect(router.state.location.search).toContain('mode=yaml')
    expect(await screen.findByTestId('yaml-editor')).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Workflow steps' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Split View' }))
    expect(router.state.location.search).not.toContain('mode=yaml')
    expect(screen.getByRole('list', { name: 'Workflow steps' })).toBeInTheDocument()
  })

  it('lists the workflow inputs', async () => {
    render('?mode=visual')
    const inputs = await screen.findByRole('list', { name: 'Workflow inputs' })
    expect(within(inputs).getByText('spec')).toBeInTheDocument()
    expect(within(inputs).getByText('with_skills')).toBeInTheDocument()
    await waitFor(() => expect(within(inputs).getAllByText('required').length).toBeGreaterThan(0))
  })

  it('validates after a pause, updates the graph, and labels an invalid draft as stale', async () => {
    const seen: string[] = []
    server.use(http.post(`${DEMO_URL}/workflows/validate`, async ({ request }) => {
      const { yaml } = (await request.json()) as { yaml: string }
      seen.push(yaml)
      if (yaml.includes('invalid: true')) {
        return HttpResponse.json({ detail: 'steps.0.run: missing command' }, { status: 422 })
      }
      return HttpResponse.json({
        definition: {
          ...fixtures.workflowAutomated.definition,
          steps: [{ ...fixtures.workflowAutomated.definition.steps[0], id: 'preview-step' }],
        },
        effective_hooks: fixtures.workflowAutomated.effective_hooks,
      })
    }))
    render()
    const editor = await screen.findByRole('textbox', { name: 'Workflow YAML' })
    fireEvent.change(editor, { target: { value: 'workflow: changed' } })
    fireEvent.change(editor, { target: { value: 'workflow: changed\nsteps: []' } })
    expect(seen).toHaveLength(0)
    await screen.findByRole('button', { name: 'if step preview-step' })
    expect(seen).toEqual(['workflow: changed\nsteps: []'])
    expect(screen.getByRole('status')).toHaveTextContent('Preview matches YAML')

    fireEvent.change(editor, { target: { value: 'invalid: true' } })
    expect(screen.getByRole('status')).toHaveTextContent('Last valid preview')
    expect(await screen.findByRole('alert')).toHaveTextContent('steps.0.run: missing command')
    expect(screen.getByRole('button', { name: 'if step preview-step' })).toBeInTheDocument()
  })

  it('ignores a validation response for YAML that has since changed', async () => {
    let releaseFirst!: () => void
    const firstPending = new Promise<void>((resolve) => { releaseFirst = resolve })
    let firstFinished = false
    const seen: string[] = []
    server.use(http.post(`${DEMO_URL}/workflows/validate`, async ({ request }) => {
      const { yaml } = (await request.json()) as { yaml: string }
      seen.push(yaml)
      if (yaml === 'first draft') {
        await firstPending
        firstFinished = true
      }
      return HttpResponse.json({
        definition: {
          ...fixtures.workflowAutomated.definition,
          steps: [{ ...fixtures.workflowAutomated.definition.steps[0], id: yaml === 'first draft' ? 'first-preview' : 'second-preview' }],
        },
        effective_hooks: fixtures.workflowAutomated.effective_hooks,
      })
    }))
    render()
    const editor = await screen.findByRole('textbox', { name: 'Workflow YAML' })
    fireEvent.change(editor, { target: { value: 'first draft' } })
    await waitFor(() => expect(seen).toContain('first draft'))
    fireEvent.change(editor, { target: { value: 'second draft' } })
    await screen.findByRole('button', { name: 'if step second-preview' })
    releaseFirst()
    await waitFor(() => expect(firstFinished).toBe(true))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'if step first-preview' })).not.toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'if step second-preview' })).toBeInTheDocument()
  })

  it('validates the current YAML before publishing and reports errors without saving', async () => {
    const calls: string[] = []
    let finishValidation!: () => void
    const pending = new Promise<void>((resolve) => { finishValidation = resolve })
    server.use(
      http.post(`${DEMO_URL}/workflows/validate`, async ({ request }) => {
        calls.push('validate')
        await pending
        const { yaml } = (await request.json()) as { yaml: string }
        return yaml.includes('invalid')
          ? HttpResponse.json({ detail: 'workflow.name: missing' }, { status: 422 })
          : HttpResponse.json({
              definition: fixtures.workflowAutomated.definition,
              effective_hooks: fixtures.workflowAutomated.effective_hooks,
            })
      }),
      http.post(`${DEMO_URL}/workflows`, () => {
        calls.push('publish')
        return HttpResponse.json({ detail: 'Unexpected publish' }, { status: 500 })
      }),
    )
    const user = userEvent.setup()
    render()
    const editor = await screen.findByRole('textbox', { name: 'Workflow YAML' })
    fireEvent.change(editor, { target: { value: 'invalid' } })
    await user.click(screen.getByRole('button', { name: 'Save as new workflow' }))
    expect(screen.getByRole('status')).toHaveTextContent('Validating workflow')
    finishValidation()
    expect(await screen.findByRole('alert')).toHaveTextContent('workflow.name: missing')
    expect(calls).toEqual(['validate'])
    expect(screen.queryByText('Saved successfully')).not.toBeInTheDocument()
  })

  it('publishes a built-in copy under a new ID and confirms success', async () => {
    const calls: string[] = []
    const text = 'workflow: {id: automated-copy, name: Automated copy}\nsteps:\n  - id: test\n    run: echo ok\n'
    server.use(
      http.post(`${DEMO_URL}/workflows/validate`, () => {
        calls.push('validate')
        return HttpResponse.json({
          definition: fixtures.workflowAutomated.definition,
          effective_hooks: fixtures.workflowAutomated.effective_hooks,
        })
      }),
      http.post(`${DEMO_URL}/workflows`, async ({ request }) => {
        const body = (await request.json()) as { yaml: string; based_on: string }
        expect(body).toEqual({ yaml: text, based_on: 'automated' })
        calls.push('publish')
        return HttpResponse.json({
          ...fixtures.workflowAutomated,
          id: 'automated-copy',
          source: 'user',
          definition: { ...fixtures.workflowAutomated.definition, workflow: {
            ...fixtures.workflowAutomated.definition.workflow, id: 'automated-copy', name: 'Automated copy',
          } },
          yaml: text,
          revision: 'r2',
        }, { status: 201 })
      }),
    )
    const user = userEvent.setup()
    const { router } = render()
    fireEvent.change(await screen.findByRole('textbox', { name: 'Workflow YAML' }), { target: { value: text } })
    await user.click(screen.getByRole('button', { name: 'Save as new workflow' }))
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Saved successfully'))
    expect(calls).toEqual(['validate', 'publish'])
    expect(router.state.location.search).toContain('workflow=automated-copy')
  })

  it('updates an installed workflow with its original revision and reports a publish conflict', async () => {
    const installed = {
      ...fixtures.workflowAutomated,
      source: 'user',
      yaml: '# original\nworkflow: {id: automated, name: Automated}\nsteps:\n  - id: test\n    run: echo ok\n',
      revision: 'original-revision',
    }
    let sent: unknown
    server.use(
      http.get(`${DEMO_URL}/workflows/automated`, () => HttpResponse.json(installed)),
      http.post(`${DEMO_URL}/workflows/validate`, () => HttpResponse.json({
        definition: installed.definition, effective_hooks: installed.effective_hooks,
      })),
      http.put(`${DEMO_URL}/workflows/automated`, async ({ request }) => {
        sent = await request.json()
        return HttpResponse.json({ detail: "Workflow 'automated' changed since it was opened; reload before publishing" }, { status: 409 })
      }),
    )
    const user = userEvent.setup()
    render()
    const text = installed.yaml + '# new edit\n'
    fireEvent.change(await screen.findByRole('textbox', { name: 'Workflow YAML' }), { target: { value: text } })
    await user.click(screen.getByRole('button', { name: 'Save & Publish' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('changed since it was opened')
    expect(sent).toEqual({ yaml: text, revision: 'original-revision' })
    expect(screen.getByRole('textbox', { name: 'Workflow YAML' })).toHaveValue(text)
  })

  it('publishes an installed workflow in place and clears the unsaved draft', async () => {
    let current = {
      ...fixtures.workflowAutomated, source: 'user',
      yaml: 'workflow: {id: automated, name: Automated}\nsteps:\n  - id: test\n    run: echo ok\n',
      revision: 'r1',
    }
    server.use(
      http.get(`${DEMO_URL}/workflows/automated`, () => HttpResponse.json(current)),
      http.post(`${DEMO_URL}/workflows/validate`, () => HttpResponse.json({
        definition: current.definition, effective_hooks: current.effective_hooks,
      })),
      http.put(`${DEMO_URL}/workflows/automated`, async ({ request }) => {
        const body = (await request.json()) as { yaml: string; revision: string }
        expect(body.revision).toBe('r1')
        current = { ...current, yaml: body.yaml, revision: 'r2' }
        return HttpResponse.json(current)
      }),
    )
    const user = userEvent.setup()
    render()
    const editor = await screen.findByRole('textbox', { name: 'Workflow YAML' })
    const text = current.yaml + '# retained\n'
    fireEvent.change(editor, { target: { value: text } })
    await user.click(screen.getByRole('button', { name: 'Save & Publish' }))
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Saved successfully'))
    expect(editor).toHaveValue(text)
    expect(screen.getByRole('button', { name: 'Save & Publish' })).toBeDisabled()
  })

  it('keeps YAML read-only for a non-Admin and confirms before discarding a draft', async () => {
    server.use(http.get(`${DEMO_URL}/me`, () => HttpResponse.json({
      ...fixtures.me, admin: false,
    })))
    const { unmount } = render()
    expect(await screen.findByRole('textbox', { name: 'Workflow YAML (read-only)' })).toHaveAttribute('readonly')
    expect(screen.getByRole('button', { name: 'Save as new workflow' })).toBeDisabled()
    expect(screen.getByText('This needs the Admin role')).toBeInTheDocument()
    unmount()

    server.resetHandlers()
    const user = userEvent.setup()
    const { router } = render()
    fireEvent.change(await screen.findByRole('textbox', { name: 'Workflow YAML' }), { target: { value: 'edited YAML' } })
    await user.click(screen.getByRole('combobox', { name: 'Workflow' }))
    await user.click(screen.getByRole('option', { name: /Full spec cycle/i }))
    const dialog = await screen.findByRole('dialog', { name: 'Discard YAML changes?' })
    expect(router.state.location.search).not.toContain('full-cycle')
    await user.click(within(dialog).getByRole('button', { name: 'Keep editing' }))
    expect(screen.getByRole('textbox', { name: 'Workflow YAML' })).toHaveValue('edited YAML')
  })

  it('does not publish when final validation cannot reach the server', async () => {
    let published = false
    server.use(
      http.post(`${DEMO_URL}/workflows/validate`, () => HttpResponse.error()),
      http.post(`${DEMO_URL}/workflows`, () => {
        published = true
        return HttpResponse.json({}, { status: 201 })
      }),
    )
    const user = userEvent.setup()
    render()
    fireEvent.change(await screen.findByRole('textbox', { name: 'Workflow YAML' }), {
      target: { value: 'workflow: changed' },
    })
    await user.click(screen.getByRole('button', { name: 'Save as new workflow' }))
    expect(await screen.findByRole('alert')).toHaveTextContent("Can't reach")
    expect(published).toBe(false)
  })

  it('disables server deletion for built-ins and non-Admins', async () => {
    const user = userEvent.setup()
    const { unmount } = render()
    await screen.findByRole('textbox', { name: 'Workflow YAML' })
    await user.click(screen.getByRole('button', { name: 'Workflow actions' }))
    expect(screen.getByRole('menuitem', { name: 'Delete from server' })).toHaveAttribute('data-disabled')
    expect(screen.getByText('Built-in workflows cannot be deleted.')).toBeInTheDocument()
    unmount()

    server.use(http.get(`${DEMO_URL}/me`, () => HttpResponse.json({ ...fixtures.me, admin: false })))
    render()
    await screen.findByRole('textbox', { name: 'Workflow YAML (read-only)' })
    await user.click(screen.getByRole('button', { name: 'Workflow actions' }))
    expect(screen.getByRole('menuitem', { name: 'Delete from server' })).toHaveAttribute('data-disabled')
  })

  it('confirms deletion of an installed workflow, preserves it on failure, then selects another on success', async () => {
    const installed = {
      ...fixtures.workflowAutomated, id: 'custom', source: 'user',
      definition: { ...fixtures.workflowAutomated.definition, workflow: {
        ...fixtures.workflowAutomated.definition.workflow, id: 'custom', name: 'Custom workflow',
      } },
      yaml: 'workflow: {id: custom, name: Custom workflow}\n',
      revision: 'r1',
    }
    let deleted = false
    let attempts = 0
    server.use(
      http.get(`${DEMO_URL}/workflows`, () => HttpResponse.json([
        ...fixtures.workflows.filter((w) => w.source !== 'repo'),
        ...(!deleted ? [{ id: 'custom', name: 'Custom workflow', version: '1.0', source: 'user' }] : []),
      ])),
      http.get(`${DEMO_URL}/workflows/custom`, () => HttpResponse.json(installed)),
      http.delete(`${DEMO_URL}/workflows/custom`, ({ request }) => {
        expect(new URL(request.url).searchParams.get('revision')).toBe('r1')
        attempts++
        if (attempts === 1) return HttpResponse.json({ detail: "Project 'app' still uses this workflow" }, { status: 409 })
        deleted = true
        return HttpResponse.json({ removed: 'custom' })
      }),
    )
    const user = userEvent.setup()
    const { router } = render('?workflow=custom')
    const editor = await screen.findByRole('textbox', { name: 'Workflow YAML' })
    fireEvent.change(editor, { target: { value: installed.yaml + '# unsaved\n' } })
    await user.click(screen.getByRole('button', { name: 'Workflow actions' }))
    await user.click(screen.getByRole('menuitem', { name: 'Delete from server' }))
    const dialog = await screen.findByRole('dialog', { name: 'Delete Custom workflow from server?' })
    expect(dialog).toHaveTextContent('unpublished YAML changes will be discarded')
    expect(attempts).toBe(0)
    await user.click(within(dialog).getByRole('button', { name: 'Delete from server' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent("Project 'app' still uses this workflow")
    expect(editor).toHaveValue(installed.yaml + '# unsaved\n')
    await user.click(within(dialog).getByRole('button', { name: 'Delete from server' }))
    await waitFor(() => expect(router.state.location.search).not.toContain('workflow=custom'))
    expect(attempts).toBe(2)
    expect(await screen.findByRole('status')).toHaveTextContent('Published workflow')
    expect(screen.queryByRole('dialog', { name: 'Delete Custom workflow from server?' })).not.toBeInTheDocument()
  })
})

describe('workflow YAML', () => {
  it('finds a step’s id line', () => {
    const text = stringify(readableDefinition(fixtures.workflowAutomated.definition))
    const line = lineOfStep(text, 'clarify-gate')
    expect(line).not.toBeNull()
    expect(text.split('\n')[line! - 1]).toMatch(/id: clarify-gate$/)
    expect(text).not.toMatch(/: null$/m)
  })
})
