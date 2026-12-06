/** „?“-Knopf mit Hilfefenster für Dialog-, View-, Frame- und Anwendungsköpfe (Regel 1.27). */
import { useState } from 'react'
import { uiText } from '../../i18n/uiTexts'
import { PdvmHelpModal, type HelpTarget } from './PdvmHelpModal'
import './help.css'

export function PdvmHelpButton(props: { target: HelpTarget | null | undefined; name?: string; className?: string }) {
  const [open, setOpen] = useState(false)
  if (!props.target?.uid) return null
  return (
    <>
      <button
        type="button"
        className={`pdvm-help-btn${props.className ? ` ${props.className}` : ''}`}
        title={uiText('help.button')}
        aria-label={uiText('help.button')}
        onClick={() => setOpen(true)}
      >
        ?
      </button>
      <PdvmHelpModal open={open} target={props.target} name={props.name} onClose={() => setOpen(false)} />
    </>
  )
}
