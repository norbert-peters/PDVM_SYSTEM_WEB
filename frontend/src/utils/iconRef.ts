/**
 * Icon-Referenzen (docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 3)
 *
 *   Home / file-text   Lucide-Glyph (Altwerte der Menuedaten, auch in kebab-case)
 *   glyph:Home         Lucide-Glyph, ausdruecklich
 *   app:system         App-Icon
 *   sys:kassenlogo     individuelles Icon
 */
import type { IconBundle } from '../api/icons';

export type IconKind = 'glyph' | 'app' | 'custom';

export interface IconRef {
  kind: IconKind;
  key: string;
  raw: string;
}

const KEY_PATTERN = /^[A-Za-z][A-Za-z0-9_-]{0,63}$/;
const COLOR_KEY_PATTERN = /^[a-z0-9_]+$/;
const PREFIXES: Record<string, IconKind> = { glyph: 'glyph', app: 'app', sys: 'custom' };

/** Alte Schreibweisen ('file-text', 'file_text') auf den Lucide-Namen ('FileText') abbilden */
export function normalizeIconName(value: string): string {
  const raw = String(value || '').trim();
  if (!raw) return '';
  if (/^[A-Za-z][A-Za-z0-9]*$/.test(raw)) return raw;

  return raw
    .split(/[^A-Za-z0-9]+/)
    .filter(Boolean)
    .map((part) => part.slice(0, 1).toUpperCase() + part.slice(1).toLowerCase())
    .join('');
}

export function parseIconRef(value: unknown): IconRef | null {
  const raw = String(value ?? '').trim();
  if (!raw) return null;

  const colon = raw.indexOf(':');
  const prefix = colon > 0 ? raw.slice(0, colon).toLowerCase() : '';
  if (prefix in PREFIXES) {
    const key = raw.slice(colon + 1).trim();
    return { kind: PREFIXES[prefix], key: KEY_PATTERN.test(key) ? key : '', raw };
  }
  const key = normalizeIconName(raw);
  return { kind: 'glyph', key: KEY_PATTERN.test(key) ? key : '', raw };
}

/** Farbschema-Schluessel fuer `--icon-color-<key>`; ungueltige Werte werden ignoriert */
export function validColorKey(value: unknown): string | null {
  const key = String(value ?? '').trim();
  return COLOR_KEY_PATTERN.test(key) ? key : null;
}

export function lookupGlyph(bundle: IconBundle, key: string) {
  return bundle.glyphs[key] ?? bundle.glyphs[bundle.aliases[key]] ?? null;
}
