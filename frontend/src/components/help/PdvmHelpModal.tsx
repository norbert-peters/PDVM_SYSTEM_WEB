/**
 * Hilfefenster (Regel 1.27): lädt die Hilfe zu einem Ziel (Control, Frame, View, Dialog, Anwendung …) und zeigt sie im Grundlayout.
 * Interne Links `help:<Typ>/<UID>` wechseln den Inhalt, „Zurück“ kehrt zum vorherigen Ziel zurück.
 */
import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { helpAPI, type HelpTargetType } from '../../api/client'
import { uiLanguage } from '../../i18n/uiLanguage'
import { uiText } from '../../i18n/uiTexts'
import { PdvmHelpEditor } from './PdvmHelpEditor'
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
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [stack, setStack] = useState<HelpTarget[]>([])
  const [editing, setEditing] = useState(false)
  const current = stack.length ? stack[stack.length - 1] : props.target
  const language = helpLanguage()

  useEffect(() => {
    if (!open) {
      setStack([])
      setEditing(false)
    }
  }, [open])

  useEffect(() => {
    setEditing(false)
  }, [current.type, current.uid])

  useEffect(() => {
    // Im Editor schließt Esc nicht, damit keine ungespeicherten Änderungen verloren gehen
    if (!open || editing) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open, editing, onClose])

  const query = useQuery({
    queryKey: ['help', current.type, current.uid, current.context ?? '', language],
    queryFn: () => helpAPI.get(current.type, current.uid, language, current.context),
    enabled: open,
    staleTime: 60_000,
    retry: false,
  })

  const data = query.data
  const canEdit = !!data && (data.can_edit.system || data.can_edit.mandant)
  const editQuery = useQuery({
    queryKey: ['help-edit', current.type, current.uid],
    queryFn: () => helpAPI.edit(current.type, current.uid),
    enabled: open && editing && canEdit,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: false,
  })

  if (!open) return null

  const title = data?.title || props.name || ''
  const message = String(props.message || '').trim()
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['help'] })
    void queryClient.invalidateQueries({ queryKey: ['help-edit'] })
  }

  // Portal in den Body: sonst liegt das Hilfefenster im Stapelkontext des Inhaltsbereichs und Kopfzeile/Menü verdecken es.
  return createPortal(
    <div
      className="pdvm-modal__overlay"
      role="presentation"
      onKeyDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
      onMouseDown={(event) => event.target === event.currentTarget && !editing && onClose()}
    >
      <div className={`pdvm-modal pdvm-help-modal${editing ? ' pdvm-help-modal--wide' : ''}`} role="dialog" aria-modal="true" aria-label={uiText('help.title').replace('{name}', title)}>
        <div className="pdvm-modal__header">
          {stack.length ? (
            <button type="button" className="pdvm-help-modal__back" onClick={() => setStack((s) => s.slice(0, -1))}>
              {uiText('help.back')}
            </button>
          ) : null}
          <div className="pdvm-modal__title">{uiText('help.title').replace('{name}', title)}</div>
          {canEdit ? (
            <div className="pdvm-help-modal__tabs" role="tablist">
              <button type="button" role="tab" aria-selected={!editing} className="pdvm-help-modal__tab" onClick={() => setEditing(false)}>
                {uiText('help.tab.view')}
              </button>
              <button type="button" role="tab" aria-selected={editing} className="pdvm-help-modal__tab" onClick={() => setEditing(true)}>
                {uiText('help.tab.edit')}
              </button>
            </div>
          ) : null}
          <button type="button" className="pdvm-modal__close" onClick={onClose} aria-label={uiText('help.close')} title={uiText('help.close')}>
            ×
          </button>
        </div>
        <div className="pdvm-modal__body">
          {editing ? (
            <>
              {editQuery.isLoading ? <div className="pdvm-help-modal__status">{uiText('help.loading')}</div> : null}
              {editQuery.isError ? <div className="pdvm-help-modal__status">{uiText('help.failed')}</div> : null}
              {editQuery.data ? <PdvmHelpEditor target={current} data={editQuery.data} onChanged={refresh} /> : null}
            </>
          ) : (
            <>
              {message ? (
                <div className="pdvm-help-modal__validation">
                  <strong>{uiText('help.validation')}:</strong> {message}
                </div>
              ) : null}
              {query.isLoading ? <div className="pdvm-help-modal__status">{uiText('help.loading')}</div> : null}
              {query.isError ? <div className="pdvm-help-modal__status">{uiText('help.failed')}</div> : null}
              {data && !data.exists ? (
                <div className="pdvm-help-modal__status">
                  {uiText('help.empty')}
                  {canEdit ? (
                    <div>
                      <button type="button" className="pdvm-modal__btn pdvm-modal__btn--primary" onClick={() => setEditing(true)}>
                        {uiText('help.create')}
                      </button>
                    </div>
                  ) : null}
                </div>
              ) : null}
              {data?.exists ? (
                <>
                  {data.fallback ? <div className="pdvm-help-modal__hint">{uiText('help.fallback')}</div> : null}
                  <PdvmHelpRenderer sections={data.sections} onHelpLink={(type, uid) => setStack((s) => [...s, { type, uid }])} />
                </>
              ) : null}
              <div className="pdvm-help-modal__footer">
                <button
                  type="button"
                  className="pdvm-modal__btn"
                  onClick={() => {
                    onClose()
                    navigate(`/help/${current.type}/${encodeURIComponent(current.uid)}`)
                  }}
                >
                  {uiText('help.page.openIn')}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  )
}
