import { engineChoices } from '@/api/engines'
import {
  DotsHorizontalIcon,
  GearIcon,
  InfoCircledIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  ReloadIcon,
} from '@radix-ui/react-icons'
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import {
  Avatar,
  Badge,
  Button,
  Checkbox,
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogTrigger,
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  EmptyState,
  Eyebrow,
  Field,
  IconButton,
  Input,
  Kbd,
  Panel,
  Popover,
  PopoverContent,
  PopoverTrigger,
  Progress,
  RadioGroup,
  RadioGroupItem,
  ScrollArea,
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  Separator,
  Sheet,
  SheetContent,
  SheetTrigger,
  Skeleton,
  Spinner,
  StatusBadge,
  Switch,
  Table,
  TBody,
  Td,
  Terminal,
  Th,
  THead,
  Tip,
  Tr,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
  ToggleGroup,
  ToggleGroupItem,
  toast,
  type TerminalLine,
} from '@/ui'

/** Visual QA page: every UI kit component in every variant and state. Route: /dev/ui. */
export function UiGallery() {
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-30 flex h-header items-center justify-between border-b border-line bg-paper px-6">
        <Link to="/" className="font-sans text-base font-bold">
          Stedra
        </Link>
        <span className="font-mono text-xs font-semibold text-muted">/dev/ui · UI kit gallery</span>
      </header>
      <main className="mx-auto flex max-w-[1400px] flex-col gap-10 px-6 py-10">
        <div className="flex flex-col gap-3">
          <Eyebrow>Design system</Eyebrow>
          <h1 className="text-display font-semibold">UI kit</h1>
          <p className="max-w-2xl text-muted">
            Radix primitives with the OFE tokens: paper and ink, 1px hairlines, no shadows, Archivo for prose and
            JetBrains Mono for controls. Tab through the page to check the focus ring.
          </p>
        </div>
        <Typography />
        <Colours />
        <Buttons />
        <Forms />
        <Choices />
        <Overlays />
        <StatusAndBadges />
        <DataDisplay />
        <TerminalDemo />
        <Feedback />
      </main>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Panel title={title}>
      <div className="flex flex-col gap-6">{children}</div>
    </Panel>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <span className="font-mono text-caption font-semibold tracking-wider text-muted uppercase">{label}</span>
      <div className="flex flex-wrap items-center gap-3">{children}</div>
    </div>
  )
}

function Typography() {
  return (
    <Section title="Typography">
      <p className="text-display font-semibold">Display 36 · Archivo</p>
      <p className="text-heading font-semibold">Heading 24 · Archivo</p>
      <p className="text-base">Body 16 · Archivo — running text stays in Archivo.</p>
      <p className="font-mono text-sm font-bold">Label 14 · JetBrains Mono 700</p>
      <p className="font-mono text-xs font-semibold">Label 12 · JetBrains Mono 600</p>
      <p className="text-caption text-muted">Caption 10 · Archivo</p>
      <p className="font-mono text-heading tabular-nums">$1,284.07 · 0123456789</p>
    </Section>
  )
}

const SWATCHES = [
  ['paper', 'bg-paper'],
  ['paper-2', 'bg-paper-2'],
  ['card', 'bg-card'],
  ['ink', 'bg-ink'],
  ['muted', 'bg-muted'],
  ['line', 'bg-line'],
  ['line-strong', 'bg-line-strong'],
  ['canvas', 'bg-canvas'],
  ['critical', 'bg-critical'],
  ['critical-surface', 'bg-critical-surface'],
  ['info-tint', 'bg-info-tint'],
  ['positive-tint', 'bg-positive-tint'],
  ['attention-tint', 'bg-attention-tint'],
] as const

function Colours() {
  return (
    <Section title="Colour tokens">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
        {SWATCHES.map(([name, cls]) => (
          <div key={name} className="flex flex-col gap-1.5">
            <div className={`h-12 rounded-sm border border-line ${cls}`} />
            <span className="font-mono text-xs">{name}</span>
          </div>
        ))}
      </div>
    </Section>
  )
}

function Buttons() {
  const [loading, setLoading] = useState(false)
  return (
    <Section title="Buttons">
      <Row label="Variants (one primary per row)">
        <Button variant="primary">Start run</Button>
        <Button variant="secondary">Create &amp; Queue</Button>
        <Button variant="tertiary">Inspect</Button>
        <Button variant="ghost">Cancel</Button>
      </Row>
      <Row label="Danger (destructive only)">
        <Button variant="danger">Abort run</Button>
        <Button variant="secondary">Keep running</Button>
      </Row>
      <Row label="Sizes">
        <Button size="sm">Small</Button>
        <Button size="md">Medium</Button>
        <Button size="lg">Large</Button>
      </Row>
      <Row label="With icons">
        <Button variant="primary">
          <PlusIcon /> New Feature / Bug
        </Button>
        <Button>
          <ReloadIcon /> Refresh
        </Button>
      </Row>
      <Row label="States">
        <Button variant="primary" loading={loading} onClick={() => setLoading(true)}>
          {loading ? 'Starting…' : 'Click to load'}
        </Button>
        <Button onClick={() => setLoading(false)}>Reset</Button>
        <Button variant="primary" disabled>
          Disabled primary
        </Button>
        <Button variant="danger" disabled>
          Disabled danger
        </Button>
        <Tip content="Approving needs the Tech lead role">
          <Button disabled>Approve (role-gated)</Button>
        </Tip>
      </Row>
      <Row label="asChild (router link)">
        <Button asChild variant="tertiary">
          <Link to="/">Home link styled as a button</Link>
        </Button>
      </Row>
      <Row label="Icon buttons">
        <IconButton aria-label="Settings">
          <GearIcon />
        </IconButton>
        <IconButton aria-label="Search" variant="secondary">
          <MagnifyingGlassIcon />
        </IconButton>
        <IconButton aria-label="More" variant="tertiary" size="sm">
          <DotsHorizontalIcon />
        </IconButton>
        <IconButton aria-label="Info" disabled>
          <InfoCircledIcon />
        </IconButton>
      </Row>
    </Section>
  )
}

function Forms() {
  const [engine, setEngine] = useState('auto')
  return (
    <Section title="Form controls">
      <div className="grid gap-6 md:grid-cols-2">
        <Field label="Title" hint="Short, imperative: what should change." required>
          <Input placeholder="Add retry to invoice sync" />
        </Field>
        <Field label="Repository URL" error="That doesn't look like a git URL.">
          <Input defaultValue="not a url" />
        </Field>
        <Field label="Disabled">
          <Input disabled defaultValue="Read only for your role" />
        </Field>
        <Field label="Coding Agent" hint="auto uses the project default.">
          <Select value={engine} onValueChange={setEngine}>
            <SelectTrigger />
            <SelectContent>
              <SelectGroup>
                <SelectLabel>Engines</SelectLabel>
                {engineChoices('auto (Project Default)').map((e) => (
                  <SelectItem key={e.value} value={e.value}>
                    {e.label}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        </Field>
        <Field label="Priority" error="Pick a priority.">
          <Select>
            <SelectTrigger placeholder="Choose…" />
            <SelectContent>
              <SelectItem value="P0">P0 — Critical</SelectItem>
              <SelectItem value="P1">P1 — High</SelectItem>
              <SelectItem value="P2">P2 — Normal</SelectItem>
            </SelectContent>
          </Select>
        </Field>
        <Field label="Specification" hint="inputs.spec — Markdown.">
          <Textarea placeholder="Acceptance criteria…" />
        </Field>
      </div>
    </Section>
  )
}

function Choices() {
  const [type, setType] = useState('feature')
  return (
    <Section title="Choices">
      <Row label="Switch">
        <Field label="Enable Fidelity" inline>
          <Switch defaultChecked />
        </Field>
        <Field label="Off" inline>
          <Switch />
        </Field>
        <Field label="Disabled" inline>
          <Switch disabled />
        </Field>
      </Row>
      <Row label="Checkbox">
        <Field label="with_checklist" inline>
          <Checkbox defaultChecked />
        </Field>
        <Field label="with_checklist" inline>
          <Checkbox />
        </Field>
        <Field label="Indeterminate" inline>
          <Checkbox checked="indeterminate" />
        </Field>
        <Field label="Disabled" inline>
          <Checkbox disabled />
        </Field>
      </Row>
      <Row label="Radio group">
        <RadioGroup defaultValue="manual" aria-label="Start mode">
          <RadioGroupItem value="manual" label="Manual" description="Starts when someone presses Start." />
          <RadioGroupItem value="auto" label="Auto on capacity" description="Starts when a slot frees up." />
          <RadioGroupItem value="never" label="Disabled option" disabled />
        </RadioGroup>
      </Row>
      <Row label="Toggle group (segmented)">
        <ToggleGroup aria-label="Work item type" value={type} onValueChange={setType}>
          <ToggleGroupItem value="feature">Feature</ToggleGroupItem>
          <ToggleGroupItem value="bug">Bug</ToggleGroupItem>
        </ToggleGroup>
        <ToggleGroup aria-label="View" defaultValue="split">
          <ToggleGroupItem value="visual">Visual</ToggleGroupItem>
          <ToggleGroupItem value="split">Split</ToggleGroupItem>
          <ToggleGroupItem value="yaml">YAML</ToggleGroupItem>
        </ToggleGroup>
      </Row>
      <Row label="Tabs">
        <Tabs defaultValue="all" className="w-full">
          <TabsList>
            <TabsTrigger value="all">All 24</TabsTrigger>
            <TabsTrigger value="pending">Pending 4</TabsTrigger>
            <TabsTrigger value="started">Started 3</TabsTrigger>
            <TabsTrigger value="attention">Needs Attention 2</TabsTrigger>
            <TabsTrigger value="disabled" disabled>
              Disabled
            </TabsTrigger>
          </TabsList>
          <TabsContent value="all">All work items.</TabsContent>
          <TabsContent value="pending">Pending items.</TabsContent>
          <TabsContent value="started">Started items.</TabsContent>
          <TabsContent value="attention">Items waiting for a person.</TabsContent>
        </Tabs>
      </Row>
    </Section>
  )
}

function Overlays() {
  const [notify, setNotify] = useState(true)
  return (
    <Section title="Overlays">
      <Row label="Dialog, sheet, menu, popover, tooltip">
        <Dialog>
          <DialogTrigger asChild>
            <Button>Open dialog</Button>
          </DialogTrigger>
          <DialogContent title="Review plan" description="BILL-142 is waiting at clarify-gate.">
            <Field label="Note (optional)">
              <Textarea rows={3} />
            </Field>
            <DialogFooter>
              <DialogClose asChild>
                <Button variant="danger">Reject (Abort)</Button>
              </DialogClose>
              <DialogClose asChild>
                <Button variant="primary">Approve &amp; Plan</Button>
              </DialogClose>
            </DialogFooter>
          </DialogContent>
        </Dialog>
        <Sheet>
          <SheetTrigger asChild>
            <Button>Open sheet</Button>
          </SheetTrigger>
          <SheetContent title="Traceability JSON" description="run 7f3a · 214 events" width={560}>
            <div className="p-5">
              <Terminal lines={SAMPLE_LINES} className="h-80" />
            </div>
          </SheetContent>
        </Sheet>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <IconButton aria-label="Row actions" variant="tertiary">
              <DotsHorizontalIcon />
            </IconButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            <DropdownMenuLabel>BILL-142</DropdownMenuLabel>
            <DropdownMenuItem>Inspect</DropdownMenuItem>
            <DropdownMenuItem>Edit</DropdownMenuItem>
            <DropdownMenuItem disabled>Retry (not failed)</DropdownMenuItem>
            <DropdownMenuCheckboxItem checked={notify} onCheckedChange={setNotify}>
              Notify me
            </DropdownMenuCheckboxItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem variant="danger">Abort…</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        <Popover>
          <PopoverTrigger asChild>
            <Button variant="tertiary">Date range</Button>
          </PopoverTrigger>
          <PopoverContent>
            <div className="flex flex-col gap-3">
              <Eyebrow>Custom range</Eyebrow>
              <Field label="Since">
                <Input type="date" />
              </Field>
            </div>
          </PopoverContent>
        </Popover>
        <Tip content="Opens the step log">
          <Button variant="ghost">Hover or focus me</Button>
        </Tip>
      </Row>
    </Section>
  )
}

function StatusAndBadges() {
  return (
    <Section title="Status and badges">
      <Row label="Work item statuses">
        {(['pending', 'started', 'stopped', 'needs_attention', 'completed', 'buggy'] as const).map((s) => (
          <StatusBadge key={s} status={s} />
        ))}
      </Row>
      <Row label="Run states">
        {(['created', 'running', 'paused', 'failed', 'aborted'] as const).map((s) => (
          <StatusBadge key={s} status={s} />
        ))}
      </Row>
      <Row label="Badges">
        <Badge>neutral</Badge>
        <Badge variant="info">info</Badge>
        <Badge variant="positive">HITL Gate Passed</Badge>
        <Badge variant="critical">403 denied</Badge>
        <Badge variant="attention">clarify-gate</Badge>
        <Badge variant="outline">Sample data</Badge>
      </Row>
      <Row label="Eyebrow, Kbd, Avatar">
        <Eyebrow>Needs your attention</Eyebrow>
        <span className="text-sm">
          Press <Kbd>⌘</Kbd> <Kbd>K</Kbd>
        </span>
        <Avatar name="Ada Lovelace" />
        <Avatar name="grace@example.com" size="sm" />
      </Row>
    </Section>
  )
}

function DataDisplay() {
  return (
    <Section title="Data display">
      <Row label="Progress">
        <div className="flex w-full max-w-md flex-col gap-4">
          <Progress label="implement" value={4} max={7} valueText="4/7" />
          <Progress label="converge-loop" value={3} max={3} valueText="3/3" tone="positive" />
          <Progress label="Loading…" value={null} />
        </div>
      </Row>
      <Table>
        <THead>
          <Tr>
            <Th>Work Item</Th>
            <Th>Status</Th>
            <Th>Stage</Th>
            <Th className="text-right">Est. Cost</Th>
          </Tr>
        </THead>
        <TBody>
          {[
            ['BILL-142', 'Retry invoice sync', 'needs_attention', 'clarify-gate', '$1.42'],
            ['BILL-139', 'Fix rounding in VAT', 'started', 'implement', '$3.08'],
            ['BILL-120', 'Export ledger CSV', 'completed', 'done', '$5.77'],
          ].map(([key, title, status, stage, cost]) => (
            <Tr key={key} interactive>
              <Td>
                <span className="font-mono text-xs font-bold">{key}</span> <span>{title}</span>
              </Td>
              <Td>
                <StatusBadge status={status} />
              </Td>
              <Td className="font-mono text-xs">{stage}</Td>
              <Td className="text-right font-mono text-xs tabular-nums">{cost}</Td>
            </Tr>
          ))}
        </TBody>
      </Table>
      <Row label="Scroll area">
        <ScrollArea className="h-32 w-full max-w-md rounded-sm border border-line">
          <div className="flex flex-col gap-2 p-3 text-sm">
            {Array.from({ length: 20 }, (_, i) => (
              <p key={i}>Audit row {i + 1}</p>
            ))}
          </div>
        </ScrollArea>
      </Row>
      <Row label="Separator">
        <div className="flex h-6 items-center gap-3 font-mono text-xs">
          Workflows <Separator orientation="vertical" /> Audit <Separator orientation="vertical" /> Settings
        </div>
      </Row>
    </Section>
  )
}

const SAMPLE_LINES: TerminalLine[] = [
  { id: 1, kind: 'system', text: 'step specify started · engine claude · model sonnet', time: '12:04:01' },
  { id: 2, kind: 'message', text: 'Reading the repository layout to find the invoice sync module.', time: '12:04:02' },
  { id: 3, kind: 'tool', text: 'Read src/billing/sync.py', time: '12:04:03' },
  { id: 4, kind: 'result', text: '212 lines', time: '12:04:03' },
  { id: 5, kind: 'tool', text: 'Write specs/014-retry-invoice-sync/spec.md', time: '12:04:06' },
  { id: 6, kind: 'error', text: 'pytest: 1 failed (test_retry_backoff)', time: '12:04:09' },
]

function TerminalDemo() {
  const [lines, setLines] = useState<TerminalLine[]>(SAMPLE_LINES)
  const [live, setLive] = useState(false)
  useEffect(() => {
    if (!live) return
    const kinds: TerminalLine['kind'][] = ['message', 'tool', 'result', 'message', 'system']
    const t = setInterval(() => {
      setLines((prev) => {
        const n = prev.length + 1
        return [...prev, { id: n, kind: kinds[n % kinds.length], text: `streamed line ${n}`, time: '12:05:00' }]
      })
    }, 700)
    return () => clearInterval(t)
  }, [live])
  return (
    <Section title="Terminal">
      <Row label="Live log">
        <Button onClick={() => setLive((v) => !v)}>{live ? 'Pause stream' : 'Resume stream'}</Button>
        <Button variant="ghost" onClick={() => setLines(SAMPLE_LINES)}>
          Reset
        </Button>
      </Row>
      <Terminal
        lines={lines}
        live={live}
        className="h-64"
        header={<span className="font-semibold text-term-text">specify · step log</span>}
      />
      <Terminal lines={[]} className="h-20" emptyText="Waiting for the first event…" />
    </Section>
  )
}

function Feedback() {
  return (
    <Section title="Feedback">
      <Row label="Toasts">
        <Button onClick={() => toast({ title: 'Run started', description: 'BILL-139 is on implement.' })}>
          Default toast
        </Button>
        <Button
          onClick={() => toast({ title: 'Approved', description: 'BILL-142 moved to plan.', variant: 'success' })}
        >
          Success toast
        </Button>
        <Button
          onClick={() =>
            toast({ title: '403 Forbidden', description: 'Approving needs the Tech lead role.', variant: 'error' })
          }
        >
          Error toast
        </Button>
      </Row>
      <Row label="Spinner and skeleton">
        <Spinner label="Loading" size="md" />
        <Spinner />
        <div className="flex w-64 flex-col gap-2">
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-16" />
        </div>
      </Row>
      <EmptyState
        icon={<MagnifyingGlassIcon />}
        title="No work items match"
        description="Clear the search or pick another status tab."
        action={<Button variant="secondary">Clear filters</Button>}
      />
    </Section>
  )
}
