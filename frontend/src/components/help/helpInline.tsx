/**
 * Inline-Auszeichnung der Hilfetexte (Regel 1.27): `**fett**`, `*kursiv*`, `` `code` ``, Links `[Text](https://…)` und
 * `[Text](help:<Typ>/<UID>)`. Es wird nie HTML eingefügt; alles landet als React-Knoten im DOM.
 */
import React from 'react'
import type { HelpTargetType } from '../../api/client'

const INLINE_RE = /\[([^\]\n]*)\]\(([^)\n]*)\)|\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|`([^`\n]+)`/g
const HELP_LINK_RE = /^help:([a-z_]+)\/([0-9a-fA-F-]{36})$/
const HTTPS_RE = /^https:\/\/\S+$/

export type HelpLinkHandler = (type: HelpTargetType, uid: string) => void

export function renderInline(text: string, onHelpLink?: HelpLinkHandler): React.ReactNode[] {
  const out: React.ReactNode[] = []
  let last = 0
  let index = 0
  INLINE_RE.lastIndex = 0
  for (let m = INLINE_RE.exec(text); m; m = INLINE_RE.exec(text)) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const key = `i${index++}`
    if (m[2] !== undefined) {
      const label = m[1] || m[2]
      const help = HELP_LINK_RE.exec(m[2])
      if (help) {
        out.push(
          <a
            key={key}
            href="#"
            className="pdvm-help__link"
            onClick={(event) => {
              event.preventDefault()
              onHelpLink?.(help[1] as HelpTargetType, help[2].toLowerCase())
            }}
          >
            {label}
          </a>,
        )
      } else if (HTTPS_RE.test(m[2])) {
        out.push(
          <a key={key} href={m[2]} className="pdvm-help__link" target="_blank" rel="noopener noreferrer">
            {label}
          </a>,
        )
      } else {
        out.push(m[0])
      }
    } else if (m[3] !== undefined) {
      out.push(<strong key={key}>{m[3]}</strong>)
    } else if (m[4] !== undefined) {
      out.push(<em key={key}>{m[4]}</em>)
    } else {
      out.push(
        <code key={key} className="pdvm-help__inlineCode">
          {m[5]}
        </code>,
      )
    }
    last = m.index + m[0].length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}
