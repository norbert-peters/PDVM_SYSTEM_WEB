/**
 * Controls der Berechtigungen (PdvmInputControl Typen `access_picker`, `access_map`, `grant_list`, `string_list`;
 * Berechtigungskonzept Phase 5, Regel 2.15/2.16)
 *
 * Die Auswahllisten kommen aus den Katalogen (`GET /api/access/catalog/{quelle}`), nicht aus dem Komponentencode:
 *   access_picker   Liste von Schluesseln (Rollen, Profile), Mehrfachauswahl; Quelle `CONFIGS.access_picker.source`
 *   access_map      Zuordnung Schluessel -> Wert (Anwendungen freigegeben/gesperrt, Rechte lesen/Zugriff); `CONFIGS.access_map.{source,kind}`
 *   grant_list      Berechtigungen eines Profils: Recht, Stufe und Datenbereich je Dimension (Wert der ganzen Gruppe GRANTS)
 *   string_list     Liste von Texten (z. B. Tabellen eines Rechts), Eingabe mit Komma getrennt
 * Gespeichert wird ueber den normalen Dialog; Pruefung und Rechte liegen im Backend (Gateway-Guards).
 */
import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { accessAPI, type AccessCatalogOption } from '../../api/client'
import { uiText } from '../../i18n/uiTexts'
import './PdvmAccessControls.css'

function useCatalog(source: string) {
  return useQuery<AccessCatalogOption[]>({
    queryKey: ['access', 'catalog', source],
    queryFn: () => accessAPI.catalog(source),
    enabled: !!source,
    staleTime: 60_000,
  })
}

function asObject(value: any): Record<string, any> {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, any>) : {}
}

function asStringList(value: any): string[] {
  if (Array.isArray(value)) return value.map((v) => String(v ?? '').trim()).filter(Boolean)
  if (typeof value === 'string') return value.split(/[;,|]/g).map((v) => v.trim()).filter(Boolean)
  return []
}

function CatalogState(props: { query: { isLoading: boolean; isError: boolean }; empty: boolean }) {
  if (props.query.isLoading) return <div className="pdvm-access__hint">{uiText('access.loading')}</div>
  if (props.query.isError) return <div className="pdvm-access__error">{uiText('access.failed')}</div>
  if (props.empty) return <div className="pdvm-access__hint">{uiText('access.noOptions')}</div>
  return null
}

/** Schluessel aus der Liste, die der Katalog nicht (mehr) kennt, bleiben sichtbar und entfernbar */
function withUnknown(options: AccessCatalogOption[], selected: string[]): AccessCatalogOption[] {
  const known = new Set(options.map((o) => o.value))
  return [...options, ...selected.filter((s) => !known.has(s)).map((s) => ({ value: s, label: s }))]
}

export function PdvmAccessPicker(props: {
  id?: string
  value: any
  source: string
  /** Einzelauswahl (Feldwert ist ein Schluessel statt einer Liste) */
  single?: boolean
  disabled?: boolean
  onChange: (value: string[]) => void
}) {
  const catalog = useCatalog(props.source)
  const selected = useMemo(() => asStringList(props.value), [props.value])
  const options = withUnknown(catalog.data ?? [], selected)

  const toggle = (key: string) => {
    props.onChange(selected.includes(key) ? selected.filter((s) => s !== key) : [...selected, key])
  }

  if (props.single) {
    return (
      <div id={props.id} className="pdvm-access">
        <select
          className="pdvm-access__select pdvm-access__select--wide"
          value={selected[0] ?? ''}
          disabled={props.disabled}
          onChange={(e) => props.onChange(e.target.value ? [e.target.value] : [])}
        >
          <option value="">—</option>
          {options.map((option) => (
            <option key={option.value} value={option.value} disabled={option.disabled && selected[0] !== option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <CatalogState query={catalog} empty={!catalog.isLoading && options.length === 0} />
      </div>
    )
  }
  return (
    <div id={props.id} className="pdvm-access">
      <CatalogState query={catalog} empty={!catalog.isLoading && options.length === 0} />
      {options.map((option) => (
        <label key={option.value} className="pdvm-access__check">
          <input
            type="checkbox"
            checked={selected.includes(option.value)}
            disabled={props.disabled || (option.disabled && !selected.includes(option.value))}
            onChange={() => toggle(option.value)}
          />
          <span>{option.label}</span>
        </label>
      ))}
    </div>
  )
}

export function PdvmAccessMap(props: {
  id?: string
  value: any
  source: string
  kind: 'bool' | 'level'
  disabled?: boolean
  onChange: (value: Record<string, any>) => void
}) {
  const catalog = useCatalog(props.source)
  const map = asObject(props.value)
  const options = withUnknown(catalog.data ?? [], Object.keys(map))

  const set = (key: string, raw: string) => {
    const next = { ...map }
    if (raw === '') delete next[key]
    else next[key] = props.kind === 'bool' ? raw === 'true' : raw
    props.onChange(next)
  }

  const current = (key: string): string => {
    if (!(key in map)) return ''
    return props.kind === 'bool' ? String(map[key] !== false) : String(map[key] ?? '')
  }

  return (
    <div id={props.id} className="pdvm-access">
      <CatalogState query={catalog} empty={!catalog.isLoading && options.length === 0} />
      {options.map((option) => (
        <div key={option.value} className="pdvm-access__row">
          <span className="pdvm-access__name">{option.label}</span>
          <select className="pdvm-access__select" value={current(option.value)} disabled={props.disabled} onChange={(e) => set(option.value, e.target.value)}>
            {props.kind === 'bool' ? (
              <>
                <option value="">{uiText('access.default')}</option>
                <option value="true">{uiText('access.enabled')}</option>
                <option value="false">{uiText('access.blocked')}</option>
              </>
            ) : (
              <>
                <option value="">{uiText('access.level.none')}</option>
                <option value="r">{uiText('access.level.r')}</option>
                <option value="w">{uiText('access.level.w')}</option>
              </>
            )}
          </select>
        </div>
      ))}
    </div>
  )
}

type ScopeValue = string | { FROM: string; TO: string }

function formatScope(values: any): string {
  return (Array.isArray(values) ? values : [])
    .map((v: any) => (v && typeof v === 'object' ? `${v.FROM ?? ''}..${v.TO ?? ''}` : String(v ?? '')))
    .filter(Boolean)
    .join(', ')
}

function parseScope(text: string): ScopeValue[] {
  return text
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
    .map((t) => {
      const range = t.split('..')
      return range.length === 2 && range[0].trim() && range[1].trim() ? { FROM: range[0].trim(), TO: range[1].trim() } : t
    })
}

function nextGrantKey(grants: Record<string, any>): string {
  const numbers = Object.keys(grants).map((k) => Number(k.replace(/\D/g, ''))).filter((n) => Number.isFinite(n))
  return `g${String((numbers.length ? Math.max(...numbers) : 0) + 1).padStart(2, '0')}`
}

function ScopeInput(props: { value: string; disabled?: boolean; placeholder: string; onCommit: (text: string) => void }) {
  const [text, setText] = useState(props.value)
  useEffect(() => setText(props.value), [props.value])
  return (
    <input
      className="pdvm-access__input"
      value={text}
      disabled={props.disabled}
      placeholder={props.placeholder}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => text !== props.value && props.onCommit(text)}
    />
  )
}

export function PdvmGrantList(props: { id?: string; value: any; disabled?: boolean; onChange: (value: Record<string, any>) => void }) {
  const rights = useCatalog('rights')
  const dimensions = useCatalog('dimensions')
  const grants = asObject(props.value)
  const keys = Object.keys(grants).sort()
  const rightOptions = withUnknown(rights.data ?? [], keys.map((k) => String(asObject(grants[k]).RIGHT || '')).filter(Boolean))

  const patch = (key: string, change: Record<string, any>) => props.onChange({ ...grants, [key]: { ...asObject(grants[key]), ...change } })
  const remove = (key: string) => {
    const next = { ...grants }
    delete next[key]
    props.onChange(next)
  }
  const add = () => props.onChange({ ...grants, [nextGrantKey(grants)]: { RIGHT: '', LEVEL: 'r', SCOPE: {} } })
  const setScope = (key: string, dimension: string, text: string) => {
    const scope = { ...asObject(asObject(grants[key]).SCOPE) }
    const values = parseScope(text)
    if (values.length) scope[dimension] = values
    else delete scope[dimension]
    patch(key, { SCOPE: scope })
  }

  return (
    <div id={props.id} className="pdvm-access">
      <CatalogState query={rights} empty={false} />
      {keys.length === 0 ? <div className="pdvm-access__hint">{uiText('grant.empty')}</div> : null}
      {keys.map((key) => {
        const grant = asObject(grants[key])
        const scope = asObject(grant.SCOPE)
        const dims = withUnknown(dimensions.data ?? [], Object.keys(scope))
        return (
          <div key={key} className="pdvm-access__grant">
            <div className="pdvm-access__row">
              <select
                className="pdvm-access__select pdvm-access__select--wide"
                aria-label={uiText('grant.right')}
                value={String(grant.RIGHT || '')}
                disabled={props.disabled}
                onChange={(e) => patch(key, { RIGHT: e.target.value })}
              >
                <option value="">{uiText('grant.right')}…</option>
                {rightOptions.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
              <select
                className="pdvm-access__select"
                aria-label={uiText('grant.level')}
                value={String(grant.LEVEL || 'r')}
                disabled={props.disabled}
                onChange={(e) => patch(key, { LEVEL: e.target.value })}
              >
                <option value="r">{uiText('access.level.r')}</option>
                <option value="w">{uiText('access.level.w')}</option>
              </select>
              <button type="button" className="pdvm-access__btn" disabled={props.disabled} onClick={() => remove(key)}>
                {uiText('grant.remove')}
              </button>
            </div>
            {dims.map((dimension) => (
              <label key={dimension.value} className="pdvm-access__scope">
                <span className="pdvm-access__name">{uiText('grant.scope')} {dimension.label}</span>
                <ScopeInput
                  value={formatScope(scope[dimension.value])}
                  disabled={props.disabled}
                  placeholder={uiText('grant.scopeHint')}
                  onCommit={(text) => setScope(key, dimension.value, text)}
                />
              </label>
            ))}
          </div>
        )
      })}
      <div>
        <button type="button" className="pdvm-access__btn" disabled={props.disabled} onClick={add}>
          {uiText('grant.add')}
        </button>
      </div>
    </div>
  )
}

export function PdvmStringList(props: { id?: string; value: any; disabled?: boolean; onChange: (value: string[]) => void }) {
  const list = asStringList(props.value)
  const text = list.join(', ')
  const [draft, setDraft] = useState(text)
  useEffect(() => setDraft(text), [text])
  return (
    <input
      id={props.id}
      className="pdvm-access__input"
      value={draft}
      disabled={props.disabled}
      placeholder={uiText('stringList.hint')}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => draft !== text && props.onChange(asStringList(draft))}
    />
  )
}
