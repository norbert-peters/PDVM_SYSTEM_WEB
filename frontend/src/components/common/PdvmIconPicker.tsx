/**
 * Auswahl von Icons (PdvmInputControl Typ `icon_picker`, docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 11)
 *
 * Das Feld traegt eine Icon-Referenz (`glyph:Save`, `app:system`, `sys:logo`; Altwerte wie `Home` bleiben gueltig).
 * Das Fenster zeigt den Katalog mit Suche (Name, Stichwort, Alias in beiden Sprachen), Art und Kategorie.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { PdvmIcon } from './PdvmIcon'
import { useIconCatalog } from '../../hooks/useIconCatalog'
import { uiText } from '../../i18n/uiTexts'
import { parseIconRef } from '../../utils/iconRef'
import type { IconCatalogEntry } from '../../api/icons'
import './PdvmDialogModal.css'
import './PdvmIconControls.css'

export type IconPickerKind = 'glyph' | 'app' | 'custom'
const ALL_KINDS: IconPickerKind[] = ['glyph', 'app', 'custom']

/** Kleinschreibung ohne Akzente, damit „ueber“, „über“ und „UBER“ dasselbe finden */
function fold(value: string): string {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
}

/** Gleiche Referenz trotz Schreibweise (`Home` = `glyph:Home`; ein alter Name wie `Home` trifft auch den Eintrag `House`) */
function matchesValue(value: unknown, entry: IconCatalogEntry): boolean {
  const ref = parseIconRef(value)
  if (!ref || !ref.key) return false
  const kindOfEntry = entry.kind === 'custom' ? 'custom' : entry.kind
  if (ref.kind !== kindOfEntry) return false
  const key = ref.key.toLowerCase()
  return entry.key.toLowerCase() === key || entry.aliases.some((alias) => alias.toLowerCase() === key)
}

export function filterCatalogIcons(
  icons: IconCatalogEntry[],
  query: string,
  kind: IconPickerKind | 'all',
  category: string,
  categoryLabels: Record<string, string> = {}
): IconCatalogEntry[] {
  const tokens = fold(query).split(/\s+/).filter(Boolean)
  return icons.filter((entry) => {
    if (entry.kind === 'scheme') return false
    if (kind !== 'all' && entry.kind !== kind) return false
    if (category && entry.category !== category) return false
    if (!tokens.length) return true
    const haystack = fold([entry.label, entry.key, ...entry.aliases, ...entry.tags, categoryLabels[entry.category] ?? ''].join(' '))
    return tokens.every((token) => haystack.includes(token))
  })
}

export function PdvmIconPickerModal(props: {
  open: boolean
  title: string
  value: string
  kinds: IconPickerKind[]
  onPick: (ref: string) => void
  onCancel: () => void
}) {
  const { open, title, value, kinds, onPick, onCancel } = props
  const catalog = useIconCatalog(open)
  const [query, setQuery] = useState('')
  const [kind, setKind] = useState<IconPickerKind | 'all'>('all')
  const [category, setCategory] = useState('')
  const searchRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    if (!open) return
    setQuery('')
    setKind(kinds.length === 1 ? kinds[0] : 'all')
    setCategory('')
    const timer = window.setTimeout(() => searchRef.current?.focus({ preventScroll: true }), 0)
    return () => window.clearTimeout(timer)
    // nur beim Oeffnen zuruecksetzen
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const categoryLabels = useMemo(
    () => Object.fromEntries((catalog.data?.categories ?? []).map((c) => [c.key, c.label])),
    [catalog.data]
  )
  const allowed = useMemo(
    () => (catalog.data?.icons ?? []).filter((entry) => entry.kind !== 'scheme' && kinds.includes(entry.kind as IconPickerKind)),
    [catalog.data, kinds]
  )
  const visible = useMemo(
    () => filterCatalogIcons(allowed, query, kind, category, categoryLabels),
    [allowed, query, kind, category, categoryLabels]
  )

  if (!open) return null

  return createPortal(
    <div
      className="pdvm-modal__overlay"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onCancel()
      }}
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.preventDefault()
          e.stopPropagation()
          onCancel()
        }
      }}
    >
      <div className="pdvm-modal pdvm-iconpicker">
        <div className="pdvm-modal__header">
          <div className="pdvm-modal__title">{title}</div>
          <button type="button" className="pdvm-modal__close" onClick={onCancel} aria-label="Schließen" title="Schließen (Esc)">
            ×
          </button>
        </div>

        <div className="pdvm-iconpicker__filters">
          <input
            ref={searchRef}
            className="pdvm-pic__input pdvm-iconpicker__search"
            type="search"
            value={query}
            placeholder={uiText('icon.search')}
            onChange={(e) => setQuery(e.target.value)}
          />
          {kinds.length > 1 ? (
            <div className="pdvm-iconpicker__kinds" role="tablist">
              {(['all', ...kinds] as Array<IconPickerKind | 'all'>).map((k) => (
                <button
                  key={k}
                  type="button"
                  role="tab"
                  aria-selected={kind === k}
                  className={`pdvm-iconpicker__kind ${kind === k ? 'pdvm-iconpicker__kind--active' : ''}`}
                  onClick={() => setKind(k)}
                >
                  {uiText(`icon.kind.${k}` as 'icon.kind.all')}
                </button>
              ))}
            </div>
          ) : null}
          <select
            className="pdvm-pic__select pdvm-iconpicker__category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            aria-label={uiText('icon.category.all')}
          >
            <option value="">{uiText('icon.category.all')}</option>
            {(catalog.data?.categories ?? []).map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </select>
        </div>

        <div className="pdvm-iconpicker__body">
          {catalog.isLoading ? <div className="pdvm-iconpicker__note">{uiText('icon.loading')}</div> : null}
          {catalog.isError ? <div className="pdvm-iconpicker__note pdvm-iconpicker__note--error">{uiText('icon.catalogFailed')}</div> : null}
          {catalog.data && visible.length === 0 ? <div className="pdvm-iconpicker__note">{uiText('icon.noResults')}</div> : null}
          <div className="pdvm-iconpicker__grid" role="listbox" aria-label={title}>
            {visible.map((entry) => {
              const selected = matchesValue(value, entry)
              return (
                <button
                  key={entry.ref}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  className={`pdvm-iconpicker__cell ${selected ? 'pdvm-iconpicker__cell--selected' : ''}`}
                  title={`${entry.label} (${entry.ref})`}
                  onClick={() => onPick(entry.ref)}
                >
                  <PdvmIcon icon={entry.ref} size={entry.kind === 'app' ? 40 : 28} />
                  <span className="pdvm-iconpicker__label">{entry.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div className="pdvm-modal__footer pdvm-iconpicker__footer">
          <span className="pdvm-iconpicker__count">
            {visible.length} {uiText('icon.count')}
          </span>
          <button type="button" className="pdvm-modal__btn" onClick={onCancel}>
            {uiText('action.cancel')}
          </button>
        </div>
      </div>
    </div>,
    document.body
  )
}

export function PdvmIconPicker(props: {
  id?: string
  label: string
  value: string
  disabled?: boolean
  kinds?: IconPickerKind[]
  onChange: (value: string) => void
}) {
  const [open, setOpen] = useState(false)
  const kinds = props.kinds && props.kinds.length ? props.kinds : ALL_KINDS
  const ref = parseIconRef(props.value)

  return (
    <div className="pdvm-iconfield">
      <button
        id={props.id}
        type="button"
        className="pdvm-iconfield__btn"
        disabled={props.disabled}
        onClick={() => setOpen(true)}
        title={uiText('icon.choose')}
      >
        {ref ? <PdvmIcon icon={props.value} size={ref.kind === 'app' ? 28 : 20} /> : <span className="pdvm-iconfield__empty" aria-hidden />}
        <span className="pdvm-iconfield__text">{ref ? props.value.trim() : <em>{uiText('icon.none')}</em>}</span>
        <span className="pdvm-iconfield__action">{uiText('icon.change')}</span>
      </button>
      {ref && !props.disabled ? (
        <button type="button" className="pdvm-iconfield__clear" onClick={() => props.onChange('')} title={uiText('icon.remove')} aria-label={uiText('icon.remove')}>
          ×
        </button>
      ) : null}
      <PdvmIconPickerModal
        open={open}
        title={props.label || uiText('icon.choose')}
        value={props.value}
        kinds={kinds}
        onPick={(picked) => {
          props.onChange(picked)
          setOpen(false)
        }}
        onCancel={() => setOpen(false)}
      />
    </div>
  )
}
