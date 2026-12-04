import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api, coverUrl, Folder, FoldersResult } from '../api'
import { useStore } from '../store'
import { useBackLayer } from '../back'
import { fmtMonth } from '../fields'
import { RetryImg } from './RetryImg'
import { updatePreviews } from './RenderProgress'
import { gesture } from '../gestures'

// The last folder list is kept (in memory and in the browser) so the page shows at once; it's refreshed in the background.
let lastFolders: FoldersResult | null = null
export const readCached = (): FoldersResult | null => {
  if (lastFolders) return lastFolders
  try { const t = localStorage.getItem('lpl.foldersCache'); return t ? JSON.parse(t) : null } catch { return null }
}
export const writeCached = (r: FoldersResult) => {
  lastFolders = r
  try { localStorage.setItem('lpl.foldersCache', JSON.stringify(r)) } catch { /* full or blocked: memory copy is enough */ }
}

const parentOf = (p: string) => (p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : p ? '' : null)

// how far each folder's tiles were scrolled, per tab: going back up, or coming back to Folders, resumes there
const folderScroll = new Map<string, number>()

/** tiles: the phone's tiles per row and whether a tile shows its photo count and dates (Settings › Layout & views
 *  › Folders); the desktop leaves it out and is unchanged. */
/** find: the phone's search field (in the Folders header); the desktop has its own box in the toolbar */
export function FoldersView({ tiles: tl, find }: { tiles?: { perRow: number; info: boolean }; find?: string } = {}) {
  const s = useStore()
  const [ownFind, setOwnFind] = useState('')
  const q = (find ?? ownFind).trim().toLowerCase()  // a search: folders by name, here and in all subfolders below
  const [all, setAll] = useState<Folder[]>(() => readCached()?.folders || [])
  const [excluded, setExcluded] = useState<string[]>(() => readCached()?.excluded || [])
  const [pendingPreviews, setPendingPreviews] = useState(0)
  const [menu, setMenu] = useState<string | null>(null)
  const [showExcluded, setShowExcluded] = useState(false)
  const showHidden = !!s.filters.show_hidden
  const polls = useRef(0)
  const [picked, setPicked] = useState<string[]>([])
  const [picking, setPicking] = useState(false)   // "Select" mode (for touch screens)
  const lastPick = useRef<string | null>(null)
  const fkey = 'lpl.folder.' + s.activeTab  // each tab remembers where it is in the folders
  const [cur, setCur] = useState<string>(() => localStorage.getItem(fkey) ?? localStorage.getItem('lpl.folder') ?? '')
  const scroller = useRef<HTMLDivElement>(null)
  const tiles = useRef<HTMLDivElement>(null)
  const from = useRef(cur)
  // measured from the first tile, not from the top of the page: the bar for picked folders above the tiles comes and goes
  const scrolled = () => (scroller.current && tiles.current ? scroller.current.getBoundingClientRect().top - tiles.current.getBoundingClientRect().top : 0)
  // The list of another folder is put in the same scrolling box, which would stay where it was (or as far down as
  // the new list goes), and the box itself is new after another view or tab. Into a subfolder: start at its top.
  // Back up, or back in this view: where you were.
  useLayoutEffect(() => {
    const el = scroller.current
    if (!el) return
    const down = cur !== from.current && cur.startsWith(from.current ? from.current + '/' : '')
    if (down) folderScroll.delete(fkey + '\n' + cur)
    const was = folderScroll.get(fkey + '\n' + cur)
    el.scrollTop = was == null ? 0 : el.scrollTop + was - scrolled()
    from.current = cur
  }, [cur])
  const [mode, setMode] = useState<string>(() => localStorage.getItem('lpl.folderSort') || 'custom')
  useBackLayer(s.isMobile && cur !== '', () => setCur(cur.split('/').slice(0, -1).join('/')), cur)  // phone: Back goes up a folder
  const [drag, setDrag] = useState<string | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const load = () => api.folders().then(r => { writeCached(r); setAll(r.folders); setExcluded(r.excluded || []); setPendingPreviews(r.previews_pending || 0) }).catch(e => s.toast(e.message))
  useEffect(() => { load() }, [])
  // covers whose preview is still being made: refresh the list a few times so they fill in
  const coversPending = all.some(f => f.covers.some(c => c.pending))
  useEffect(() => {
    if (!coversPending || polls.current > 20) return
    const t = window.setTimeout(() => { polls.current++; load() }, 5000)
    return () => window.clearTimeout(t)
  }, [all])
  useEffect(() => {
    if (!menu) return
    const close = () => setMenu(null)
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [menu])
  const hide = (f: Folder, hidden: boolean) => {
    setAll(prev => prev.map(x => (x.path === f.path ? { ...x, hidden } : x)))
    api.folderHide(f.path, hidden).then(() => { s.toast(hidden ? `“${f.path.split('/').pop()}” is hidden. Turn on “Show hidden” to see it.` : 'Shown again'); s.reload(); load() }).catch(e => s.toast(e.message))
  }
  const exclude = (path: string, ex: boolean) => {
    const name = path.split('/').pop()
    if (ex && !window.confirm(`Leave “${name}” out of LightPhotoLibrary?\n\nIts photos disappear from LPL (ratings and tags stay in the XMP files) and it is no longer scanned. Nothing is deleted from the NAS. You can take it back in later.`)) return
    api.folderExclude(path, ex).then(r => { s.toast(ex ? `Left out “${name}” (${r.removed} photos)` : `Taking “${name}” back in; it's being scanned`); setExcluded(r.excluded); if (!r.excluded.length) setShowExcluded(false); s.reload(); load() }).catch(e => s.toast(e.message))
  }
  useEffect(() => { localStorage.setItem(fkey, cur) }, [cur])
  useEffect(() => { localStorage.setItem('lpl.folderSort', mode) }, [mode])

  const here = all.find(f => f.path === cur)
  const children = useMemo(() => {
    const kids = all.filter(f => f.path !== '' && (showHidden || !f.hidden) && (q
      ? (cur === '' || f.path.startsWith(cur + '/')) && (f.path.split('/').pop() || '').toLowerCase().includes(q)
      : parentOf(f.path) === cur))
    const name = (f: Folder) => f.path.split('/').pop() || ''
    return kids.sort((a, b) => {
      switch (mode) {
        case 'new': return (b.last || '').localeCompare(a.last || '')
        case 'old': return (a.first || '').localeCompare(b.first || '')
        case 'name': return name(a).localeCompare(name(b), undefined, { numeric: true })
        case 'count': return b.count - a.count
        case 'edited': return b.edited - a.edited
      }
      const pa = a.pos ?? 1e9, pb = b.pos ?? 1e9
      return pa - pb || name(a).localeCompare(name(b), undefined, { numeric: true })
    })
  }, [all, cur, mode, showHidden, q])
  const hiddenHere = all.filter(f => f.hidden && parentOf(f.path) === cur).length

  const crumbs = cur ? cur.split('/') : []
  const open = (path: string) => { s.patchFilters({ folder: path || null, folders: [], month: null }); s.setView('grid') }
  const openPicked = () => { s.patchFilters({ folder: null, folders: picked, month: null }); setPicked([]); setPicking(false); s.setView('grid') }
  // Desktop: a click selects (Ctrl adds, Shift picks a range), a double-click opens.
  // Phone: a tap opens, unless “Select” is on.
  const openTile = (f: Folder, hasKids: boolean) => { setPicked([]); hasKids ? setCur(f.path) : open(f.path) }
  const clickTile = (e: React.MouseEvent, f: Folder, hasKids: boolean) => {
    if (!s.isMobile && !picking && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
      lastPick.current = f.path
      setPicked([f.path])
      return
    }
    // the phone: a tap opens, or selects (Settings › Gestures)
    if (picking || e.ctrlKey || e.metaKey || e.shiftKey || (s.isMobile && gesture('folders.folder.tap', true) === 'select')) {
      if (e.shiftKey && lastPick.current) {
        const ps = children.map(c => c.path)
        const a = ps.indexOf(lastPick.current), b = ps.indexOf(f.path)
        if (a >= 0 && b >= 0) {
          const range = ps.slice(Math.min(a, b), Math.max(a, b) + 1)
          setPicked(prev => Array.from(new Set([...prev, ...range])))
          return
        }
      }
      lastPick.current = f.path
      setPicked(prev => (prev.includes(f.path) ? prev.filter(x => x !== f.path) : [...prev, f.path]))
      return
    }
    openTile(f, hasKids)
  }
  const pickedCount = all.filter(f => picked.includes(f.path)).reduce((n, f) => n + f.count, 0)
  const drop = (target: string) => {
    if (!drag || drag === target) return
    const order = children.map(c => c.path).filter(p => p !== drag)
    order.splice(order.indexOf(target), 0, drag)
    setMode('custom')
    setAll(prev => prev.map(f => (order.includes(f.path) ? { ...f, pos: order.indexOf(f.path) } : f)))
    api.folderOrder(order).catch(e => s.toast(e.message))
  }
  const range = (f: Folder) => {
    if (!f.first) return ''
    const a = fmtMonth(f.first), b = f.last ? fmtMonth(f.last) : a
    return a === b ? a : `${a} – ${b}`
  }

  return (
    <div className="scroll" ref={scroller} onScroll={e => { if (e.target === e.currentTarget) folderScroll.set(fkey + '\n' + cur, scrolled()) }}>
      <div className="row wrap" style={{ marginBottom: 16, padding: s.isMobile ? '0 14px' : 0 }}>
        <button className="btn ghost" onClick={() => setCur('')}>{s.isLocal ? 'This PC' : s.status?.mode === 'host' ? 'Library' : 'NAS'}</button>
        {crumbs.map((c, i) => (
          <span key={i} className="row" style={{ gap: 4 }}>
            <span className="muted">›</span>
            <button className="btn ghost" onClick={() => setCur(crumbs.slice(0, i + 1).join('/'))}>{c}</button>
          </span>
        ))}
        <div className="grow" />
        {!s.isMobile && <input className="input" type="search" placeholder="Find a folder" aria-label="Find a folder by name" value={ownFind} onChange={e => setOwnFind(e.target.value)} style={{ width: 170 }} />}
        {here && here.direct > 0 && <button className="btn" onClick={() => open(cur)}>Show {here.direct} photos here</button>}
        {cur && <button className="btn" onClick={() => open(cur)}>Show all {here?.count ?? ''} incl. subfolders</button>}
        {(hiddenHere > 0 || showHidden) && (
          <label className="row small soft" style={{ cursor: 'pointer' }}>
            <input type="checkbox" checked={showHidden} onChange={() => s.patchFilters({ show_hidden: !showHidden })} style={{ accentColor: '#E8A33D' }} />
            Show hidden{hiddenHere ? ` (${hiddenHere})` : ''}
          </label>
        )}
        <button className={'btn' + (picking ? ' primary' : '')} onClick={() => { setPicking(!picking); if (picking) setPicked([]) }}>{picking ? 'Done' : 'Select'}</button>
        {excluded.length > 0 && <button className="btn ghost small" onClick={() => setShowExcluded(true)}>Left out ({excluded.length})</button>}
        <label className="row small soft">Arrange
          <select className="input" value={mode} onChange={e => setMode(e.target.value)}>
            <option value="custom">my own order (drag)</option>
            <option value="new">newest first</option>
            <option value="old">oldest first</option>
            <option value="name">name</option>
            <option value="count">number of photos</option>
            <option value="edited">most edited</option>
          </select>
        </label>
      </div>
      {picked.length > 0 && (
        <div className="row wrap pickbar">
          <b>{picked.length === 1 ? picked[0].split('/').pop() : `${picked.length} folders`}</b><span className="small soft">{pickedCount.toLocaleString()} photos</span>
          <div className="grow" />
          <button className="btn" onClick={() => setPicked([])}>Clear</button>
          {picked.length === 1 && all.some(x => parentOf(x.path) === picked[0] && x.path !== picked[0]) && <button className="btn" onClick={() => { const p = picked[0]; setPicked([]); setCur(p) }}>Open folder</button>}
          <button className="btn primary" onClick={openPicked}>Show {picked.length === 1 ? 'its' : 'their'} photos</button>
        </div>
      )}
      <div className={'ftiles' + (tl ? ' n' + tl.perRow : '')} ref={tiles} style={tl ? { gridTemplateColumns: `repeat(${tl.perRow}, minmax(0, 1fr))` } : undefined} data-per-row={tl?.perRow} onClick={e => { if (e.target === e.currentTarget) setPicked([]) }}>
        {children.map(f => {
          const hasKids = all.some(x => parentOf(x.path) === f.path && x.path !== f.path)
          return (
            <div key={f.path} className={'ftile' + (over === f.path ? ' over' : '') + (f.hidden ? ' hidden' : '') + (picked.includes(f.path) ? ' picked' : '')} draggable
              onDragStart={e => { setDrag(f.path); e.dataTransfer.setData('text/plain', f.path) }}
              onDragOver={e => { e.preventDefault(); setOver(f.path) }} onDragLeave={() => setOver(null)}
              onDrop={e => { e.preventDefault(); setOver(null); drop(f.path); setDrag(null) }}
              onClick={e => { e.stopPropagation(); clickTile(e, f, hasKids) }} onDoubleClick={() => { if (!picking) openTile(f, hasKids) }}>
              <div className={'mosaic c' + Math.max(1, Math.min(4, f.covers.length))}>
                {Array.from({ length: Math.max(1, Math.min(4, f.covers.length)) }, (_, i) => <span key={i}>{f.covers[i] && !f.covers[i].pending && <RetryImg src={coverUrl(f.covers[i])} />}</span>)}
              </div>
              <div className="col" style={{ gap: 2, position: 'relative' }}>
                <div className="row" style={{ gap: 4 }}>
                  <b className="ellipsis grow">{f.path.split('/').pop()}{f.hidden ? <span className="small muted"> · hidden</span> : null}</b>
                  <button className="btn ghost tilemenu" aria-label={`Options for ${f.path.split('/').pop()}`} onClick={e => { e.stopPropagation(); setMenu(menu === f.path ? null : f.path) }}>⋯</button>
                </div>
                {menu === f.path && (
                  <div className="tmenu" onClick={e => e.stopPropagation()}>
                    <button onClick={() => { setMenu(null); open(f.path) }}>Show all photos</button>
                    {f.hidden ? <button onClick={() => { setMenu(null); hide(f, false) }}>Show again in all views</button>
                      : <button onClick={() => { setMenu(null); hide(f, true) }}>Hide from views</button>}
                    {!s.isLocal && f.edited > 0 && <button onClick={() => { setMenu(null); updatePreviews({ folder: f.path }, `the folder ${f.path}`, s.toast) }}>Update previews from the darktable edits</button>}
                    <button onClick={() => { setMenu(null); exclude(f.path, true) }}>Leave out of the library…</button>
                  </div>
                )}
                {q && parentOf(f.path) !== cur && <span className="tiny muted ellipsis" title={f.path}>in {(parentOf(f.path) || "").slice(cur ? cur.length + 1 : 0)}</span>}
                {(!tl || tl.info) && <span className="small muted ftile-info">{f.count} photos · {f.edited} edited{hasKids ? ' · has subfolders' : ''}</span>}
                {(!tl || tl.info) && <span className="tiny muted ftile-info">{range(f)}</span>}
              </div>
            </div>
          )
        })}
      </div>
      {!children.length && <div className="muted" style={{ padding: 30 }}>{q ? `No folder named like “${q}” here.` : 'No subfolders here.'}</div>}
      {!s.isMobile && <div className="small muted" style={{ marginTop: 14 }}>Click a folder to select it, double-click to open it. Ctrl-click adds folders, Shift-click picks a range; then “Show their photos” shows them together. Drag tiles to put them in your own order. ⋯ on a tile hides it or leaves it out of the library.{pendingPreviews > 0 ? ` Making previews: ${pendingPreviews.toLocaleString()} to go (what you look at goes first).` : ''}</div>}
      {showExcluded && (
        <>
          <div className="backdrop" onClick={() => setShowExcluded(false)} />
          <div className="dialog" role="dialog" aria-label="Folders left out">
            <b>Folders left out of the library</b>
            <span className="small soft">They aren't scanned or shown. The files are still on the NAS.</span>
            {excluded.map(p => (
              <div key={p} className="row"><span className="grow ellipsis">{p}</span><button className="btn" onClick={() => exclude(p, false)}>Take back in</button></div>
            ))}
            {!excluded.length && <span className="small muted">None.</span>}
            <div className="row"><div className="grow" /><button className="btn" onClick={() => setShowExcluded(false)}>Close</button></div>
          </div>
        </>
      )}
    </div>
  )
}

type Month = { month: string; count: number; folders: string[]; paths?: string[]; covers: { id: number; v: number }[] }
// the last timeline per set of filters, and where you were scrolled: coming back shows it at once
const timelineCache = new Map<string, Month[]>()
let timelineScroll: { key: string; top: number } | null = null

export function TimelineView() {
  const s = useStore()
  const key = JSON.stringify({ ...s.filters, month: null })
  const [months, setMonths] = useState<Month[]>(() => timelineCache.get(key) || [])
  const [open, setOpen] = useState<Set<string>>(new Set())  // months whose folder list is unfolded
  const scroller = useRef<HTMLDivElement>(null)
  // only as many photos per month as fit across the screen (each about 150 px wide)
  const fit = Math.max(6, Math.min(30, Math.ceil(window.innerWidth / 130)))
  useEffect(() => {
    const cached = timelineCache.get(key)
    if (cached) setMonths(cached)
    api.timeline(s.filters).then(r => { timelineCache.set(key, r.months); setMonths(r.months) }).catch(e => s.toast(e.message))
  }, [key])
  useLayoutEffect(() => {  // back where you were
    const el = scroller.current
    if (el && timelineScroll && timelineScroll.key === key && months.length) el.scrollTop = timelineScroll.top
  }, [months.length > 0])
  useEffect(() => () => { const el = scroller.current; if (el) timelineScroll = { key, top: el.scrollTop } }, [key])
  const show = (m: string) => { s.patchFilters({ month: m }); s.setView('grid') }
  const showFolder = (path: string) => { s.patchFilters({ folder: path, folders: [], month: null }); s.setView('grid') }
  return (
    <div className="scroll" ref={scroller} onScroll={e => { timelineScroll = { key, top: (e.target as HTMLDivElement).scrollTop } }}>
      {months.map(m => {
        const paths = m.paths || m.folders
        const unfolded = open.has(m.month)
        return (
          <div className="month" key={m.month}>
            <div className="mo-head">
              <button className="mtitle display" onClick={() => show(m.month)}>{fmtMonth(m.month + '-01')}</button>
              <span className="small muted">{m.count.toLocaleString()} photos · {paths.length} folder{paths.length === 1 ? '' : 's'}</span>
              <div className="grow" />
              <button className="btn" onClick={() => show(m.month)}>Show {m.count.toLocaleString()} photos</button>
            </div>
            <div className={'mfolders' + (unfolded ? ' open' : '')}>
              {paths.length > 3 && (
                <button className="mf-toggle" aria-expanded={unfolded} title={unfolded ? 'Fewer' : 'All folders'} onClick={() => setOpen(o => { const n = new Set(o); n.has(m.month) ? n.delete(m.month) : n.add(m.month); return n })}>{unfolded ? '▾' : '▸'}</button>
              )}
              {paths.map(p => <button key={p} className="mf" title={`Open ${p}`} onClick={() => showFolder(p)}>{p.split('/').pop()}</button>)}
            </div>
            <MonthStrip covers={m.covers.slice(0, fit)} onOpen={() => show(m.month)} label={fmtMonth(m.month + '-01')} />
          </div>
        )
      })}
      {!months.length && <div className="muted" style={{ padding: 30 }}>Nothing yet. Photos without a capture date don't appear here.</div>}
    </div>
  )
}

// a month's photos are only put on the page when the month comes near the screen (hundreds of months × 20 photos
// made switching to the Timeline slow); once there, they stay
function MonthStrip({ covers, onOpen, label }: { covers: { id: number; v: number }[]; onOpen: () => void; label: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const [near, setNear] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el || near) return
    const io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { setNear(true); io.disconnect() } }, { rootMargin: '800px 0px' })
    io.observe(el)
    return () => io.disconnect()
  }, [near])
  return (
    <div className="strip" ref={ref}>
      {near && covers.map(c => <button key={c.id} className="mcover" onClick={onOpen} title={`Show ${label}`}><RetryImg src={coverUrl(c)} /></button>)}
    </div>
  )
}
