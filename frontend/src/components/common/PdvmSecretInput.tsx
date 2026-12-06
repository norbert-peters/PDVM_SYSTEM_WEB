import { useCallback, useEffect, useState } from 'react'
import { credentialsAPI, type CredentialInfo } from '../../api/client'

function newCredentialName(prefix: string): string {
  const id = typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID().slice(0, 8) : String(Date.now())
  return `${prefix}-${id}`
}

function errorText(err: any): string {
  const status = err?.response?.status
  if (status === 403) return 'Keine Berechtigung (Admin-Recht erforderlich)'
  const detail = err?.response?.data?.detail
  return typeof detail === 'string' ? detail : err?.message || 'Fehler'
}

/**
 * Write-only Eingabe fuer Passwoerter (Control-Typ `password`).
 * Der Feldwert ist der Name des Zugangsdatensatzes (Verweis, kein Geheimnis). Das Passwort geht direkt an
 * PUT /api/credentials/{name}, wird nie angezeigt und nie als Feldwert gehalten.
 */
export function PdvmSecretInput(props: {
  id?: string
  name: string
  namePrefix?: string
  nameEditable?: boolean
  disabled?: boolean
  onNameChange: (name: string) => void
}) {
  const { name, namePrefix = 'cred', nameEditable, disabled, onNameChange } = props
  const [info, setInfo] = useState<CredentialInfo | null>(null)
  const [secret, setSecret] = useState('')
  const [nameDraft, setNameDraft] = useState(name)

  useEffect(() => {
    setNameDraft(name)
  }, [name])

  const commitName = () => {
    const next = nameDraft.trim()
    if (next !== name) onNameChange(next)
  }
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!name) {
      setInfo(null)
      return
    }
    try {
      setInfo(await credentialsAPI.getInfo(name))
      setError(null)
    } catch (err) {
      setInfo(null)
      setError(errorText(err))
    }
  }, [name])

  useEffect(() => {
    void load()
  }, [load])

  const save = async () => {
    if (!secret) return
    const target = name || newCredentialName(namePrefix)
    try {
      setBusy(true)
      setError(null)
      const saved = await credentialsAPI.setPassword(target, secret)
      setInfo(saved)
      setSecret('')
      if (target !== name) onNameChange(target)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const fromEnv = info?.source === 'env'
  const locked = fromEnv || info?.can_change === false
  const status = fromEnv
    ? 'Kommt aus der Konfiguration (nicht änderbar)'
    : info?.can_change === false
      ? info.reason || 'Nur ein Superadmin darf diesen Zugang ändern'
      : info?.exists
        ? 'Passwort gesetzt'
        : 'Noch kein Passwort gesetzt'

  const rollback = async () => {
    try {
      setBusy(true)
      setError(null)
      setInfo(await credentialsAPI.rollback(name))
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={{ display: 'grid', gap: 6, width: '100%' }}>
      <div style={{ fontSize: 12, opacity: 0.8 }}>{status}</div>
      {nameEditable ? (
        <input
          className="pdvm-pic__input"
          type="text"
          autoComplete="off"
          value={nameDraft}
          placeholder="Name des Zugangs (leer = automatisch beim Speichern)"
          disabled={disabled || busy || locked}
          onChange={(e) => setNameDraft(e.target.value)}
          onBlur={commitName}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              commitName()
            }
          }}
        />
      ) : null}
      <div style={{ display: 'flex', gap: 8 }}>
        <input
          id={props.id}
          className="pdvm-pic__input"
          type="password"
          autoComplete="new-password"
          value={secret}
          placeholder={info?.exists ? 'Neues Passwort eingeben, um es zu ersetzen' : 'Passwort eingeben'}
          disabled={disabled || busy || locked}
          onChange={(e) => setSecret(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              void save()
            }
          }}
        />
        <button type="button" className="pdvm-pic__openBtn" disabled={disabled || busy || locked || !secret} onClick={() => void save()}>
          {busy ? 'Prüft & speichert…' : 'Speichern'}
        </button>
        {info?.can_rollback ? (
          <button type="button" className="pdvm-pic__openBtn" disabled={disabled || busy} onClick={() => void rollback()}>
            Vorheriges Passwort
          </button>
        ) : null}
      </div>
      {error ? <div style={{ fontSize: 12, color: 'var(--color-error-text)' }}>{error}</div> : null}
    </div>
  )
}
