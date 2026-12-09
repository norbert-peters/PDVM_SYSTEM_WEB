import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { helpAPI, type HelpCoverageRow, type HelpCoverageState, type HelpTargetType } from '../../api/client'
import { uiText, type UiTextKey } from '../../i18n/uiTexts'
import { PdvmHelpModal } from './PdvmHelpModal'
import './help.css'

const TYPES: HelpTargetType[] = ['app', 'menu', 'dialog', 'view', 'frame', 'frame_tab', 'control']
const STATES: HelpCoverageState[] = ['missing', 'draft', 'approved']

const typeLabel = (type: string) => uiText(`help.review.type.${type}` as UiTextKey)
const stateLabel = (state: string) => uiText(`help.review.state.${state}` as UiTextKey)

function enText(row: HelpCoverageRow): string {
  const missing = Object.values(row.en).some((state) => state === 'none')
  return missing ? uiText('help.review.enMissing') : '✓'
}

/**
 * „Entwürfe zur Prüfung“ (Regel 1.27, Phase 5): alle Ziele der Hilfe mit ihrem Stand (`GET /api/help/coverage`).
 * Ein Klick öffnet das Hilfefenster des Ziels; dort wird geprüft, korrigiert und freigegeben.
 */
export default function HelpReviewPage() {
  const queryClient = useQueryClient()
  const [type, setType] = useState<HelpTargetType | ''>('')
  const [state, setState] = useState<HelpCoverageState | ''>('draft')
  const [open, setOpen] = useState<HelpCoverageRow | null>(null)

  const query = useQuery({
    queryKey: ['help-coverage', type, state],
    queryFn: () => helpAPI.coverage(type || undefined, state || undefined),
    retry: false,
  })
  const summary = query.data?.summary ?? {}
  const rows = query.data?.targets ?? []

  if (query.isError) {
    return <div className="pdvm-help-review"><div className="pdvm-help-editor__message--error">{uiText('help.review.noRole')}</div></div>
  }

  return (
    <div className="pdvm-help-review">
      <h2>{uiText('help.review.title')}</h2>
      <p>{uiText('help.review.intro')}</p>

      <table className="pdvm-help-review__summary">
        <thead>
          <tr>
            <th>{uiText('help.review.type')}</th>
            <th>{uiText('help.review.total')}</th>
            {STATES.map((s) => (
              <th key={s}>{stateLabel(s)}</th>
            ))}
            <th>{uiText('help.review.en')}: {uiText('help.review.enMissing')}</th>
          </tr>
        </thead>
        <tbody>
          {TYPES.filter((t) => summary[t]).map((t) => (
            <tr key={t}>
              <td>{typeLabel(t)}</td>
              <td>{summary[t].total}</td>
              {STATES.map((s) => (
                <td key={s}>{summary[t][s]}</td>
              ))}
              <td>{summary[t].en_missing}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="pdvm-help-editor__bar">
        <label>
          {uiText('help.review.type')}{' '}
          <select className="pdvm-help-review__select" value={type} onChange={(event) => setType(event.target.value as HelpTargetType | '')}>
            <option value="">{uiText('help.review.all')}</option>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {typeLabel(t)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {uiText('help.review.state')}{' '}
          <select className="pdvm-help-review__select" value={state} onChange={(event) => setState(event.target.value as HelpCoverageState | '')}>
            <option value="">{uiText('help.review.all')}</option>
            {STATES.map((s) => (
              <option key={s} value={s}>
                {stateLabel(s)}
              </option>
            ))}
          </select>
        </label>
      </div>

      {rows.length === 0 && !query.isLoading ? <div className="pdvm-help-editor__missing">{uiText('help.review.empty')}</div> : null}
      <table className="pdvm-help-review__list">
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.type}:${row.uid}`}>
              <td>{typeLabel(row.type)}</td>
              <td>{row.name}</td>
              <td>{stateLabel(row.state)}</td>
              <td title={uiText('help.review.en')}>EN {enText(row)}</td>
              <td>{row.has_mandant ? uiText('help.review.mandant') : ''}</td>
              <td>
                <button type="button" className="pdvm-help-editor__btn" onClick={() => setOpen(row)}>
                  {uiText('help.review.open')}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {open ? (
        <PdvmHelpModal
          open
          target={{ type: open.type, uid: open.uid }}
          name={open.name}
          onClose={() => {
            setOpen(null)
            void queryClient.invalidateQueries({ queryKey: ['help-coverage'] })
          }}
        />
      ) : null}
    </div>
  )
}
