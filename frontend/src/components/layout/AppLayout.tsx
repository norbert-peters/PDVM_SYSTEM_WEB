/**
 * AppLayout Component
 * Haupt-Layout-Container mit Header, Sidebar und Content
 */
import React, { useState, useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { accessAPI } from '../../api/client';
import { Header } from './Header';
import { StichtagsBar } from './StichtagsBar';
import { Sidebar } from './Sidebar';
import { HorizontalNav } from './HorizontalNav';
import { useMenu } from '../../contexts/MenuContext';
import { useIcons } from '../../contexts/IconContext';
import { HorizontalMenu } from '../menu/HorizontalMenu';
import { VerticalMenu } from '../menu/VerticalMenu';
import { executeMenuCommand } from '../../utils/menuHandlers';
import { restoreLastNavigation } from '../../utils/menuHandlers';
import type { MenuItem } from '../../api/menu';

interface AppLayoutProps {
  children: React.ReactNode;
}

function toDisplayHeading(rawAppName: string | null): string {
  const raw = String(rawAppName || '').trim();
  if (!raw) return 'H O M E';

  const manualMap: Record<string, string> = {
    ADMINISTRATION: 'Administration',
    PERSONALWESEN: 'Personalwesen',
  };

  const upper = raw.toUpperCase();
  if (manualMap[upper]) return manualMap[upper];

  // Generischer Fallback: technische Trenner auflösen und je Wort kapitalisieren.
  return raw
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .split(' ')
    .map((part) => {
      const p = part.trim();
      if (!p) return p;
      return p.charAt(0).toUpperCase() + p.slice(1).toLowerCase();
    })
    .join(' ');
}

export const AppLayout: React.FC<AppLayoutProps> = ({ children }) => {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [infoMessage, setInfoMessage] = useState<string | null>(null);
  const navigate = useNavigate();
  const location = useLocation();
  const isDialogRoute = location.pathname.startsWith('/dialog/');
  const isViewRoute = location.pathname.startsWith('/view/');
  const menu = useMenu();
  const appHeading = toDisplayHeading(menu.currentApp);
  const { bundle: iconBundle } = useIcons();
  // App-Icon mit dem Namen der Anwendung (Kleinbuchstaben), nur wenn es im Katalog existiert
  const appIconKey = String(menu.currentApp ?? '').trim().toLowerCase();
  const appIconRef = appIconKey && iconBundle?.apps[appIconKey] ? `app:${appIconKey}` : undefined;
  // Anwendungshilfe (Regel 1.27): UID der Anwendung aus dem Zugriffssnapshot der Sitzung
  const accessQuery = useQuery({ queryKey: ['access', 'me'], queryFn: () => accessAPI.me(), staleTime: 5 * 60_000 });
  const appUid = appIconKey ? accessQuery.data?.app_uids?.[appIconKey] : undefined;
  const appHelpTarget = appUid ? { type: 'app' as const, uid: appUid } : undefined;
  
  // Lade Startmenü nach Mount
  useEffect(() => {
    if (menu.currentMenu || menu.loading) return

    ;(async () => {
      const restored = await restoreLastNavigation({
        setCurrentMenu: menu.setCurrentMenu,
        setCurrentApp: menu.setCurrentApp,
        navigate,
        showError: (msg) => menu.setError(msg),
      })

      if (!restored) {
        await menu.loadStart()
      } else {
        setInfoMessage('Letzte Sitzung wiederhergestellt.')
      }
    })()
  }, []);

  // Info-Toast automatisch ausblenden
  useEffect(() => {
    if (!infoMessage) return
    const t = window.setTimeout(() => setInfoMessage(null), 6000)
    return () => window.clearTimeout(t)
  }, [infoMessage])

  // Wenn sich die Route ändert, alten Fehler-Toast zurücksetzen
  useEffect(() => {
    if (menu.error) {
      menu.setError(null);
    }
  }, [location.pathname]);

  useEffect(() => {
    document.title = `PDVM System - ${appHeading}`;
  }, [appHeading]);
  
  // Menu Handler Context
  const handleMenuClick = async (item: MenuItem) => {
    // Nächste Aktion -> Fehlermeldung ausblenden
    if (menu.error) {
      menu.setError(null);
    }

    await executeMenuCommand(item, {
      setCurrentMenu: menu.setCurrentMenu,
      setCurrentApp: menu.setCurrentApp,
      navigate,
      showError: (msg) => menu.setError(msg),
    });
  };
  
  // DEBUG: Log menu state
  console.log('🔍 AppLayout - Menu State:', {
    hasMenu: !!menu.currentMenu,
    hasVERTIKAL: !!menu.currentMenu?.VERTIKAL,
    vertikalKeys: menu.currentMenu?.VERTIKAL ? Object.keys(menu.currentMenu.VERTIKAL).length : 0,
    currentApp: menu.currentApp
  });

  return (
    <div className="app-layout">
      <Header />

      {/* Stichtagsbar als eigene Layout-Zeile unter dem Header */}
      <div className="stichtags-row">
        <StichtagsBar heading={appHeading} headingIcon={appIconRef} helpTarget={appHelpTarget} />
      </div>
      
      {/* Horizontales Menü (GRUND) */}
      {menu.currentMenu && (
        <HorizontalMenu
          grundMenu={menu.currentMenu.GRUND || {}}
          onMenuClick={handleMenuClick}
        />
      )}
      
      <div className="main-container">
        {/* Vertikales Menü (Sidebar) */}
        {menu.currentMenu && menu.currentMenu.VERTIKAL && Object.keys(menu.currentMenu.VERTIKAL).length > 0 && (
          <VerticalMenu
            vertikalMenu={menu.currentMenu.VERTIKAL}
            onMenuClick={handleMenuClick}
          />
        )}
        
        {/* Fallback: Standard-Sidebar wenn kein Menü geladen */}
        {!menu.currentMenu && (
          <Sidebar
            collapsed={sidebarCollapsed}
            open={sidebarOpen}
            onToggle={() => setSidebarCollapsed(!sidebarCollapsed)}
            onOpenChange={setSidebarOpen}
          />
        )}
        
        <div className="main-content">
          {/* Alte HorizontalNav nur wenn kein Menü */}
          {!menu.currentMenu && <HorizontalNav />}
          
          <div
            className={`content-wrapper ${isDialogRoute ? 'content-wrapper--no-scroll' : isViewRoute ? 'content-wrapper--no-scroll-view' : ''}`}
          >
            {/* Info-Anzeige */}
            {infoMessage ? (
              <div className="menu-info">
                <button
                  type="button"
                  className="menu-info-close"
                  aria-label="Info schließen"
                  onClick={() => setInfoMessage(null)}
                >
                  ×
                </button>
                {infoMessage}
              </div>
            ) : null}

            {/* Fehler-Anzeige */}
            {menu.error && (
              <div className="menu-error">
                <button
                  type="button"
                  className="menu-error-close"
                  aria-label="Fehlermeldung schließen"
                  onClick={() => menu.setError(null)}
                >
                  ×
                </button>
                <strong>Fehler:</strong> {menu.error}
              </div>
            )}
            
            {/* Content */}
            {children}
          </div>
        </div>
      </div>
    </div>
  );
};
