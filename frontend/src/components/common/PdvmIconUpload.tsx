/**
 * Datei fuer ein individuelles Icon (PdvmInputControl Typ `icon_upload`, docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 11)
 *
 * Das Feld (`FILE.DATA`) traegt SVG-Text oder PNG als Base64. Die Datei wird hier nur gelesen und grob geprueft; Bereinigung,
 * Pruefung und Format-Erkennung erledigt der Schreib-Guard beim Speichern des Satzes (nur Rolle `superadmin`).
 */
import { useRef, useState } from 'react'
import { uiText } from '../../i18n/uiTexts'
import './PdvmIconControls.css'

const MAX_BYTES = 64 * 1024

/** Daten-URL fuer die Vorschau; SVG in <img> fuehrt keine Skripte aus */
export function iconDataUrl(value: string): string | null {
  const text = value.trim()
  if (!text) return null
  if (text.startsWith('<')) return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(text)}`
  return /^[A-Za-z0-9+/=\s]+$/.test(text) ? `data:image/png;base64,${text.replace(/\s+/g, '')}` : null
}

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(reader.error)
    reader.onload = () => resolve(String(reader.result ?? '').replace(/^data:[^,]*,/, ''))
    reader.readAsDataURL(file)
  })
}

function readAsText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(reader.error)
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.readAsText(file)
  })
}

export function PdvmIconUpload(props: {
  id?: string
  value: string
  disabled?: boolean
  onChange: (value: string) => void
}) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [error, setError] = useState<string | null>(null)
  const url = iconDataUrl(props.value)

  const pick = async (file: File | undefined) => {
    if (!file) return
    setError(null)
    const name = file.name.toLowerCase()
    const isPng = file.type === 'image/png' || name.endsWith('.png')
    const isSvg = file.type === 'image/svg+xml' || name.endsWith('.svg')
    if (!isPng && !isSvg) {
      setError(uiText('iconUpload.wrongType'))
      return
    }
    if (file.size > MAX_BYTES) {
      setError(uiText('iconUpload.tooLarge'))
      return
    }
    try {
      props.onChange(isPng ? await readAsBase64(file) : await readAsText(file))
    } catch {
      setError(uiText('iconUpload.wrongType'))
    }
  }

  return (
    <div className="pdvm-iconupload">
      <div className="pdvm-iconupload__row">
        <div className="pdvm-iconupload__preview">
          {url ? <img src={url} alt="" draggable={false} /> : <span>{uiText('iconUpload.empty')}</span>}
        </div>
        <button id={props.id} type="button" className="pdvm-iconfield__btn" disabled={props.disabled} onClick={() => inputRef.current?.click()}>
          <span className="pdvm-iconfield__text">{props.value.trim() ? uiText('iconUpload.replace') : uiText('iconUpload.choose')}</span>
        </button>
        {props.value.trim() && !props.disabled ? (
          <button type="button" className="pdvm-iconfield__clear" onClick={() => props.onChange('')} title={uiText('iconUpload.remove')} aria-label={uiText('iconUpload.remove')}>
            ×
          </button>
        ) : null}
        <input
          ref={inputRef}
          type="file"
          accept=".svg,.png,image/svg+xml,image/png"
          hidden
          onChange={(e) => {
            void pick(e.target.files?.[0])
            e.target.value = ''
          }}
        />
      </div>
      <div className="pdvm-iconupload__hint">{error ? <span className="pdvm-iconupload__error">{error}</span> : uiText('iconUpload.hint')}</div>
    </div>
  )
}
