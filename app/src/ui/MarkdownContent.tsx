import { CopyIcon } from '@radix-ui/react-icons'
import type { ReactElement, ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { cn } from '@/lib/cn'
import { Button } from './Button'
import { MermaidDiagram } from './MermaidDiagram'
import { toast } from './Toast'

interface MarkdownContentProps {
  text: string
  className?: string
  linkBehavior?: 'interactive' | 'text'
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const codeElement = children as ReactElement<{ children?: ReactNode; className?: string }> | undefined
  const code = String(codeElement?.props?.children ?? '').replace(/\n$/, '')
  const isMermaid = /\blanguage-mermaid\b/.test(codeElement?.props?.className ?? '')

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(code)
    } catch {
      toast({
        title: "Couldn't copy",
        description: 'The clipboard is not available here.',
        variant: 'error',
      })
    }
  }

  const block = (
    <div className="relative">
      <pre className="overflow-x-auto rounded-sm bg-ink px-4 py-3 text-inverse">
        {children}
      </pre>
      <Button
        aria-label="Copy code"
        className="absolute top-2 right-2"
        size="sm"
        variant="ghost"
        onClick={copyCode}
      >
        <CopyIcon aria-hidden="true" />
      </Button>
    </div>
  )
  return isMermaid ? <MermaidDiagram source={code} fallback={block} /> : block
}

/**
 * An image as its description: loading it would tell its host who is reading, and the text can
 * come from anyone (a repository, a teammate, an agent). The interactive form links to it.
 */
function ImageText({ alt }: { alt?: string }) {
  return <>[Image{alt ? `: ${alt}` : ''}]</>
}

const components: Components = {
  img: ({ alt, src }) =>
    typeof src === 'string' && /^https?:/i.test(src) ? (
      <a className="text-link underline underline-offset-2" href={src} rel="noreferrer">
        <ImageText alt={alt} />
      </a>
    ) : (
      <ImageText alt={alt} />
    ),
  h1: ({ className, ...props }) => (
    <h1 className={cn('text-heading font-bold leading-tight', className)} {...props} />
  ),
  h2: ({ className, ...props }) => (
    <h2 className={cn('text-base font-bold leading-tight', className)} {...props} />
  ),
  h3: ({ className, ...props }) => (
    <h3 className={cn('text-sm font-bold leading-tight', className)} {...props} />
  ),
  p: ({ className, ...props }) => <p className={cn('leading-6', className)} {...props} />,
  ul: ({ className, ...props }) => <ul className={cn('list-disc space-y-1 pl-6', className)} {...props} />,
  ol: ({ className, ...props }) => <ol className={cn('list-decimal space-y-1 pl-6', className)} {...props} />,
  blockquote: ({ className, ...props }) => (
    <blockquote className={cn('border-l-2 border-line-strong pl-4 text-muted', className)} {...props} />
  ),
  a: ({ className, ...props }) => (
    <a className={cn('text-link underline underline-offset-2', className)} {...props} />
  ),
  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
  code: ({ className, ...props }) => (
    <code className={cn('font-mono text-[0.9em]', className)} {...props} />
  ),
  table: ({ className, ...props }) => (
    <div className="overflow-x-auto">
      <table className={cn('w-full border-collapse text-left', className)} {...props} />
    </div>
  ),
  th: ({ className, ...props }) => (
    <th className={cn('border-b border-line-strong px-3 py-2 font-bold', className)} {...props} />
  ),
  td: ({ className, ...props }) => <td className={cn('border-b border-line px-3 py-2', className)} {...props} />,
}

const textLinkComponents: Components = {
  ...components,
  img: ({ alt }) => <ImageText alt={alt} />,
  a: ({ className, children }) => (
    <span className={cn('text-link underline underline-offset-2', className)}>{children}</span>
  ),
}

const inlineComponents: Components = {
  img: ({ alt }) => <ImageText alt={alt} />,
  p: ({ children }) => <>{children}</>,
  a: ({ children }) => <span className="text-link underline underline-offset-2">{children}</span>,
  pre: ({ children }) => <span className="font-mono text-[0.9em]">{children}</span>,
  code: ({ className, ...props }) => (
    <code className={cn('font-mono text-[0.9em]', className)} {...props} />
  ),
}

export function MarkdownContent({
  text,
  className,
  linkBehavior = 'interactive',
}: MarkdownContentProps) {
  return (
    <div
      className={cn(
        'space-y-4 break-words text-sm text-ink [&_li]:leading-6 [&_pre]:my-0 [&_strong]:font-bold',
        className,
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={linkBehavior === 'text' ? textLinkComponents : components}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}

export function MarkdownInlineContent({ text, className }: MarkdownContentProps) {
  return (
    <span className={cn('break-words [&_strong]:font-bold', className)}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={inlineComponents}>
        {text}
      </ReactMarkdown>
    </span>
  )
}
