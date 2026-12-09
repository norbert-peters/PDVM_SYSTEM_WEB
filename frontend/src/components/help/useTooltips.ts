import { useQuery } from '@tanstack/react-query'
import { helpAPI, type TooltipTarget } from '../../api/client'
import { helpLanguage } from './PdvmHelpModal'

const EMPTY: Record<string, string> = {}
const MAX_TARGETS = 200

/** Schluessel eines Tooltips in der Antwort von `helpAPI.tooltips` */
export function tooltipKey(type: string, uid: string): string {
  return `${type}:${String(uid).toLowerCase()}`
}

/**
 * Tooltips fuer Ziele, die kein Laufzeitpaket mitliefert (Aktionen in Dialogen; Regel 1.27). Menues und Frames bringen
 * ihre Tooltips selbst mit. Der Abruf ist gebuendelt, nur bei Bedarf und fuenf Minuten gueltig.
 */
export function useTooltips(targets: TooltipTarget[]): Record<string, string> {
  const language = helpLanguage()
  const unique = Array.from(new Map(targets.map((t) => [tooltipKey(t.type, t.uid), { ...t, uid: t.uid.toLowerCase() }])).values()).slice(0, MAX_TARGETS)
  const query = useQuery({
    queryKey: ['help-tooltips', language, unique.map((t) => `${tooltipKey(t.type, t.uid)}:${t.context ?? ''}`).sort()],
    queryFn: () => helpAPI.tooltips(unique, language),
    enabled: unique.length > 0,
    staleTime: 5 * 60 * 1000,
  })
  return query.data ?? EMPTY
}
