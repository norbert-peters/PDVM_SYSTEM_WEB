/**
 * PdvmTabLabel - Beschriftung eines Tabs mit optionalem Icon (docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 10)
 *
 * `icon` ist eine Icon-Referenz (`ICON` des Tab-Elements in Dialog/Frame), `iconColor` ein Farbschema fuer Glyphen.
 */
import { PdvmIcon } from './PdvmIcon'

export function PdvmTabLabel({ head, icon, iconColor }: { head: string; icon?: unknown; iconColor?: unknown }) {
  if (!String(icon ?? '').trim()) return <>{head}</>
  return (
    <span className="pdvm-tabs__label">
      <PdvmIcon icon={icon} color={iconColor} size={16} />
      {head}
    </span>
  )
}

export default PdvmTabLabel
