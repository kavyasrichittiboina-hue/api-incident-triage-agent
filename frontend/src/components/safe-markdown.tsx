import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize'

const SAFE_PROTOCOL = /^(https?:|mailto:)/i

const components: Components = {
  a: ({ href, children }) => {
    const safe = href && SAFE_PROTOCOL.test(href) ? href : undefined
    return (
      <a href={safe} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    )
  },
  img: ({ alt }) => <span className="text-muted-foreground">[image: {alt ?? 'untitled'}]</span>,
}

/** Raw HTML is skipped and the tree is sanitized; only the issue body uses this. */
export function SafeMarkdown({ source }: { source: string }) {
  return (
    <div className="markdown-body">
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeSanitize, defaultSchema]]}
        components={components}
      >
        {source}
      </Markdown>
    </div>
  )
}
