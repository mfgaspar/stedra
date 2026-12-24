import type { PassCount, Scores } from '@/api/types'
import { cn } from '@/lib/cn'
import { Badge, Button, Panel, Tip } from '@/ui'
import type { TestGroup } from './testResults'

const PLACEHOLDER_TIP = 'Made-up numbers until real scoring exists'

export function PlaceholderBadge() {
  return (
    <Tip content={PLACEHOLDER_TIP}>
      <Badge variant="outline" tabIndex={0} aria-label={`Placeholder: ${PLACEHOLDER_TIP}`}>
        Placeholder
      </Badge>
    </Tip>
  )
}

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
      <th scope="row" className="py-2 text-left font-normal">
        <Button
          size="sm"
          variant="ghost"
          className="px-0 text-left font-normal"
          aria-label={`View ${label} results`}
          onClick={() => onViewTests(group)}
        >
          {label}
        </Button>
      </th>
      <td className="py-2 text-right tabular-nums">
        {passed} / {total}
      </td>
      <td className="py-2 pl-3 text-right">
        <Badge variant={ok ? 'positive' : 'critical'}>{ok ? 'passed' : `${total - passed} failed`}</Badge>
      </td>
    </tr>
  )
}

/** Demo test counts remain visibly marked as placeholders, not actual run evidence. */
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
      <Panel
        title="Test execution matrix"
        actions={<PlaceholderBadge />}
      >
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
