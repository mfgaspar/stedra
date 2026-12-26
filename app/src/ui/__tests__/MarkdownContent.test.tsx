import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ToastProvider } from '../Toast'
import { MarkdownContent, MarkdownInlineContent } from '../MarkdownContent'

describe('MarkdownContent', () => {
  it('renders_markdown_and_gfm', () => {
    render(
      <MarkdownContent
        text={'# Heading\n\n- first\n- second\n\n~~removed~~\n\n| A | B |\n| - | - |\n| 1 | 2 |'}
      />,
    )

    expect(screen.getByRole('heading', { name: 'Heading', level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('list')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByText('removed').tagName).toBe('DEL')
    expect(screen.getByRole('table')).toBeInTheDocument()
  })

  it('never_loads_images', () => {
    const { container } = render(
      <>
        <MarkdownContent text="![Build status](https://tracker.example/a.png)" />
        <MarkdownContent linkBehavior="text" text="![](https://tracker.example/b.png)" />
        <MarkdownInlineContent text="![c](https://tracker.example/c.png)" />
      </>,
    )

    expect(container.querySelector('img')).toBeNull()
    expect(screen.getByRole('link', { name: '[Image: Build status]' })).toHaveAttribute('rel', 'noreferrer')
    expect(screen.getAllByRole('link')).toHaveLength(1)
  })

  it('does_not_execute_raw_html_and_copies_fenced_code', async () => {
    const user = userEvent.setup()
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })

    render(
      <MarkdownContent text={'<script>window.pwned = true</script>\n\n```ts\nconst safe = true\n```'} />,
    )

    expect(document.querySelector('script')).not.toBeInTheDocument()
    expect(screen.getByText(/window\.pwned/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /copy code/i }))
    expect(writeText).toHaveBeenCalledExactlyOnceWith('const safe = true')
  })

  it('reports_clipboard_failures', async () => {
    const user = userEvent.setup()
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn().mockRejectedValue(new Error('clipboard unavailable')) },
    })

    render(
      <ToastProvider>
        <MarkdownContent text={'```text\ncannot copy\n```'} />
      </ToastProvider>,
    )

    await user.click(screen.getByRole('button', { name: /copy code/i }))
    expect(await screen.findByText("Couldn't copy")).toBeInTheDocument()
    expect(screen.getByText('The clipboard is not available here.')).toBeInTheDocument()
  })
})
