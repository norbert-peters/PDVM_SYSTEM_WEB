import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import Login from './components/Login'
import MandantSelect from './components/MandantSelect'
import MandantCreate from './components/MandantCreate'
import Dashboard from './components/Dashboard'
import Welcome from './components/Welcome'
import TableView from './components/TableView'
import PdvmViewPage from './components/views/PdvmViewPage'
import PdvmDialogPage from './components/dialogs/PdvmDialogPage'
import ThemeEditorPage from './components/design/ThemeEditorPage'
import HelpReviewPage from './components/help/HelpReviewPage'
import HelpPage from './components/help/HelpPage'
import MenuHome from './components/menu/MenuHome'
import { AppLayout } from './components/layout'
import { MenuProvider } from './contexts/MenuContext'
import { ThemeProvider, applyStoredThemeMode } from './contexts/ThemeContext'
import { AuthProvider, useAuth } from './contexts/AuthContext'
import type { Mandant } from './contexts/AuthContext'
import { authAPI } from './api/client'
import { PdvmDialogModal } from './components/common/PdvmDialogModal'
import { AppFavicon } from './components/common/AppFavicon'
import { useMenu } from './contexts/MenuContext'

/** Favicon der aktiven Anwendung (ROOT.ICON des Menüs, sonst System-Icon) */
function MenuFavicon() {
  const { currentMenu, currentApp } = useMenu()
  return <AppFavicon iconRef={currentMenu?.ROOT?.ICON} appName={currentApp} />
}

function AppContent() {
  const { token, mandantId, login, updateToken, logout, selectMandant } = useAuth()
  const [idleWarningOpen, setIdleWarningOpen] = useState(false)
  const [idleRemainingSec, setIdleRemainingSec] = useState<number | null>(null)
  const lastActivityRef = useRef<number>(Date.now())
  const warningShownRef = useRef<boolean>(false)
  const keepAliveBusyRef = useRef<boolean>(false)
  const idleWarningOpenRef = useRef<boolean>(false)
  const idleConfigRef = useRef<{ timeout: number; warning: number }>({ timeout: 0, warning: 0 })

  // NOTE: state 'token' and 'mandantId' now come from context

  // Ohne Mandant gibt es kein Theme der Sitzung: nur den zuletzt benutzten Hell/Dunkel-Modus anwenden (vor dem ersten Paint)
  useLayoutEffect(() => {
    if (!mandantId) applyStoredThemeMode()
  }, [mandantId])

  useEffect(() => {
    if (!token) {
      document.title = 'PDVM System - Login'
      return
    }

    if (!mandantId) {
      document.title = 'PDVM System - Mandant wählen'
      return
    }
  }, [token, mandantId])
  
  const handleLogin = (newToken: string) => {
    login(newToken)
  }

  const handleMandantSelected = (mandant: Mandant) => {
    selectMandant(mandant)
  }

  const setIdleWarning = (open: boolean) => {
    idleWarningOpenRef.current = open
    setIdleWarningOpen(open)
  }

  const touchActivity = () => {
    lastActivityRef.current = Date.now()
    warningShownRef.current = false
    if (idleWarningOpenRef.current) setIdleWarning(false)
  }

  useEffect(() => {
    if (!token || !mandantId) {
      setIdleWarning(false)
      setIdleRemainingSec(null)
      return
    }

    const timeout = Number(localStorage.getItem('idle_timeout') || 0)
    const warning = Number(localStorage.getItem('idle_warning') || 0)
    if (!Number.isFinite(timeout) || timeout <= 0) {
      setIdleWarning(false)
      setIdleRemainingSec(null)
      return
    }

    idleConfigRef.current = {
      timeout: Math.trunc(timeout),
      warning: Number.isFinite(warning) && warning > 0 ? Math.trunc(warning) : 0,
    }
    lastActivityRef.current = Date.now()
    warningShownRef.current = false
    setIdleWarning(false)

    const onActivity = () => {
      touchActivity()
    }

    const events = ['mousemove', 'mousedown', 'keydown', 'scroll', 'touchstart', 'wheel', 'pointerdown', 'pointermove']
    events.forEach((evt) => window.addEventListener(evt, onActivity, { passive: true }))

    const tick = () => {
      const now = Date.now()
      const cfg = idleConfigRef.current
      const idleMs = now - lastActivityRef.current
      const remainingMs = cfg.timeout * 1000 - idleMs
      const remainingSec = Math.max(0, Math.ceil(remainingMs / 1000))
      setIdleRemainingSec(remainingSec)

      if (remainingMs <= 0) {
        logout()
        return
      }

      if (cfg.warning > 0 && remainingMs <= cfg.warning * 1000 && !warningShownRef.current) {
        setIdleWarning(true)
        warningShownRef.current = true
      }
    }

    const ping = async () => {
      const now = Date.now()
      if (now - lastActivityRef.current > 60_000) return
      if (keepAliveBusyRef.current) return

      keepAliveBusyRef.current = true
      try {
        const resp = await authAPI.keepAlive()
        if (resp?.access_token && typeof resp.access_token === 'string') {
          updateToken(resp.access_token)
        }
        if (resp?.idle_timeout && Number.isFinite(resp.idle_timeout)) {
          idleConfigRef.current.timeout = Math.trunc(Number(resp.idle_timeout))
          localStorage.setItem('idle_timeout', String(idleConfigRef.current.timeout))
        }
        if (resp?.idle_warning && Number.isFinite(resp.idle_warning)) {
          idleConfigRef.current.warning = Math.trunc(Number(resp.idle_warning))
          localStorage.setItem('idle_warning', String(idleConfigRef.current.warning))
        }
      } catch {
        // ignore
      } finally {
        keepAliveBusyRef.current = false
      }
    }

    tick()
    const tickId = window.setInterval(tick, 1000)
    const pingId = window.setInterval(ping, 30_000)

    return () => {
      events.forEach((evt) => window.removeEventListener(evt, onActivity as any))
      window.clearInterval(tickId)
      window.clearInterval(pingId)
    }
  }, [token, mandantId, logout, updateToken])

  // Kein Token → Login
  if (!token) {
    return (
      <>
        <AppFavicon iconRef="app:system" />
        <Login onLogin={handleLogin} />
      </>
    )
  }

  // Token aber kein Mandant → Mandantenauswahl
  if (!mandantId) {
    return (
      <>
        <AppFavicon iconRef="app:system" />
        <MandantSelect onMandantSelected={handleMandantSelected} />
      </>
    )
  }

  // Token + Mandant → Dashboard mit neuem Layout
  return (
    <BrowserRouter>
      <ThemeProvider>
      <MenuProvider>
        <MenuFavicon />
        <AppLayout>
          <PdvmDialogModal
            open={idleWarningOpen}
            kind="confirm"
            title="Sitzung läuft ab"
            message={
              idleRemainingSec != null
                ? `Ihre Sitzung läuft in ${idleRemainingSec} Sekunden ab. Aktiv bleiben?`
                : 'Ihre Sitzung läuft bald ab. Aktiv bleiben?'
            }
            confirmLabel="Sitzung verlängern"
            cancelLabel="Abmelden"
            onConfirm={async () => {
              touchActivity()
              try {
                await authAPI.keepAlive()
              } catch {
                // ignore
              }
            }}
            onCancel={() => {
              setIdleWarning(false)
              logout()
            }}
          />
          <Routes>
            <Route path="/" element={<Welcome mandantId={mandantId} />} />
            <Route path="/menu-home" element={<MenuHome />} />
            <Route path="/dashboard" element={<Dashboard onLogout={logout} mandantId={mandantId} token={token} />} />
            <Route path="/table/:tableName" element={<TableView token={token} />} />
            <Route path="/view/:viewGuid" element={<PdvmViewPage />} />
            <Route path="/dialog/:dialogGuid" element={<PdvmDialogPage />} />
            <Route path="/design" element={<ThemeEditorPage />} />
            <Route path="/help" element={<HelpPage />} />
            <Route path="/help/review" element={<HelpReviewPage />} />
            <Route path="/help/:type/:uid" element={<HelpPage />} />
            <Route path="/mandant/new" element={<MandantCreate />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AppLayout>
      </MenuProvider>
      </ThemeProvider>
    </BrowserRouter>
  )
}

function App() {
  return (
    <AuthProvider>
      <AppContent />
    </AuthProvider>
  )
}

export default App
