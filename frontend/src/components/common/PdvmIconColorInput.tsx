/**
 * Farbauswahl fuer Icons (PdvmInputControl Typ `icon_color`, docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 6 und 11)
 *
 * Das Feld traegt den Schluessel eines Farbschemas (`blau`, `rot_a`, ...). Die Farben kommen aus dem Manifest (Daten):
 *   Quelle `glyph`  (Standard)  Farbe von Glyphen im wirksamen Modus (`icon_color` am Menueeintrag)
 *   Quelle `scheme`             App-Farben (Hintergrund mit Akzentrand), z. B. fuer `APP.SCHEME`
 * Ein leeres Feld bedeutet: Textfarbe (nur bei `glyph`).
 */
import { useMemo } from 'react'
import { useIcons } from '../../contexts/IconContext'
import { useIconCatalog } from '../../hooks/useIconCatalog'
import { uiText } from '../../i18n/uiTexts'
import './PdvmIconControls.css'

export function PdvmIconColorInput(props: {
  id?: string
  value: string
  source?: 'glyph' | 'scheme'
  disabled?: boolean
  onChange: (value: string) => void
}) {
  const { manifest, mode } = useIcons()
  const catalog = useIconCatalog(true)
  const source = props.source === 'scheme' ? 'scheme' : 'glyph'
  const current = props.value.trim().toLowerCase()

  const labels = useMemo(
    () => Object.fromEntries((catalog.data?.icons ?? []).filter((i) => i.kind === 'scheme').map((i) => [i.color ?? i.key, i.label])),
    [catalog.data]
  )
  const keys = Object.keys(manifest?.schemes ?? {})

  return (
    <div id={props.id} className="pdvm-iconcolor" role="radiogroup">
      {source === 'glyph' ? (
        <button
          type="button"
          role="radio"
          aria-checked={!current}
          className={`pdvm-iconcolor__none ${!current ? 'pdvm-iconcolor__swatch--selected' : ''}`}
          disabled={props.disabled}
          onClick={() => props.onChange('')}
          title={uiText('iconColor.none')}
        >
          {uiText('iconColor.none')}
        </button>
      ) : null}
      {keys.map((key) => {
        const scheme = manifest!.schemes[key]
        const selected = current === key
        const style =
          source === 'glyph'
            ? { backgroundColor: scheme.glyph[mode] ?? undefined }
            : { backgroundColor: scheme.swatch?.[mode]?.hell ?? undefined, borderColor: scheme.swatch?.[mode]?.dunkel ?? undefined }
        return (
          <button
            key={key}
            type="button"
            role="radio"
            aria-checked={selected}
            className={`pdvm-iconcolor__swatch ${source === 'scheme' ? 'pdvm-iconcolor__swatch--framed' : ''} ${selected ? 'pdvm-iconcolor__swatch--selected' : ''}`}
            style={style}
            disabled={props.disabled}
            onClick={() => props.onChange(key)}
            title={labels[key] ? `${labels[key]} (${key})` : key}
            aria-label={labels[key] ?? key}
          />
        )
      })}
      {current && !keys.includes(current) ? <span className="pdvm-iconcolor__unknown">{props.value}</span> : null}
    </div>
  )
}
