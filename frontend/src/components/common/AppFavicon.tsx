/**
 * AppFavicon - setzt das Favicon auf das Mini-App-Icon (docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 9)
 *
 * `iconRef` ist die Referenz der aktiven Anwendung (ROOT.ICON des Menues). Fehlt sie, gilt das App-Icon mit dem Namen der
 * Anwendung (`appName` in Kleinbuchstaben); ohne beides `app:system`.
 *
 * Neben dem SVG (`sizes="any"`) werden PNG-Fassungen mit festen Groessen angeboten: Edge (Seitenleiste, vertikale Tabs) nutzt
 * das SVG mit seiner Eigengroesse nicht verlaesslich und waehlt sonst eine zu kleine Darstellung.
 */
import { useEffect } from 'react';
import { useIcons } from '../../contexts/IconContext';
import { parseIconRef } from '../../utils/iconRef';

const FALLBACK_APP = 'system';
const PNG_SIZES = [32, 64];
const LINK_MARK = 'data-pdvm-favicon';

function renderPng(svgUrl: string, size: number): Promise<string | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = size;
        const ctx = canvas.getContext('2d');
        if (!ctx) return resolve(null);
        ctx.drawImage(img, 0, 0, size, size);
        resolve(canvas.toDataURL('image/png'));
      } catch {
        resolve(null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = svgUrl;
  });
}

function setLinks(svgUrl: string, pngs: Array<{ size: number; url: string }>) {
  document.head.querySelectorAll(`link[${LINK_MARK}]`).forEach((el) => el.remove());
  document.head.querySelectorAll('link[rel="icon"]').forEach((el) => el.remove());
  const add = (type: string, sizes: string, href: string) => {
    const link = document.createElement('link');
    link.rel = 'icon';
    link.type = type;
    link.setAttribute('sizes', sizes);
    link.setAttribute(LINK_MARK, '1');
    link.href = href;
    document.head.appendChild(link);
  };
  pngs.forEach(({ size, url }) => add('image/png', `${size}x${size}`, url));
  add('image/svg+xml', 'any', svgUrl);
}

export function AppFavicon({ iconRef, appName }: { iconRef?: unknown; appName?: string | null }) {
  const { appIconUrl } = useIcons();

  useEffect(() => {
    const ref = parseIconRef(iconRef);
    const candidates = [ref?.kind === 'app' ? ref.key : '', String(appName ?? '').trim().toLowerCase(), FALLBACK_APP];
    let url: string | null = null;
    for (const key of candidates) {
      if (key && (url = appIconUrl(key, 'mini'))) break;
    }
    if (!url) return;

    const svgUrl = url;
    let cancelled = false;
    setLinks(svgUrl, []);
    void Promise.all(PNG_SIZES.map(async (size) => ({ size, url: await renderPng(svgUrl, size) }))).then((rendered) => {
      const pngs = rendered.filter((p): p is { size: number; url: string } => !!p.url);
      if (!cancelled && pngs.length) setLinks(svgUrl, pngs);
    });
    return () => {
      cancelled = true;
    };
  }, [iconRef, appName, appIconUrl]);

  return null;
}

export default AppFavicon;
