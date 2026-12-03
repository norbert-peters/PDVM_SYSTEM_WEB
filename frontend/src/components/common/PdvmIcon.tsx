/**
 * PdvmIcon - zeigt ein Icon aus der Referenz (docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 9)
 *
 *   Glyph        inline <svg> aus den Knoten des Bundles, Farbe currentColor oder --icon-color-<schema>
 *   App-Icon     <img> mit dem erzeugten SVG; unter MINI_BELOW_PX ohne Schriftzug (Layout 'mini')
 *   individuell  <img> bzw. bei 'mono' CSS-Maske in currentColor / --icon-color-<schema>
 *
 * Solange Manifest/Bundle laden, bleibt der Platz leer (kein Springen). Eine unbekannte Referenz zeigt einen sichtbaren
 * Platzhalter mit dem Schluessel als Tooltip und wird einmal je Sitzung protokolliert.
 */
import React, { createElement } from 'react';
import { useIcons } from '../../contexts/IconContext';
import { iconFileUrl } from '../../api/icons';
import { lookupGlyph, parseIconRef, validColorKey } from '../../utils/iconRef';

export interface PdvmIconProps {
  icon: unknown;
  size?: number;
  /** Farbschema (Schluessel) fuer Glyphen und einfarbige individuelle Icons; ohne Angabe currentColor */
  color?: unknown;
  title?: string;
  className?: string;
}

const STROKE_WIDTH = 1.8;
const reportedMissing = new Set<string>();

function reportMissing(raw: string) {
  if (reportedMissing.has(raw)) return;
  reportedMissing.add(raw);
  console.warn(`Icon '${raw}' ist nicht im Katalog`);
}

export const PdvmIcon: React.FC<PdvmIconProps> = ({ icon, size = 16, color, title, className }) => {
  const { status, manifest, bundle, appIconUrl } = useIcons();
  const ref = parseIconRef(icon);
  if (!ref) return null;

  const colorKey = validColorKey(color);
  const classes = ['pdvm-icon', className].filter(Boolean).join(' ');
  const frame: React.CSSProperties = { width: size, height: size };
  if (colorKey) frame.color = `var(--icon-color-${colorKey})`;
  const a11y = title ? { role: 'img', 'aria-label': title } : { 'aria-hidden': true };

  if (status !== 'ready' || !bundle || !manifest) {
    return <span className={classes} style={frame} title={title} {...a11y} />;
  }

  if (ref.kind === 'glyph') {
    const glyph = ref.key ? lookupGlyph(bundle, ref.key) : null;
    if (glyph) {
      return (
        <span className={classes} style={frame} title={title} {...a11y}>
          <svg
            viewBox={glyph.v || '0 0 24 24'}
            fill="none"
            stroke="currentColor"
            strokeWidth={STROKE_WIDTH}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            {glyph.n.map(([tag, attrs], index) => createElement(tag, { key: index, ...attrs }))}
          </svg>
        </span>
      );
    }
  } else if (ref.kind === 'app') {
    const url = ref.key ? appIconUrl(ref.key, size < manifest.mini_below_px ? 'mini' : 'full') : null;
    if (url) {
      return (
        <span className={classes} style={frame} title={title} {...a11y}>
          <img src={url} alt="" width={size} height={size} draggable={false} />
        </span>
      );
    }
  } else {
    const custom = ref.key ? manifest.custom[ref.key] : null;
    if (custom) {
      const url = iconFileUrl(custom.hash);
      if (custom.mono) {
        const mask = `url("${url}")`;
        return (
          <span
            className={`${classes} pdvm-icon--mono`}
            style={{ ...frame, WebkitMaskImage: mask, maskImage: mask }}
            title={title}
            {...a11y}
          />
        );
      }
      return (
        <span className={classes} style={frame} title={title} {...a11y}>
          <img src={url} alt="" width={size} height={size} draggable={false} />
        </span>
      );
    }
  }

  reportMissing(ref.raw);
  return <span className={`${classes} pdvm-icon--missing`} style={frame} title={title || ref.raw} aria-hidden />;
};

export default PdvmIcon;
