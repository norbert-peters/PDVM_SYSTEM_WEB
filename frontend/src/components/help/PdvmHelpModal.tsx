/**
 * Hilfefenster (Regel 1.27): lädt die Hilfe zu einem Ziel (Control, Frame, View, Dialog, Anwendung …) und zeigt sie im Grundlayout.
 * Interne Links `help:<Typ>/<UID>` wechseln den Inhalt, „Zurück“ kehrt zum vorherigen Ziel zurück.
 */
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { helpAPI, type HelpTargetType } from '../../api/client'
import { uiLanguage } from '../../i18n/uiLanguage'
import { uiText } from '../../i18n/uiTexts'
import { PdvmHelpRenderer } from './PdvmHelpRenderer'
import '../common/PdvmDialogModal.css'
import './help.css'

export interface HelpTarget {
  type: HelpTargetType
  uid: string
  context?: string
}

export function helpLanguage(): string {
  return uiLanguage() === 'en' ? 'EN-US' : 'DE-DE'
}

export function PdvmHelpModal(props: {
  open: boolean
  target: HelpTarget
  /** Anzeigename des Ziels, falls die Hilfe noch keinen Titel hat */
  name?: string
  /** Aktuelle Meldung zum Feld (z. B. Validierung); erscheint oberhalb der Hilfe */
  message?: string | null
  onClose: () => void
}) {
  const { open, onClose } = props
  const [stack, setStack] = useState<HelpTarget[]>([])
  const current = stack.length ? stack[stack.length - 1] : props.target
  const language = helpLanguage()

  useEffect(() => {
    if (!open) setStack([])
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open, onClose])

  const query = useQuery({
    queryKey: ['help', current.type, current.uid, current.context ?? '', language],
    queryFn: () => helpAPI.get(current.type, current.uid, language, current.context),
    enabled: open,
    staleTime: 60_000,
    retry: false,
  })

  if (!open) return null

  const data = query.data
  const title = data?.title || props.name || ''
  const message = String(props.message || '').trim()

  return (
    <div className="pdvm-modal__overlay" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="pdvm-modal pdvm-help-modal" role="dialog" aria-modal="true" aria-label={uiText('help.title').replace('{name}', title)}>
        <div className="pdvm-modal__header">
          {stack.length ? (
            <button type="button" className="pdvm-help-modal__back" onClick={() => setStack((s) => s.slice(0, -1))}>
              {uiText('help.back')}
            </button>
          ) : null}
          <div className="pdvm-modal__title">{uiText('help.title').replace('{name}', title)}</div>
          <button type="button" className="pdvm-modal__close" onClick={onClose} aria-label={uiText('help.close')} title={uiText('help.close')}>
            ×
          </button>
        </div>
        <div className="pdvm-modal__body">
          {message ? (
            <div className="pdvm-help-modal__validation">
              <strong>{uiText('help.validation')}:</strong> {message}
            </div>
          ) : null}
          {query.isLoading ? <div className="pdvm-help-modal__status">{uiText('help.loading')}</div> : null}
          {query.isError ? <div className="pdvm-help-modal__status">{uiText('help.failed')}</div> : null}
          {data && !data.exists ? <div className="pdvm-help-modal__status">{uiText('help.empty')}</div> : null}
          {data?.exists ? (
            <>
              {data.fallback ? <div className="pdvm-help-modal__hint">{uiText('help.fallback')}</div> : null}
              <PdvmHelpRenderer
                sections={data.sections}
                onHelpLink={(type, uid) => setStack((s) => [...s, { type, uid }])}
              />
            </>
          ) : null}
        </div>
      </div>
    </div>
  )
}
