import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { helpAPI, type HelpScope, type TooltipTarget } from '../../api/client'
import { uiText } from '../../i18n/uiTexts'
import './help.css'

const MAX_CHARS = 200
const NO_LANGUAGES: string[] = []

function errorText(error: any): string {
  const detail = error?.response?.data?.detail
  return typeof detail === 'string' ? detail : error?.message || uiText('help.edit.failed')
}

function languageLabel(language: string): string {
  return language.toUpperCase().startsWith('DE') ? uiText('help.lang.de') : uiText('help.lang.en')
}

/**
 * Control-Typ `tooltip_text` (Regel 1.27): Tooltip eines Menueeintrags oder einer Aktion, Deutsch | Englisch nebeneinander.
 * Wie das Passwort-Control schreibt es sofort (nicht ueber den Datensatz) und braucht die Rolle `sys_hilfe` bzw. `man_hilfe`;
 * ein Mandant ersetzt den Systemtext. Gespeicherte Texte sind sofort freigegeben.
 */
export function PdvmTooltipInput(props: { id?: string; target: TooltipTarget | null; disabled?: boolean; onSaved?: () => void }) {
  const { target } = props
  const queryClient = useQueryClient()
  const editQuery = useQuery({
    queryKey: ['help-edit', target?.type, target?.uid],
    queryFn: () => helpAPI.edit(target!.type, target!.uid),
    enabled: !!target,
    retry: false,
    staleTime: 0,
  })
  const data = editQuery.data
  const [scope, setScope] = useState<HelpScope>('system')
  const [values, setValues] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)

  const scopes = useMemo(() => (['system', 'mandant'] as HelpScope[]).filter((s) => data?.can_edit[s]), [data])
  const activeScope: HelpScope = scopes.includes(scope) ? scope : scopes[0] ?? 'system'
  const scopeData = data ? data[activeScope] : undefined
  const languages = data?.languages ?? NO_LANGUAGES

  const stored = useMemo(() => {
    const out: Record<string, string> = {}
    for (const lang of languages) {
      const entry = scopeData?.languages[lang]
      out[lang] = entry?.draft?.TEXT ?? entry?.main?.TEXT ?? ''
    }
    return out
  }, [languages, scopeData])

  useEffect(() => {
    setValues(stored)
  }, [stored])

  if (!target) return <div className="pdvm-help-editor__missing">{uiText('tooltip.noTarget')}</div>
  if (editQuery.isLoading) return <div className="pdvm-help-editor__missing">{uiText('help.loading')}</div>
  if (editQuery.isError || !data || scopes.length === 0) return <div className="pdvm-help-editor__missing">{uiText('tooltip.noRole')}</div>

  const changed = languages.filter((lang) => (values[lang] ?? '').trim() !== '' && (values[lang] ?? '').trim() !== stored[lang])

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ['help-edit'] })
    await queryClient.invalidateQueries({ queryKey: ['help-tooltips'] })
    props.onSaved?.()
  }

  const save = async () => {
    setBusy(true)
    setMessage(null)
    try {
      const texts: Record<string, string> = {}
      for (const lang of changed) texts[lang] = (values[lang] ?? '').trim()
      await helpAPI.saveTooltip(activeScope, target, texts)
      await refresh()
      setMessage({ kind: 'ok', text: uiText('tooltip.saved') })
    } catch (error) {
      setMessage({ kind: 'error', text: errorText(error) })
    } finally {
      setBusy(false)
    }
  }

  const reset = async () => {
    if (!window.confirm(uiText('tooltip.resetConfirm'))) return
    setBusy(true)
    setMessage(null)
    try {
      await helpAPI.resetMandant(target.type, target.uid)
      await refresh()
    } catch (error) {
      setMessage({ kind: 'error', text: errorText(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="pdvm-help-editor pdvm-help-tooltip">
      <div className="pdvm-help-tooltip__hint">{uiText(target.type === 'action' ? 'tooltip.hint.action' : 'tooltip.hint.menu_item')}</div>
      {scopes.length > 1 ? (
        <label className="pdvm-help-editor__bar">
          <span>{uiText('help.edit.scope')}</span>
          <select value={activeScope} disabled={busy || props.disabled} onChange={(event) => setScope(event.target.value as HelpScope)}>
            {scopes.map((s) => (
              <option key={s} value={s}>
                {uiText(s === 'system' ? 'help.edit.scope.system' : 'help.edit.scope.mandant')}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <div className="pdvm-help-tooltip__cols" style={{ gridTemplateColumns: `repeat(${Math.max(languages.length, 1)}, minmax(0, 1fr))` }}>
        {languages.map((lang, index) => {
          const value = values[lang] ?? ''
          return (
            <div key={lang} className="pdvm-help-editor__cell">
              <div className="pdvm-help-editor__langName">{languageLabel(lang)}</div>
              <input
                id={index === 0 ? props.id : undefined}
                type="text"
                className="pdvm-help-editor__input"
                value={value}
                maxLength={MAX_CHARS}
                disabled={busy || props.disabled}
                aria-label={languageLabel(lang)}
                onChange={(event) => setValues((current) => ({ ...current, [lang]: event.target.value }))}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault()
                    if (changed.length) void save()
                  }
                }}
              />
              <div className="pdvm-help-editor__status">
                {uiText('tooltip.chars').replace('{count}', String(value.length)).replace('{max}', String(MAX_CHARS))}
              </div>
            </div>
          )
        })}
      </div>
      <div className="pdvm-help-editor__bar">
        <button type="button" className="pdvm-help-editor__btn" disabled={busy || props.disabled || changed.length === 0} onClick={() => void save()}>
          {uiText('tooltip.save')}
        </button>
        {activeScope === 'mandant' && scopeData?.exists ? (
          <button type="button" className="pdvm-help-editor__btn" disabled={busy || props.disabled} onClick={() => void reset()}>
            {uiText('tooltip.reset')}
          </button>
        ) : null}
        {message ? <span className={`pdvm-help-editor__message--${message.kind}`}>{message.text}</span> : null}
      </div>
    </div>
  )
}
