import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  helpAPI,
  type HelpResolved,
  type HelpScope,
  type HelpTargetType,
  type HelpToc,
  type HelpTocNode,
} from '../../api/client'
import { uiText } from '../../i18n/uiTexts'
import { PdvmHelpModal, helpLanguage } from './PdvmHelpModal'
import { PdvmHelpRenderer } from './PdvmHelpRenderer'
import './help.css'

const SEARCH_MIN_CHARS = 2

function nodeKey(node: HelpTocNode, path: string): string {
  return node.type && node.uid ? `${node.type}:${node.uid}` : `${path}/${node.title}`
}

/** Pfad (Schluessel der Vorfahren) zum Knoten mit Typ und UID; leer, wenn es ihn nicht gibt */
function findPath(nodes: HelpTocNode[], type: string, uid: string, prefix = ''): string[] | null {
  for (const node of nodes) {
    const key = nodeKey(node, prefix)
    if (node.type === type && node.uid === uid) return [key]
    const below = findPath(node.children, type, uid, key)
    if (below) return [key, ...below]
  }
  return null
}

function findNode(nodes: HelpTocNode[], type: string, uid: string): HelpTocNode | null {
  for (const node of nodes) {
    if (node.type === type && node.uid === uid) return node
    const below = findNode(node.children, type, uid)
    if (below) return below
  }
  return null
}

function flatten(node: HelpTocNode): HelpTocNode[] {
  return [node, ...node.children.flatMap(flatten)].filter((n) => !!n.type && !!n.uid)
}

function chapterOptions(nodes: HelpTocNode[], depth = 0): Array<{ uid: string; label: string }> {
  return nodes.flatMap((n) => [{ uid: n.uid ?? '', label: `${'\u00a0\u00a0'.repeat(depth)}${n.title}` }, ...chapterOptions(n.children, depth + 1)])
}

function errorText(error: any): string {
  const detail = error?.response?.data?.detail
  return typeof detail === 'string' ? detail : error?.message || uiText('help.edit.failed')
}

function TocTree(props: {
  nodes: HelpTocNode[]
  current: { type?: string; uid?: string }
  open: Set<string>
  onToggle: (key: string) => void
  onSelect: (node: HelpTocNode) => void
  prefix?: string
}) {
  const { nodes, current, open, onToggle, onSelect, prefix = '' } = props
  return (
    <ul className="pdvm-help-page__tree">
      {nodes.map((node) => {
        const key = nodeKey(node, prefix)
        const selected = !!node.type && node.type === current.type && node.uid === current.uid
        const expanded = open.has(key)
        return (
          <li key={key}>
            <div className={`pdvm-help-page__node${selected ? ' pdvm-help-page__node--active' : ''}`}>
              {node.children.length ? (
                <button type="button" className="pdvm-help-page__toggle" aria-expanded={expanded} onClick={() => onToggle(key)}>
                  {expanded ? '▾' : '▸'}
                </button>
              ) : (
                <span className="pdvm-help-page__toggle" />
              )}
              {node.type ? (
                <button type="button" className="pdvm-help-page__link" onClick={() => onSelect(node)}>
                  {node.title}
                </button>
              ) : (
                <button type="button" className="pdvm-help-page__link pdvm-help-page__link--group" onClick={() => onToggle(key)}>
                  {node.title}
                </button>
              )}
              {node.draft ? <span className="pdvm-help__draftBadge">{uiText('help.draft')}</span> : null}
            </div>
            {expanded && node.children.length ? <TocTree {...props} nodes={node.children} prefix={key} /> : null}
          </li>
        )
      })}
    </ul>
  )
}

function ChapterForm(props: { toc: HelpToc; chapter: HelpTocNode | null; onDone: () => void }) {
  const { toc, chapter, onDone } = props
  const queryClient = useQueryClient()
  const editing = !!chapter
  const scopes: HelpScope[] = (['system', 'mandant'] as HelpScope[]).filter((s) => toc.can_edit[s])
  const [scope, setScope] = useState<HelpScope>(scopes[0] ?? 'system')
  const [title, setTitle] = useState('')
  const [parent, setParent] = useState('')
  const [sort, setSort] = useState('100')
  const [app, setApp] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const options = chapterOptions(toc.sections.find((s) => s.key === 'general')?.nodes ?? []).filter((o) => o.uid !== chapter?.uid)

  const editQuery = useQuery({
    queryKey: ['help-edit', 'chapter', chapter?.uid],
    queryFn: () => helpAPI.edit('chapter', chapter!.uid!),
    enabled: editing,
    staleTime: 0,
  })
  useEffect(() => {
    const data = editQuery.data
    if (!data) return
    const own: HelpScope = data.system.exists ? 'system' : 'mandant'
    const root = data[own].root
    setScope(own)
    setParent(String(root.PARENT ?? ''))
    setSort(String(root.SORT ?? '100'))
    setApp(String(root.APP ?? ''))
  }, [editQuery.data])

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      const root = { PARENT: parent, SORT: Number(sort) || 0, APP: app.trim().toLowerCase() }
      if (editing) {
        await helpAPI.save(scope, 'chapter', chapter!.uid!, {}, root)
      } else {
        const uid = crypto.randomUUID()
        const mode = scope === 'mandant' ? ({ mode: 'replace' } as const) : {}
        await helpAPI.save(scope, 'chapter', uid, { 'DE-DE': { title: title.trim(), blocks: [], ...mode } }, root)
      }
      await queryClient.invalidateQueries({ queryKey: ['help-toc'] })
      onDone()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="pdvm-help-page__form pdvm-help-editor">
      <h3>{uiText(editing ? 'help.page.editChapter' : 'help.page.newChapter')}</h3>
      {editing ? null : (
        <label className="pdvm-help-editor__field">
          <span>{uiText('help.page.chapterTitle')}</span>
          <input className="pdvm-help-editor__input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
        </label>
      )}
      {scopes.length > 1 && !editing ? (
        <label className="pdvm-help-editor__field">
          <span>{uiText('help.edit.scope')}</span>
          <select value={scope} onChange={(e) => setScope(e.target.value as HelpScope)}>
            {scopes.map((s) => (
              <option key={s} value={s}>
                {uiText(s === 'system' ? 'help.edit.scope.system' : 'help.edit.scope.mandant')}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <label className="pdvm-help-editor__field">
        <span>{uiText('help.page.parent')}</span>
        <select value={parent} onChange={(e) => setParent(e.target.value)}>
          <option value="">{uiText('help.page.parentNone')}</option>
          {options.map((o) => (
            <option key={o.uid} value={o.uid}>
              {o.label}
            </option>
          ))}
        </select>
      </label>
      <label className="pdvm-help-editor__field">
        <span>{uiText('help.page.sort')}</span>
        <input className="pdvm-help-editor__input" type="number" value={sort} onChange={(e) => setSort(e.target.value)} />
      </label>
      <label className="pdvm-help-editor__field">
        <span>{uiText('help.page.chapterApp')}</span>
        <input className="pdvm-help-editor__input" value={app} onChange={(e) => setApp(e.target.value)} />
      </label>
      {editing ? null : <div className="pdvm-help-tooltip__hint">{uiText('help.page.chapterHint')}</div>}
      <div className="pdvm-help-editor__bar">
        <button type="button" className="pdvm-help-editor__btn" disabled={busy || (!editing && !title.trim())} onClick={() => void save()}>
          {uiText(editing ? 'help.page.saveProps' : 'help.page.create')}
        </button>
        <button type="button" className="pdvm-help-editor__btn" disabled={busy} onClick={onDone}>
          {uiText('help.page.cancel')}
        </button>
        {error ? <span className="pdvm-help-editor__message--error">{error}</span> : null}
      </div>
    </div>
  )
}

/**
 * Anwendungshilfe (Regel 1.27, Phase 6): Inhaltsverzeichnis (Kapitel und Anwendungen), Suche, Anzeige mit „Felder dieser Maske“,
 * Druckansicht und Kapitelpflege. Routen `/help` und `/help/:type/:uid`.
 */
export default function HelpPage() {
  const params = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const language = helpLanguage()
  const type = params.type as HelpTargetType | undefined
  const uid = params.uid
  const [drafts, setDrafts] = useState(false)
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [form, setForm] = useState<'new' | 'edit' | null>(null)
  const [editor, setEditor] = useState(false)
  const [printDocs, setPrintDocs] = useState<Array<{ key: string; title: string; data: HelpResolved }> | null>(null)

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search.trim()), 250)
    return () => window.clearTimeout(timer)
  }, [search])

  const tocQuery = useQuery({ queryKey: ['help-toc', language, drafts], queryFn: () => helpAPI.toc(language, drafts), staleTime: 60_000 })
  const toc = tocQuery.data
  const sections = toc?.sections ?? []
  const canEdit = !!toc && (toc.can_edit.system || toc.can_edit.mandant)
  const allNodes = useMemo(() => sections.flatMap((s) => s.nodes), [sections])
  const current = type && uid ? findNode(allNodes, type, uid) : null

  // Zweige zum aktuellen Thema aufklappen
  useEffect(() => {
    if (!type || !uid) return
    const path = findPath(allNodes, type, uid)
    if (path) setOpen((prev) => new Set([...prev, ...path.slice(0, -1)]))
  }, [allNodes, type, uid])

  const searching = query.length >= SEARCH_MIN_CHARS
  const searchQuery = useQuery({
    queryKey: ['help-search', query, language, drafts],
    queryFn: () => helpAPI.search(query, language, drafts),
    enabled: searching,
    staleTime: 60_000,
  })

  const contentQuery = useQuery({
    queryKey: ['help', type, uid, '', language],
    queryFn: () => helpAPI.get(type as HelpTargetType, uid as string, language),
    enabled: !!type && !!uid,
    staleTime: 60_000,
    retry: false,
  })
  const fieldsQuery = useQuery({
    queryKey: ['help-fields', type, uid, language, drafts],
    queryFn: () => helpAPI.fields(type as 'dialog' | 'frame', uid as string, language, drafts),
    enabled: (type === 'dialog' || type === 'frame') && !!uid,
    staleTime: 60_000,
    retry: false,
  })

  const go = (target: { type: string | null; uid: string | null }) => {
    if (target.type && target.uid) navigate(`/help/${target.type}/${encodeURIComponent(target.uid)}`)
  }
  const toggle = (key: string) =>
    setOpen((prev) => {
      const next = new Set(prev)
      if (!next.delete(key)) next.add(key)
      return next
    })

  const print = async (nodes: HelpTocNode[]) => {
    const docs = await Promise.all(
      nodes.map(async (n) => ({ key: `${n.type}:${n.uid}`, title: n.title, data: await helpAPI.get(n.type as HelpTargetType, n.uid as string, language) })),
    )
    setPrintDocs(docs.filter((d) => d.data.exists))
  }
  const printCurrent = async () => {
    if (!type || !uid) return
    const data = contentQuery.data
    if (current) return print([current])
    if (data) setPrintDocs([{ key: `${type}:${uid}`, title: data.title, data }])
  }

  // Druckansicht: nur der Inhalt von `printDocs` bleibt sichtbar (Stile in help.css), danach wieder aufräumen
  useEffect(() => {
    if (!printDocs) return
    document.body.classList.add('pdvm-help-printing')
    const finish = () => {
      document.body.classList.remove('pdvm-help-printing')
      setPrintDocs(null)
    }
    window.addEventListener('afterprint', finish, { once: true })
    const timer = window.setTimeout(() => window.print(), 50)
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener('afterprint', finish)
      document.body.classList.remove('pdvm-help-printing')
    }
  }, [printDocs])

  const data = contentQuery.data
  const sectionTitle = (key: string) => uiText(key === 'general' ? 'help.page.general' : 'help.page.apps')

  return (
    <div className="pdvm-help-page">
      <aside className="pdvm-help-page__nav">
        <h2>{uiText('help.page.title')}</h2>
        <input
          type="search"
          className="pdvm-help-editor__input"
          value={search}
          placeholder={uiText('help.page.search')}
          aria-label={uiText('help.page.search')}
          onChange={(e) => setSearch(e.target.value)}
        />
        {canEdit ? (
          <label className="pdvm-help-page__check">
            <input type="checkbox" checked={drafts} onChange={(e) => setDrafts(e.target.checked)} /> {uiText('help.page.drafts')}
          </label>
        ) : null}

        {searching ? (
          <div className="pdvm-help-page__hits">
            {searchQuery.data && searchQuery.data.hits.length === 0 ? <div className="pdvm-help-editor__missing">{uiText('help.page.noHits')}</div> : null}
            {searchQuery.data?.hits.map((hit) => (
              <button key={`${hit.type}:${hit.uid}`} type="button" className="pdvm-help-page__hit" onClick={() => go(hit)}>
                <strong>{hit.title}</strong>
                {hit.draft ? <span className="pdvm-help__draftBadge">{uiText('help.draft')}</span> : null}
                <span className="pdvm-help-page__snippet">{hit.snippet}</span>
              </button>
            ))}
          </div>
        ) : (
          <nav aria-label={uiText('help.page.toc')}>
            {sections.map((section) =>
              section.nodes.length ? (
                <div key={section.key}>
                  <h3>{sectionTitle(section.key)}</h3>
                  <TocTree nodes={section.nodes} current={{ type, uid }} open={open} onToggle={toggle} onSelect={go} prefix={section.key} />
                </div>
              ) : null,
            )}
          </nav>
        )}
        {canEdit && toc ? (
          <button type="button" className="pdvm-help-editor__btn" onClick={() => setForm('new')}>
            {uiText('help.page.newChapter')}
          </button>
        ) : null}
      </aside>

      <main className="pdvm-help-page__content">
        {form && toc ? <ChapterForm toc={toc} chapter={form === 'edit' ? current : null} onDone={() => setForm(null)} /> : null}

        {!type || !uid ? <div className="pdvm-help-editor__missing">{uiText('help.page.select')}</div> : null}
        {type && uid ? (
          <>
            <div className="pdvm-help-page__toolbar">
              <button type="button" className="pdvm-help-editor__btn" onClick={() => void printCurrent()}>
                {uiText('help.page.print')}
              </button>
              {current && current.children.length ? (
                <button type="button" className="pdvm-help-editor__btn" onClick={() => void print(flatten(current))}>
                  {uiText('help.page.printChapter')}
                </button>
              ) : null}
              {data && (data.can_edit.system || data.can_edit.mandant) ? (
                <button type="button" className="pdvm-help-editor__btn" onClick={() => setEditor(true)}>
                  {uiText('help.page.edit')}
                </button>
              ) : null}
              {canEdit && type === 'chapter' ? (
                <button type="button" className="pdvm-help-editor__btn" onClick={() => setForm('edit')}>
                  {uiText('help.page.editChapter')}
                </button>
              ) : null}
            </div>
            {contentQuery.isLoading ? <div className="pdvm-help-modal__status">{uiText('help.loading')}</div> : null}
            {contentQuery.isError ? <div className="pdvm-help-modal__status">{uiText('help.failed')}</div> : null}
            {data && !data.exists ? <div className="pdvm-help-modal__status">{uiText('help.empty')}</div> : null}
            {data?.exists ? (
              <article>
                <h1 className="pdvm-help-page__title">{data.title}</h1>
                {data.fallback ? <div className="pdvm-help-modal__hint">{uiText('help.fallback')}</div> : null}
                <PdvmHelpRenderer sections={data.sections} onHelpLink={(t, u) => go({ type: t, uid: u })} />
              </article>
            ) : null}
            {fieldsQuery.data && fieldsQuery.data.fields.length ? (
              <section className="pdvm-help-page__fields">
                <h2>{uiText('help.page.fields')}</h2>
                {fieldsQuery.data.fields.map((field) => (
                  <div key={field.uid} className="pdvm-help-page__field">
                    <h3>{field.title}</h3>
                    <PdvmHelpRenderer sections={field.sections} onHelpLink={(t, u) => go({ type: t, uid: u })} />
                  </div>
                ))}
              </section>
            ) : null}
          </>
        ) : null}
      </main>

      {editor && type && uid ? (
        <PdvmHelpModal
          open
          target={{ type, uid }}
          name={data?.title}
          onClose={() => {
            setEditor(false)
            void queryClient.invalidateQueries({ queryKey: ['help-toc'] })
            void queryClient.invalidateQueries({ queryKey: ['help-search'] })
            void queryClient.invalidateQueries({ queryKey: ['help-fields'] })
          }}
        />
      ) : null}

      {printDocs
        ? createPortal(
            <div className="pdvm-help-print-root">
              {printDocs.map((doc) => (
                <article key={doc.key} className="pdvm-help-print-root__doc">
                  <h1>{doc.title}</h1>
                  <PdvmHelpRenderer sections={doc.data.sections} />
                </article>
              ))}
            </div>,
            document.body,
          )
        : null}
    </div>
  )
}
