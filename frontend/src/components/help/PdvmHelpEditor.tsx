/**
 * Blockeditor der Hilfe (Regel 1.27, Spezifikation Abschnitt 10): Parallelansicht Deutsch | Englisch, Entwurf und Freigabe,
 * Mandantentext (ersetzen/ergänzen, zurück auf Standard) und Bilder. Gespeichert wird nur über die Hilfe-API (Gateway).
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  helpAPI,
  type HelpBlock,
  type HelpEditData,
  type HelpEditScope,
  type HelpSaveLanguage,
  type HelpScope,
  type HelpTargetType,
} from '../../api/client'
import { uiText, type UiTextKey } from '../../i18n/uiTexts'
import { HelpImage } from './HelpImage'
import { PdvmHelpRenderer } from './PdvmHelpRenderer'
import {
  BLOCK_TYPES,
  CALLOUTS,
  WIDTHS,
  blocksFor,
  changeType,
  compile,
  copyStructure,
  duplicateRow,
  emptyRow,
  isEmptyContent,
  rowsFromBlocks,
  type BlockType,
  type EditorRow,
  type RowFields,
  type Variant,
} from './helpEditorModel'
import './help.css'

type Mode = 'replace' | 'append'

const LANG_KEY: Record<string, UiTextKey> = { 'DE-DE': 'help.lang.de', 'EN-US': 'help.lang.en' }
const VARIANTS: Variant[] = ['normal', 'lead', 'small']

function langLabel(lang: string): string {
  return LANG_KEY[lang] ? uiText(LANG_KEY[lang]) : lang
}

function errorText(error: any): string {
  const detail = error?.response?.data?.detail ?? error?.response?.data?.message
  if (typeof detail === 'string') return detail
  if (detail) return JSON.stringify(detail)
  return error?.message || uiText('help.edit.failed')
}

interface Initial {
  rows: EditorRow[]
  titles: Record<string, string>
  mode: Mode
  originals: Record<string, string>
}

function buildInitial(scope: HelpEditScope, languages: string[]): Initial {
  const perLanguage: Record<string, HelpBlock[]> = {}
  const titles: Record<string, string> = {}
  let mode: Mode = 'append'
  for (const lang of languages) {
    const entry = scope.languages[lang]
    const content = entry?.draft ?? entry?.main
    perLanguage[lang] = content?.BLOCKS ?? []
    titles[lang] = content?.TITLE ?? ''
    if (content?.MODE) mode = content.MODE
  }
  const rows = rowsFromBlocks(perLanguage, languages)
  const originals: Record<string, string> = {}
  for (const lang of languages) originals[lang] = JSON.stringify(compile(rows, titles, lang))
  return { rows, titles, mode, originals }
}

function InlineField(props: { value: string; onChange: (value: string) => void; rows?: number; toolbar?: boolean; label: string }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const wrap = (before: string, after: string) => {
    const el = ref.current
    if (!el) return
    const start = el.selectionStart
    const end = el.selectionEnd
    props.onChange(props.value.slice(0, start) + before + props.value.slice(start, end) + after + props.value.slice(end))
    requestAnimationFrame(() => {
      el.focus()
      el.setSelectionRange(start + before.length, end + before.length)
    })
  }
  return (
    <div className="pdvm-help-editor__field">
      {props.toolbar ? (
        <div className="pdvm-help-editor__toolbar">
          <button type="button" tabIndex={-1} title={uiText('help.edit.bold')} onClick={() => wrap('**', '**')}>
            <strong>B</strong>
          </button>
          <button type="button" tabIndex={-1} title={uiText('help.edit.italic')} onClick={() => wrap('*', '*')}>
            <em>I</em>
          </button>
          <button type="button" tabIndex={-1} title={uiText('help.edit.codeInline')} onClick={() => wrap('`', '`')}>
            {'<>'}
          </button>
          <button type="button" tabIndex={-1} title={uiText('help.edit.link')} onClick={() => wrap('[', '](https://)')}>
            🔗
          </button>
        </div>
      ) : null}
      <textarea
        ref={ref}
        className="pdvm-help-editor__input"
        rows={props.rows ?? 3}
        value={props.value}
        aria-label={props.label}
        onChange={(event) => props.onChange(event.target.value)}
      />
    </div>
  )
}

function SmallInput(props: { value: string; onChange: (value: string) => void; label: string }) {
  return (
    <input
      type="text"
      className="pdvm-help-editor__input"
      value={props.value}
      aria-label={props.label}
      placeholder={props.label}
      onChange={(event) => props.onChange(event.target.value)}
    />
  )
}

function statusText(entry: HelpEditScope['languages'][string] | undefined): string {
  if (!entry) return uiText('help.edit.status.none')
  const parts: string[] = []
  if (entry.main && entry.STATUS === 'approved') parts.push(uiText('help.edit.status.approved').replace('{version}', entry.VERSION || ''))
  if (entry.draft) parts.push(uiText('help.edit.status.draft'))
  return parts.length ? parts.join(', ') : uiText('help.edit.status.none')
}

export function PdvmHelpEditor(props: {
  target: { type: HelpTargetType; uid: string }
  data: HelpEditData
  /** Nach Speichern, Freigeben oder Zurücksetzen: Daten neu laden */
  onChanged: () => void
}) {
  const { target, data, onChanged } = props
  const languages = data.languages
  const defaultLanguage = data.default_language
  const scopes = (['system', 'mandant'] as HelpScope[]).filter((s) => data.can_edit[s])
  const [scope, setScope] = useState<HelpScope>(scopes[0] ?? 'mandant')
  const initial = useMemo(() => buildInitial(data[scope], languages), [data, scope, languages])

  const [rows, setRows] = useState<EditorRow[]>(initial.rows)
  const [titles, setTitles] = useState<Record<string, string>>(initial.titles)
  const [mode, setMode] = useState<Mode>(initial.mode)
  const [insertType, setInsertType] = useState<BlockType>('p')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [preview, setPreview] = useState(false)
  const [previewLang, setPreviewLang] = useState(defaultLanguage)

  useEffect(() => {
    setRows(initial.rows)
    setTitles(initial.titles)
    setMode(initial.mode)
  }, [initial])

  const scopeData = data[scope]
  const modeChanged = scope === 'mandant' && mode !== initial.mode
  const changedLanguages = languages.filter((lang) => {
    const content = compile(rows, titles, lang)
    return JSON.stringify(content) !== initial.originals[lang] || (modeChanged && !isEmptyContent(content))
  })
  const dirty = changedLanguages.length > 0

  const updateRow = (index: number, patch: Partial<EditorRow>) =>
    setRows((current) => current.map((row, i) => (i === index ? { ...row, ...patch } : row)))
  const updateFields = (index: number, lang: string, patch: RowFields) =>
    setRows((current) =>
      current.map((row, i) => (i === index ? { ...row, texts: { ...row.texts, [lang]: { ...(row.texts[lang] ?? {}), ...patch } } } : row)),
    )
  const move = (index: number, delta: number) =>
    setRows((current) => {
      const next = [...current]
      const to = index + delta
      if (to < 0 || to >= next.length) return current
      ;[next[index], next[to]] = [next[to], next[index]]
      return next
    })
  const insertAt = (index: number) => setRows((current) => [...current.slice(0, index), emptyRow(current, insertType, languages), ...current.slice(index)])

  const buildPayload = (): Record<string, HelpSaveLanguage | null> => {
    const payload: Record<string, HelpSaveLanguage | null> = {}
    for (const lang of changedLanguages) {
      const content = compile(rows, titles, lang)
      payload[lang] = isEmptyContent(content) ? null : { title: content.title, blocks: content.blocks, ...(scope === 'mandant' ? { mode } : {}) }
    }
    return payload
  }

  const run = async (action: () => Promise<string | null>) => {
    setBusy(true)
    setMessage(null)
    try {
      const text = await action()
      if (text) setMessage({ kind: 'ok', text })
    } catch (error) {
      setMessage({ kind: 'error', text: errorText(error) })
    } finally {
      setBusy(false)
    }
  }

  const saveDraft = () =>
    run(async () => {
      if (!dirty) return uiText('help.edit.nothing')
      await helpAPI.save(scope, target.type, target.uid, buildPayload())
      onChanged()
      return uiText('help.edit.saved')
    })

  const release = () =>
    run(async () => {
      if (dirty) await helpAPI.save(scope, target.type, target.uid, buildPayload())
      const fresh = await helpAPI.edit(target.type, target.uid)
      const withDraft = languages.filter((lang) => fresh[scope].languages[lang]?.draft)
      if (withDraft.length) await helpAPI.approve(scope, target.type, target.uid, withDraft)
      onChanged()
      return withDraft.length ? uiText('help.edit.released') : uiText('help.edit.nothing')
    })

  const resetMandant = () =>
    run(async () => {
      if (!window.confirm(uiText('help.edit.resetConfirm'))) return null
      await helpAPI.resetMandant(target.type, target.uid)
      onChanged()
      return null
    })

  const useSystemText = () => {
    const perLanguage: Record<string, HelpBlock[]> = {}
    const nextTitles: Record<string, string> = {}
    for (const lang of languages) {
      const entry = data.system.languages[lang]
      const content = entry?.main ?? entry?.draft
      perLanguage[lang] = content?.BLOCKS ?? []
      nextTitles[lang] = content?.TITLE ?? ''
    }
    setRows(rowsFromBlocks(perLanguage, languages))
    setTitles(nextTitles)
    setMode('replace')
  }

  const upload = (index: number, file: File | undefined) => {
    if (!file) return
    void run(async () => {
      const result = await helpAPI.uploadImage(scope, file)
      updateRow(index, { ref: result.uid })
      return null
    })
  }

  const previewBlocks = blocksFor(rows, previewLang)

  const renderTexts = (row: EditorRow, index: number, lang: string): ReactNode => {
    const fields = row.texts[lang]
    if (fields === undefined) return <div className="pdvm-help-editor__missing">—</div>
    const label = `${langLabel(lang)}: ${uiText(`help.block.${row.type}` as UiTextKey)}`
    switch (row.type) {
      case 'divider':
        return <hr className="pdvm-help__divider" />
      case 'ul':
      case 'ol':
        return (
          <InlineField
            label={`${label} – ${uiText('help.edit.items')}`}
            rows={4}
            toolbar
            value={(fields.ITEMS ?? ['']).join('\n')}
            onChange={(value) => updateFields(index, lang, { ITEMS: value.split('\n') })}
          />
        )
      case 'image':
        return (
          <>
            <SmallInput label={uiText('help.edit.alt')} value={fields.ALT ?? ''} onChange={(value) => updateFields(index, lang, { ALT: value })} />
            <SmallInput label={uiText('help.edit.caption')} value={fields.CAPTION ?? ''} onChange={(value) => updateFields(index, lang, { CAPTION: value })} />
          </>
        )
      case 'code':
        return <InlineField label={label} rows={4} value={fields.TEXT ?? ''} onChange={(value) => updateFields(index, lang, { TEXT: value })} />
      default:
        return (
          <>
            {CALLOUTS.includes(row.type) ? (
              <SmallInput label={uiText('help.edit.calloutTitle')} value={fields.TITLE ?? ''} onChange={(value) => updateFields(index, lang, { TITLE: value })} />
            ) : null}
            <InlineField
              label={label}
              rows={row.type === 'h1' || row.type === 'h2' || row.type === 'h3' ? 1 : 3}
              toolbar
              value={fields.TEXT ?? ''}
              onChange={(value) => updateFields(index, lang, { TEXT: value })}
            />
          </>
        )
    }
  }

  const columns = { gridTemplateColumns: `repeat(${languages.length}, minmax(0, 1fr))` }

  return (
    <div className="pdvm-help-editor">
      <div className="pdvm-help-editor__bar">
        {scopes.length > 1 ? (
          <label className="pdvm-help-editor__inline">
            {uiText('help.edit.scope')}
            <select value={scope} onChange={(event) => setScope(event.target.value as HelpScope)} disabled={busy || dirty}>
              {scopes.map((s) => (
                <option key={s} value={s}>
                  {uiText(s === 'system' ? 'help.edit.scope.system' : 'help.edit.scope.mandant')}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {scope === 'mandant' ? (
          <>
            <label className="pdvm-help-editor__inline">
              {uiText('help.edit.mode')}
              <select value={mode} onChange={(event) => setMode(event.target.value as Mode)} disabled={busy}>
                <option value="append">{uiText('help.edit.mode.append')}</option>
                <option value="replace">{uiText('help.edit.mode.replace')}</option>
              </select>
            </label>
            <button type="button" className="pdvm-help-editor__btn" onClick={useSystemText} disabled={busy}>
              {uiText('help.edit.useSystem')}
            </button>
            {scopeData.exists ? (
              <button type="button" className="pdvm-help-editor__btn" onClick={resetMandant} disabled={busy}>
                {uiText('help.edit.reset')}
              </button>
            ) : null}
          </>
        ) : null}
        <button type="button" className="pdvm-help-editor__btn" onClick={() => setPreview((v) => !v)} aria-pressed={preview}>
          {uiText('help.edit.preview')}
        </button>
      </div>

      <div className="pdvm-help-editor__langHead" style={columns}>
        {languages.map((lang) => (
          <div key={lang}>
            <div className="pdvm-help-editor__langName">{langLabel(lang)}</div>
            <div className="pdvm-help-editor__status">{statusText(scopeData.languages[lang])}</div>
          </div>
        ))}
      </div>
      <div className="pdvm-help-editor__cols" style={columns}>
        {languages.map((lang) => (
          <SmallInput
            key={lang}
            label={`${uiText('help.edit.title')} (${langLabel(lang)})`}
            value={titles[lang] ?? ''}
            onChange={(value) => setTitles((current) => ({ ...current, [lang]: value }))}
          />
        ))}
      </div>

      <div className="pdvm-help-editor__bar">
        <label className="pdvm-help-editor__inline">
          {uiText('help.edit.addBlock')}
          <select value={insertType} onChange={(event) => setInsertType(event.target.value as BlockType)}>
            {BLOCK_TYPES.map((type) => (
              <option key={type} value={type}>
                {uiText(`help.block.${type}` as UiTextKey)}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="pdvm-help-editor__btn" onClick={() => insertAt(rows.length)}>
          +
        </button>
        {languages.length > 1 ? (
          <button type="button" className="pdvm-help-editor__btn" onClick={() => setRows((current) => copyStructure(current, defaultLanguage, languages))}>
            {uiText('help.edit.copyStructure')}
          </button>
        ) : null}
      </div>

      {rows.length === 0 ? <div className="pdvm-help-modal__status">{uiText('help.edit.empty')}</div> : null}

      {rows.map((row, index) => (
        <div key={row.id} className="pdvm-help-editor__row">
          <div className="pdvm-help-editor__rowHead">
            <select
              value={row.type}
              aria-label={uiText('help.edit.addBlock')}
              onChange={(event) => setRows((current) => current.map((r, i) => (i === index ? changeType(r, event.target.value as BlockType) : r)))}
            >
              {BLOCK_TYPES.map((type) => (
                <option key={type} value={type}>
                  {uiText(`help.block.${type}` as UiTextKey)}
                </option>
              ))}
            </select>
            {row.type === 'p' ? (
              <select
                value={row.variant ?? 'normal'}
                aria-label={uiText('help.edit.variant')}
                onChange={(event) => updateRow(index, { variant: event.target.value as Variant })}
              >
                {VARIANTS.map((variant) => (
                  <option key={variant} value={variant}>
                    {uiText(`help.variant.${variant}` as UiTextKey)}
                  </option>
                ))}
              </select>
            ) : null}
            {row.type === 'image' ? (
              <select value={row.width ?? 100} aria-label={uiText('help.edit.width')} onChange={(event) => updateRow(index, { width: Number(event.target.value) })}>
                {WIDTHS.map((width) => (
                  <option key={width} value={width}>
                    {width} %
                  </option>
                ))}
              </select>
            ) : null}
            <span className="pdvm-help-editor__spacer" />
            <button type="button" title={uiText('help.edit.moveUp')} aria-label={uiText('help.edit.moveUp')} onClick={() => move(index, -1)} disabled={index === 0}>
              ↑
            </button>
            <button type="button" title={uiText('help.edit.moveDown')} aria-label={uiText('help.edit.moveDown')} onClick={() => move(index, 1)} disabled={index === rows.length - 1}>
              ↓
            </button>
            <button type="button" title={uiText('help.edit.insertBelow')} aria-label={uiText('help.edit.insertBelow')} onClick={() => insertAt(index + 1)}>
              +
            </button>
            <button
              type="button"
              title={uiText('help.edit.duplicate')}
              aria-label={uiText('help.edit.duplicate')}
              onClick={() => setRows((current) => [...current.slice(0, index + 1), duplicateRow(current, index), ...current.slice(index + 1)])}
            >
              ⧉
            </button>
            <button
              type="button"
              title={uiText('help.edit.remove')}
              aria-label={uiText('help.edit.remove')}
              onClick={() => setRows((current) => current.filter((_, i) => i !== index))}
            >
              ✕
            </button>
          </div>
          {row.type === 'image' ? (
            <div className="pdvm-help-editor__imageBox">
              {row.ref ? <HelpImage refUid={row.ref} alt={row.texts[defaultLanguage]?.ALT || uiText('help.image')} /> : <div className="pdvm-help__imagePlaceholder">{uiText('help.edit.noImage')}</div>}
              <label className="pdvm-help-editor__btn pdvm-help-editor__file">
                {uiText('help.edit.upload')}
                <input type="file" accept="image/png,image/svg+xml,.png,.svg" hidden disabled={busy} onChange={(event) => { upload(index, event.target.files?.[0]); event.target.value = '' }} />
              </label>
            </div>
          ) : null}
          <div className="pdvm-help-editor__cols" style={columns}>
            {languages.map((lang) => (
              <div key={lang} className="pdvm-help-editor__cell">
                {renderTexts(row, index, lang)}
              </div>
            ))}
          </div>
        </div>
      ))}

      {preview ? (
        <div className="pdvm-help-editor__preview">
          <div className="pdvm-help-editor__bar">
            {languages.map((lang) => (
              <button key={lang} type="button" className="pdvm-help-editor__btn" aria-pressed={previewLang === lang} onClick={() => setPreviewLang(lang)}>
                {langLabel(lang)}
              </button>
            ))}
          </div>
          <h2 className="pdvm-help__h1">{titles[previewLang]}</h2>
          <PdvmHelpRenderer sections={[{ source: scope, mode: scope === 'mandant' ? mode : 'base', draft: false, blocks: previewBlocks }]} />
        </div>
      ) : null}

      <div className="pdvm-help-editor__footer">
        {message ? <span className={`pdvm-help-editor__message pdvm-help-editor__message--${message.kind}`}>{message.text}</span> : null}
        {dirty ? <span className="pdvm-help-editor__dirty">{uiText('help.edit.unsaved')}</span> : null}
        <span className="pdvm-help-editor__spacer" />
        <button type="button" className="pdvm-modal__btn" onClick={() => void saveDraft()} disabled={busy || !dirty}>
          {uiText('help.edit.saveDraft')}
        </button>
        <button type="button" className="pdvm-modal__btn pdvm-modal__btn--primary" onClick={() => void release()} disabled={busy}>
          {uiText('help.edit.release')}
        </button>
      </div>
    </div>
  )
}
