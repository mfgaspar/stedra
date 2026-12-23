import { Link } from 'react-router-dom'
import { useTheme } from '@/app/ThemeProvider'
import { cn } from '@/lib/cn'

/**
 * The Stedra horizontal lockup (mark and outlined STEDRA letters) and the Automate tag
 * links to the project list. The artwork is design/brand/name-logo.svg, never
 * live text in a standard font.
 */
export function Wordmark({
  to,
  className,
}: {
  to: string
  className?: string
}) {
  const { theme } = useTheme()

  return (
    <Link
      to={to}
      aria-label="Stedra"
      className={cn(
        'inline-flex min-h-11 shrink-0 items-center gap-2 rounded-control whitespace-nowrap text-ink',
        className,
      )}
    >
      <img
        src={theme === 'dark' ? '/name-logo-dark.svg' : '/name-logo.svg'}
        alt=""
        aria-hidden="true"
        width={89}
        height={15}
        className="h-[15px] w-auto shrink-0"
      />
      <span
        aria-hidden="true"
        className="inline-flex h-5 items-center rounded-[10px] bg-brand-accent px-2.5 font-mono text-[11px] leading-none font-semibold text-brand-inverse"
      >
        Automate
      </span>
    </Link>
  )
}
