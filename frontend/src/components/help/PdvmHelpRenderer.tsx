/**
 * Rendert Hilfeabschnitte (Block-Modell, Regel 1.27) im einheitlichen Grundlayout.
 * Bilder werden mit Token als Blob-URL geladen (HelpImage); Ersatz ist der Alternativtext.
 */
import type { HelpBlock, HelpSection } from '../../api/client'
import { uiText, type UiTextKey } from '../../i18n/uiTexts'
import { renderInline, type HelpLinkHandler } from './helpInline'
import { HelpImage } from './HelpImage'
import './help.css'

const CALLOUT_TITLES: Record<string, UiTextKey> = {
  note: 'help.block.note',
  important: 'help.block.important',
  warning: 'help.block.warning',
  tip: 'help.block.tip',
}

function Block({ block, onHelpLink }: { block: HelpBlock; onHelpLink?: HelpLinkHandler }) {
  const text = block.TEXT ?? ''
  switch (block.TYPE) {
    case 'h1':
      return <h2 className="pdvm-help__h1">{renderInline(text, onHelpLink)}</h2>
    case 'h2':
      return <h3 className="pdvm-help__h2">{renderInline(text, onHelpLink)}</h3>
    case 'h3':
      return <h4 className="pdvm-help__h3">{renderInline(text, onHelpLink)}</h4>
    case 'p':
      return <p className={`pdvm-help__p pdvm-help__p--${block.VARIANT || 'normal'}`}>{renderInline(text, onHelpLink)}</p>
    case 'note':
    case 'important':
    case 'warning':
    case 'tip':
      return (
        <div className={`pdvm-help__callout pdvm-help__callout--${block.TYPE}`} role={block.TYPE === 'warning' ? 'alert' : 'note'}>
          <div className="pdvm-help__calloutTitle">{block.TITLE || uiText(CALLOUT_TITLES[block.TYPE])}</div>
          <div>{renderInline(text, onHelpLink)}</div>
        </div>
      )
    case 'ul':
      return (
        <ul className="pdvm-help__list">
          {(block.ITEMS ?? []).map((item, i) => (
            <li key={i}>{renderInline(item, onHelpLink)}</li>
          ))}
        </ul>
      )
    case 'ol':
      return (
        <ol className="pdvm-help__list">
          {(block.ITEMS ?? []).map((item, i) => (
            <li key={i}>{renderInline(item, onHelpLink)}</li>
          ))}
        </ol>
      )
    case 'image':
      return (
        <figure className="pdvm-help__figure" style={{ width: `${block.WIDTH || 100}%` }}>
          {block.REF ? <HelpImage refUid={block.REF} alt={block.ALT || uiText('help.image')} /> : <div className="pdvm-help__imagePlaceholder">{block.ALT || uiText('help.image')}</div>}
          {block.CAPTION ? <figcaption>{renderInline(block.CAPTION, onHelpLink)}</figcaption> : null}
        </figure>
      )
    case 'code':
      return <pre className="pdvm-help__code">{text}</pre>
    case 'divider':
      return <hr className="pdvm-help__divider" />
    default:
      return null
  }
}

export function PdvmHelpRenderer({ sections, onHelpLink }: { sections: HelpSection[]; onHelpLink?: HelpLinkHandler }) {
  return (
    <div className="pdvm-help">
      {sections.map((section, si) => (
        <section key={si} className={`pdvm-help__section pdvm-help__section--${section.mode}`}>
          {section.mode === 'append' ? <div className="pdvm-help__appendTitle">{uiText('help.mandantAppend')}</div> : null}
          {section.draft ? <span className="pdvm-help__draftBadge">{uiText('help.draft')}</span> : null}
          {section.blocks.map((block) => (
            <Block key={block.ID} block={block} onHelpLink={onHelpLink} />
          ))}
        </section>
      ))}
    </div>
  )
}
