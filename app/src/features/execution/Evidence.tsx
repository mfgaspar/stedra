import { ListBulletIcon } from '@radix-ui/react-icons'
import type { PassCount, Scores } from '@/api/types'
import { cn } from '@/lib/cn'
import { Badge, IconButton, Panel } from '@/ui'
import type { TestGroup } from './testResults'

function Row({
  group,
  label,
  passed,
  total,
  onViewTests,
}: {
  group: TestGroup
  label: string
  onViewTests: (group: TestGroup) => void
} & PassCount) {
  const ok = passed === total
  return (
    <tr className="border-b border-line last:border-0">
      <th scope="row" className="py-2 text-left font-normal">{label}</th>
      <td className="py-2 text-right tabular-nums">
        {passed} / {total}
      </td>
      <td className="py-2 pl-3 text-right">
        <Badge variant={ok ? 'positive' : 'critical'}>{ok ? 'passed' : `${total - passed} failed`}</Badge>
      </td>
      <td className="py-1 pl-2 text-right">
        <IconButton
          size="sm"
          variant="ghost"
          className="size-6 rounded-full border-control-edge pointer-coarse:size-11 [&_svg]:size-4"
          aria-label={`View ${label} results`}
          onClick={() => onViewTests(group)}
        >
          <ListBulletIcon aria-hidden />
        </IconButton>
      </td>
    </tr>
  )
}

/** Demo test counts are sample data, not actual run evidence. */
export function Evidence({
  scores,
  className,
  onViewTests,
}: {
  scores: Scores
  className?: string
  onViewTests: (group: TestGroup) => void
}) {
  const t = scores.tests
  return (
    <div className={cn('flex flex-col gap-4', className)}>
      <Panel title="Test execution matrix">
        <p className="mb-2 text-xs text-muted">Sample counts, not actual run results.</p>
        <table className="w-full font-mono text-xs">
          <tbody>
            <Row group="unit" label="Unit tests" onViewTests={onViewTests} {...t.unit} />
            <Row group="integration" label="Integration" onViewTests={onViewTests} {...t.integration} />
            <Row group="e2e" label="E2E tests" onViewTests={onViewTests} {...t.e2e} />
            <Row group="security_lint" label="Security / Lint" onViewTests={onViewTests} {...t.security_lint} />
          </tbody>
        </table>
      </Panel>
    </div>
  )
}
