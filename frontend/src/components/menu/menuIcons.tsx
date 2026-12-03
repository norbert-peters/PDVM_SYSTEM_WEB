import type { ReactNode } from 'react'
import { PdvmIcon } from '../common/PdvmIcon'

/** Icon eines Menueeintrags; `value` ist eine Icon-Referenz (siehe utils/iconRef.ts), `color` ein Farbschema (`icon_color`). */
export function renderMenuIcon(value: any, size = 16, color?: unknown): ReactNode {
  if (!String(value || '').trim()) return null
  return <PdvmIcon icon={value} size={size} color={color} className="menu-icon" />
}
