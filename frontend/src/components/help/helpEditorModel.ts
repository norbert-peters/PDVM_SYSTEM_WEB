/**
 * Datenmodell des Hilfe-Blockeditors (Regel 1.27): Blöcke gleicher `ID` stehen in einer Zeile nebeneinander (je Sprache ein Text).
 * Typ, Absatzart, Bild und Breite gelten für die ganze Zeile, die Texte je Sprache.
 */
import type { HelpBlock } from '../../api/client'

export type BlockType = HelpBlock['TYPE']
export type Variant = 'normal' | 'lead' | 'small'

export interface RowFields {
  TEXT?: string
  TITLE?: string
  ITEMS?: string[]
  ALT?: string
  CAPTION?: string
}

export interface EditorRow {
  id: string
  type: BlockType
  variant?: Variant
  width?: number
  ref?: string
  texts: Record<string, RowFields | undefined>
}

export const BLOCK_TYPES: BlockType[] = ['h1', 'h2', 'h3', 'p', 'note', 'important', 'warning', 'tip', 'ul', 'ol', 'image', 'code', 'divider']
export const CALLOUTS: BlockType[] = ['note', 'important', 'warning', 'tip']
export const WIDTHS = [25, 50, 75, 100]

const ID_RE = /^[a-z][a-z0-9]{0,11}$/

export function newId(rows: EditorRow[]): string {
  const used = new Set(rows.map((r) => r.id))
  for (let n = rows.length + 1; ; n++) {
    const id = `b${n}`
    if (!used.has(id)) return id
  }
}

function fieldsOf(block: HelpBlock): RowFields {
  const out: RowFields = {}
  if (block.TEXT !== undefined) out.TEXT = block.TEXT
  if (block.TITLE !== undefined) out.TITLE = block.TITLE
  if (block.ITEMS !== undefined) out.ITEMS = [...block.ITEMS]
  if (block.ALT !== undefined) out.ALT = block.ALT
  if (block.CAPTION !== undefined) out.CAPTION = block.CAPTION
  return out
}

/** Führt die Blocklisten aller Sprachen zu Zeilen zusammen; die Reihenfolge der ersten Sprache bestimmt die Zeilenfolge. */
export function rowsFromBlocks(perLanguage: Record<string, HelpBlock[]>, languages: string[]): EditorRow[] {
  const rows: EditorRow[] = []
  for (const lang of languages) {
    for (const block of perLanguage[lang] ?? []) {
      let row = rows.find((r) => r.id === block.ID && r.type === block.TYPE && r.texts[lang] === undefined)
      if (!row) {
        const id = rows.some((r) => r.id === block.ID) || !ID_RE.test(block.ID) ? newId(rows) : block.ID
        row = { id, type: block.TYPE, variant: block.VARIANT, width: block.WIDTH, ref: block.REF, texts: {} }
        rows.push(row)
      }
      row.texts[lang] = fieldsOf(block)
    }
  }
  return rows
}

function trimmed(value: string | undefined): string {
  return String(value ?? '').trim()
}

/** Hat die Zeile in dieser Sprache genug Inhalt, um als Block gespeichert zu werden? */
export function isFilled(row: EditorRow, lang: string): boolean {
  const fields = row.texts[lang]
  if (!fields) return false
  switch (row.type) {
    case 'divider':
      return true
    case 'ul':
    case 'ol':
      return (fields.ITEMS ?? []).some((item) => trimmed(item))
    case 'image':
      return !!row.ref && !!trimmed(fields.ALT)
    default:
      return !!trimmed(fields.TEXT)
  }
}

export function blockFor(row: EditorRow, lang: string): HelpBlock | null {
  if (!isFilled(row, lang)) return null
  const fields = row.texts[lang] ?? {}
  const block: HelpBlock = { ID: row.id, TYPE: row.type }
  switch (row.type) {
    case 'divider':
      break
    case 'ul':
    case 'ol':
      block.ITEMS = (fields.ITEMS ?? []).map(trimmed).filter(Boolean)
      break
    case 'image':
      block.REF = row.ref
      block.ALT = trimmed(fields.ALT)
      if (trimmed(fields.CAPTION)) block.CAPTION = trimmed(fields.CAPTION)
      if (row.width && row.width !== 100) block.WIDTH = row.width
      break
    default:
      block.TEXT = trimmed(fields.TEXT)
      if (row.type === 'p' && row.variant && row.variant !== 'normal') block.VARIANT = row.variant
      if (CALLOUTS.includes(row.type) && trimmed(fields.TITLE)) block.TITLE = trimmed(fields.TITLE)
  }
  return block
}

export function blocksFor(rows: EditorRow[], lang: string): HelpBlock[] {
  return rows.map((row) => blockFor(row, lang)).filter((b): b is HelpBlock => b !== null)
}

/** Typwechsel: Text und Listeneinträge werden, soweit sinnvoll, mitgenommen. */
export function changeType(row: EditorRow, type: BlockType): EditorRow {
  const texts: EditorRow['texts'] = {}
  const isList = (t: BlockType) => t === 'ul' || t === 'ol'
  for (const [lang, fields] of Object.entries(row.texts)) {
    if (!fields) continue
    const next: RowFields = { ...fields }
    if (isList(type) && !isList(row.type)) next.ITEMS = trimmed(fields.TEXT) ? trimmed(fields.TEXT).split(/\r?\n/) : ['']
    if (!isList(type) && isList(row.type)) next.TEXT = (fields.ITEMS ?? []).map(trimmed).filter(Boolean).join(' ')
    texts[lang] = next
  }
  return { ...row, type, texts }
}

/** Legt in allen übrigen Sprachen leere Texte für die Zeilen an, die dort noch fehlen („Struktur übernehmen“). */
export function copyStructure(rows: EditorRow[], from: string, languages: string[]): EditorRow[] {
  return rows.map((row) => {
    if (row.texts[from] === undefined) return row
    const texts = { ...row.texts }
    for (const lang of languages) {
      if (lang !== from && texts[lang] === undefined) texts[lang] = row.type === 'ul' || row.type === 'ol' ? { ITEMS: [''] } : {}
    }
    return { ...row, texts }
  })
}

export function emptyRow(rows: EditorRow[], type: BlockType, languages: string[]): EditorRow {
  const texts: EditorRow['texts'] = {}
  for (const lang of languages) texts[lang] = type === 'ul' || type === 'ol' ? { ITEMS: [''] } : {}
  return { id: newId(rows), type, texts, ...(type === 'image' ? { width: 100 } : {}) }
}

export function duplicateRow(rows: EditorRow[], index: number): EditorRow {
  const copy = JSON.parse(JSON.stringify(rows[index])) as EditorRow
  copy.id = newId(rows)
  return copy
}

export function compile(rows: EditorRow[], titles: Record<string, string>, lang: string): { title: string; blocks: HelpBlock[] } {
  return { title: trimmed(titles[lang]), blocks: blocksFor(rows, lang) }
}

export function isEmptyContent(content: { title: string; blocks: HelpBlock[] }): boolean {
  return !content.title && content.blocks.length === 0
}
