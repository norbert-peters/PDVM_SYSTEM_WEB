/**
 * IconContext - Manifest, Bundle und Icon-Modus (ARCHITECTURE_RULES 1.25, docs/specs/PDVM_ICONS_SPEC_V1.md)
 *
 * Laedt Manifest (kurz revalidiert) und Bundle (inhaltsadressiert) ohne Token, auch vor der Anmeldung (Login-Logo,
 * Favicon). Der wirksame Modus (hell/dunkel) ist ICON_MODE, bei 'auto' der aktuelle Theme-Modus (data-theme auf :root).
 * Die Glyphfarben der Farbschemen stehen als CSS-Variablen --icon-color-<schema> auf :root; ein Moduswechsel aendert nur diese
 * Variablen und die gewaehlte App-Icon-Variante, kein Neuladen.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { iconsAPI, type IconBundle, type IconLayout, type IconManifest, type IconMode, type IconModePreference } from '../api/icons';
import { layoutApi } from '../api/layout';

const ICON_MODE_KEY = 'pdvm_icon_mode';
const MANIFEST_STALE_MS = 5 * 60 * 1000;

export type IconStatus = 'loading' | 'ready' | 'error';

export interface IconContextValue {
  status: IconStatus;
  manifest: IconManifest | null;
  bundle: IconBundle | null;
  /** Wirksamer Modus (aus ICON_MODE bzw. Theme) */
  mode: IconMode;
  iconMode: IconModePreference;
  /** Benutzerwahl speichern (Server und lokal) */
  setIconMode: (mode: IconModePreference) => void;
  /** Wert vom Server uebernehmen (beim Laden des Themes), ohne zu speichern */
  syncIconMode: (mode: IconModePreference | undefined) => void;
  /** data:-URL eines App-Icons (je Schluessel, Modus, Layout einmal gebildet) */
  appIconUrl: (key: string, layout: IconLayout) => string | null;
}

const IconContext = createContext<IconContextValue | undefined>(undefined);

function isPreference(value: unknown): value is IconModePreference {
  return value === 'auto' || value === 'light' || value === 'dark';
}

function readStoredIconMode(): IconModePreference {
  try {
    const stored = localStorage.getItem(ICON_MODE_KEY);
    return isPreference(stored) ? stored : 'auto';
  } catch {
    return 'auto';
  }
}

function currentThemeMode(): IconMode {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

export function IconProvider({ children }: { children: ReactNode }) {
  const [iconMode, setIconModeState] = useState<IconModePreference>(readStoredIconMode);
  const [themeMode, setThemeMode] = useState<IconMode>(currentThemeMode);

  // Der Theme-Modus wird von ThemeContext/applyStoredThemeMode auf :root gesetzt; hier nur beobachten
  useEffect(() => {
    const root = document.documentElement;
    const observer = new MutationObserver(() => setThemeMode(currentThemeMode()));
    observer.observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    setThemeMode(currentThemeMode());
    return () => observer.disconnect();
  }, []);

  const manifestQuery = useQuery({
    queryKey: ['icons', 'manifest'],
    queryFn: iconsAPI.getManifest,
    staleTime: MANIFEST_STALE_MS,
    refetchOnWindowFocus: true,
  });
  const manifest = manifestQuery.data ?? null;

  const bundleQuery = useQuery({
    queryKey: ['icons', 'bundle', manifest?.bundle],
    queryFn: () => iconsAPI.getBundle(manifest!.bundle),
    enabled: !!manifest,
    staleTime: Infinity,
    gcTime: Infinity,
    placeholderData: (previous) => previous, // beim Aktualisieren die alten Icons stehen lassen
  });
  const bundle = bundleQuery.data ?? null;

  const mode: IconMode = iconMode === 'auto' ? themeMode : iconMode;

  // Glyphfarben der Schemen als CSS-Variablen; Werte kommen aus den Daten, nicht aus dem Code
  const appliedRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    const root = document.documentElement;
    const next = new Set<string>();
    Object.entries(manifest?.schemes ?? {}).forEach(([key, scheme]) => {
      const color = scheme.glyph[mode];
      if (!color) return;
      const name = `--icon-color-${key}`;
      root.style.setProperty(name, color);
      next.add(name);
    });
    appliedRef.current.forEach((name) => {
      if (!next.has(name)) root.style.removeProperty(name);
    });
    appliedRef.current = next;
  }, [manifest, mode]);
  useEffect(() => () => {
    appliedRef.current.forEach((name) => document.documentElement.style.removeProperty(name));
    appliedRef.current = new Set();
  }, []);

  const urlCache = useRef<{ bundle: IconBundle | null; urls: Map<string, string> }>({ bundle: null, urls: new Map() });
  const appIconUrl = useCallback((key: string, layout: IconLayout): string | null => {
    const svg = bundle?.apps[key]?.[mode]?.[layout];
    if (!svg) return null;
    if (urlCache.current.bundle !== bundle) urlCache.current = { bundle, urls: new Map() };
    const cacheKey = `${key}|${mode}|${layout}`;
    let url = urlCache.current.urls.get(cacheKey);
    if (!url) {
      url = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
      urlCache.current.urls.set(cacheKey, url);
    }
    return url;
  }, [bundle, mode]);

  const storeIconMode = useCallback((value: IconModePreference) => {
    setIconModeState(value);
    try {
      localStorage.setItem(ICON_MODE_KEY, value);
    } catch {
      // Cache ist optional
    }
  }, []);

  const setIconMode = useCallback((value: IconModePreference) => {
    storeIconMode(value);
    void layoutApi.saveIconPreference(value).catch((err) => console.warn('Icon-Praeferenz nicht gespeichert', err));
  }, [storeIconMode]);

  const syncIconMode = useCallback((value: IconModePreference | undefined) => {
    if (isPreference(value)) storeIconMode(value);
  }, [storeIconMode]);

  const status: IconStatus = bundle ? 'ready' : manifestQuery.isError || bundleQuery.isError ? 'error' : 'loading';

  const value = useMemo<IconContextValue>(
    () => ({ status, manifest, bundle, mode, iconMode, setIconMode, syncIconMode, appIconUrl }),
    [status, manifest, bundle, mode, iconMode, setIconMode, syncIconMode, appIconUrl]
  );

  return <IconContext.Provider value={value}>{children}</IconContext.Provider>;
}

export function useIcons(): IconContextValue {
  const context = useContext(IconContext);
  if (context === undefined) {
    throw new Error('useIcons must be used within an IconProvider');
  }
  return context;
}
