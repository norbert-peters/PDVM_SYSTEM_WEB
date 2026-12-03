/**
 * Icon-Katalog fuer Picker und Farbauswahl (angemeldet; docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 11).
 * Der Katalog wird erst geladen, wenn ein Control ihn braucht (Picker geoeffnet, Farbauswahl sichtbar), nicht beim Start.
 */
import { useQuery } from '@tanstack/react-query'
import { iconsAPI } from '../api/icons'
import { useIcons } from '../contexts/IconContext'
import { preferredLanguage } from '../i18n/uiLanguage'

const CATALOG_STALE_MS = 5 * 60 * 1000

export function useIconCatalog(enabled = true) {
  const { manifest } = useIcons()
  const language = preferredLanguage()
  return useQuery({
    queryKey: ['icons', 'catalog', language ?? '', manifest?.version ?? ''],
    queryFn: () => iconsAPI.getCatalog(language),
    enabled,
    staleTime: CATALOG_STALE_MS,
  })
}
