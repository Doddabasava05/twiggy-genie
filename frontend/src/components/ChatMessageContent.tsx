import { Fragment } from 'react'

function renderInline(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>
    }
    return <Fragment key={idx}>{part}</Fragment>
  })
}

/** Safely format assistant prose & bulleted/numbered lists without raw HTML injection. */
export function ChatMessageContent({ content }: { content: string }) {
  const lines = content.split(/\r?\n/)
  const blocks: Array<{ type: 'p' | 'ul'; lines: string[] }> = []

  for (const raw of lines) {
    const line = raw.trimEnd()
    if (!line.trim()) continue
    const isBullet = /^[-*•]\s+/.test(line.trim()) || /^\d+\.\s+/.test(line.trim())
    const last = blocks[blocks.length - 1]
    if (isBullet) {
      const cleaned = line.trim().replace(/^([-*•]|\d+\.)\s+/, '')
      if (last && last.type === 'ul') last.lines.push(cleaned)
      else blocks.push({ type: 'ul', lines: [cleaned] })
    } else {
      if (last && last.type === 'p') last.lines.push(line)
      else blocks.push({ type: 'p', lines: [line] })
    }
  }

  if (blocks.length === 0) return <p>{content}</p>

  return (
    <div className="tg-chat-prose">
      {blocks.map((block, idx) =>
        block.type === 'ul' ? (
          <ul key={idx} className="tg-chat-list">
            {block.lines.map((item, i) => (
              <li key={i}>{renderInline(item)}</li>
            ))}
          </ul>
        ) : (
          <p key={idx}>
            {block.lines.map((line, i) => (
              <Fragment key={i}>
                {i > 0 && <br />}
                {renderInline(line)}
              </Fragment>
            ))}
          </p>
        ),
      )}
    </div>
  )
}
