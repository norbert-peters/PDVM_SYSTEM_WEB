/**
 * Icons API (ARCHITECTURE_RULES 1.25, docs/specs/PDVM_ICONS_SPEC_V1.md)
 *
 * Manifest und Bundle sind oeffentlich lesbar (auch vor der Anmeldung). Das Manifest wird vom Browser per ETag
 * revalidiert (Cache-Control: no-cache), das Bundle ist inhaltsadressiert und unveraenderlich gecacht.
 */
import { apiClient } from './client';

export type IconMode = 'light' | 'dark';
export type IconModePreference = 'auto' | IconMode;
export type IconLayout = 'full' | 'mini';

export interface IconManifest {
  version: string;
  bundle: string;
  mini_below_px: number;
  schemes: Record<string, {
    glyph: { light: string | null; dark: string | null };
    /** App-Farben (Hintergrund/Akzent) je Modus, fuer die Farbauswahl von App-Icons */
    swatch: Record<IconMode, { hell: string | null; dunkel: string | null }>;
  }>;
  apps: Record<string, { letter: string; scheme: string; hash: string }>;
  custom: Record<string, { hash: string; format: 'svg' | 'png'; mono: boolean; width: number | null; height: number | null }>;
}

export type GlyphNode = [string, Record<string, string>];

export interface IconBundle {
  glyphs: Record<string, { n: GlyphNode[]; v?: string }>;
  aliases: Record<string, string>;
  apps: Record<string, Record<IconMode, Record<IconLayout, string>>>;
}

export interface IconCatalogEntry {
  kind: 'glyph' | 'app' | 'custom' | 'scheme';
  key: string;
  /** Referenz fuer das Feld `icon` (glyph:Name, app:key, sys:key); leer bei Farbschemen */
  ref: string;
  /** Nur Farbschemen: Schluessel fuer `icon_color` */
  color?: string;
  aliases: string[];
  category: string;
  label: string;
  tags: string[];
}

export interface IconCatalog {
  version: string;
  language: string;
  categories: Array<{ key: string; label: string }>;
  icons: IconCatalogEntry[];
}

export const iconsAPI = {
  getManifest: async (): Promise<IconManifest> => (await apiClient.get('/icons/manifest')).data,

  getBundle: async (hash: string): Promise<IconBundle> => (await apiClient.get(`/icons/bundle/${hash}.json`)).data,

  /** Picker-Daten (angemeldet): Bezeichnungen und Tags in der Sprache; der Browser revalidiert per ETag */
  getCatalog: async (language?: string): Promise<IconCatalog> =>
    (await apiClient.get('/icons/catalog', { params: language ? { language } : {} })).data,
};

/** URL einer hochgeladenen Icon-Datei (<img src>, CSS-Maske); inhaltsadressiert, daher unveraenderlich gecacht */
export function iconFileUrl(hash: string): string {
  const base = String(apiClient.defaults.baseURL || '/api').replace(/\/+$/, '');
  return `${base}/icons/file/${hash}`;
}
