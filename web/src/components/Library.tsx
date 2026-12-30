import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Photo, thumbUrl } from '../api'
import { libScroll, queryKey, useStore } from '../store'
import { RetryImg } from './RetryImg'
import { VersionBadge } from './Versions'
import { captionValue, field, fmtMonth, groupLabel, LABELS, leaf, stars } from '../fields'
import { dateLabel } from '../dates'

export function Thumb({ p, size = 't', className, style }: { p: Photo; size?: 't' | 'l'; className?: string; style?: React.CSSProperties }) {
  if (p.preview_state < 0) return <div className="ph">no preview</div>
  return <RetryImg className={className} style={style} src={thumbUrl(p, size)} alt={p.filename} placeholder={<div className="ph">preview…</div>} />
}

export function useGroups(items: Photo[]) {
  const s = useStore()
  return useMemo(() => {
    const l1 = s.sort[0]
    const canGroup = s.group && l1 && field(l1.f).t !== 'none'
    const groups: { label: string; items: Photo[] }[] = []
    for (const p of items) {
      const lab = canGroup ? groupLabel(p, l1.f, s.gran) : ''
      const last = groups[groups.length - 1]
      if (!last || last.label !== lab) groups.push({ label: lab, items: [p] })
      else last.items.push(p)
    }
    return { groups, canGroup }
  }, [items, s.sort, s.group, s.gran])
}

function Sentinel() {
  const s = useStore()
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) s.loadMore() }, { rootMargin: '800px' })
    io.observe(el)
    return () => io.disconnect()
  }, [s.loadMore])
  return <div ref={ref} style={{ height: 1 }} />
}

export function ContextBar() {
  const s = useStore()
  const f = s.filters
  const chips: { label: string; clear: () => void }[] = []
  if (f.folder) chips.push({ label: 'folder: ' + f.folder, clear: () => s.patchFilters({ folder: null }) })
  if (f.folders && f.folders.length) chips.push({ label: f.folders.length === 1 ? 'folder: ' + f.folders[0] : `${f.folders.length} folders: ` + f.folders.map(x => x.split('/').pop()).join(', '), clear: () => s.patchFilters({ folders: [] }) })
  if (f.month) chips.push({ label: 'month: ' + fmtMonth(f.month + '-01'), clear: () => s.patchFilters({ month: null }) })
  if (f.dates?.length) chips.push({ label: 'taken: ' + f.dates.map(dateLabel).join(', '), clear: () => s.patchFilters({ dates: [] }) })
  if (f.tag) chips.push({ label: 'tag: ' + f.tag, clear: () => s.patchFilters({ tag: null }) })
  if (f.series) {
    const se = s.series.find(x => x.id === f.series)
    chips.push({ label: 'series: ' + (se?.name || f.series), clear: () => s.patchFilters({ series: null }) })
  }
  if (f.series_folder) chips.push({ label: 'series folder: ' + (s.seriesFolders.find(x => x.id === f.series_folder)?.name || f.series_folder), clear: () => s.patchFilters({ series_folder: null }) })
  return (
    <div className="ctxbar">
      <b>{s.total.toLocaleString()}</b><span className="muted">photos</span>
      {s.sel.length > 0 && <span className="muted">· {s.sel.length} selected</span>}
      {chips.map(c => <button key={c.label} className="chip on" onClick={c.clear}>{c.label} ×</button>)}
      <div className="grow" />
      {!s.isMobile && <span className="tiny muted ellipsis" style={{ maxWidth: 380 }}>sorted: {s.sort.map(l => field(l.f).l + (l.d === 'asc' ? ' ↑' : ' ↓')).join(' › ')}</span>}
      {!s.isMobile && s.view === 'grid' && (
        <input type="range" min={110} max={320} value={s.thumb} aria-label="Thumbnail size" onChange={e => s.setThumb(+e.target.value)} style={{ width: 90, accentColor: '#E8A33D' }} />
      )}
      <button className="btn" onClick={s.selectAll}>select all</button>
      <button className="btn" onClick={() => s.setSel([])}>none</button>
    </div>
  )
}

/** A photo's tile or row; in the desktop grid, when its part is not drawn (see Chunk), that part's placeholder. */
function locate(root: ParentNode, id: number): HTMLElement | null {
  return root.querySelector(`[data-pid="${id}"]`) || root.querySelector(`[data-has~="${id}"]`)
}

// after “Show in library”: scroll the photo into the middle of the view and make it blink once
export function useReveal() {
  const s = useStore()
  useEffect(() => {
    if (s.revealId == null) return
    const id = s.revealId
    const t = window.setTimeout(() => {
      const flash = (el: HTMLElement) => { el.scrollIntoView({ block: 'center' }); el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash') }
      const el = locate(document, id)
      if (el && el.dataset.pid) flash(el)
      else if (el) {  // its part of the grid is not drawn: go there, it is drawn, then the photo itself
        el.scrollIntoView({ block: 'center' })
        t2 = window.setTimeout(() => { const e2 = locate(document, id); if (e2 && e2.dataset.pid) flash(e2) }, 200)
      }
      s.clearReveal()
    }, 60)
    let t2 = 0
    return () => { window.clearTimeout(t); window.clearTimeout(t2) }
  }, [s.revealId, s.items])
}

// the photo last opened on the phone's photo page, and in which tab: back in the grid it is brought into view
let shown: { tab: string; id: number } | null = null
export const photoShown = (tab: string, id: number) => { shown = { tab, id } }

/** Keeps a grid's or list's place. The view is taken off the page when you go to another view or tab (and, on
 *  the phone, to a photo's page), and a tab's photos are loaded afresh when you come back to it. Coming back to
 *  the same photos resumes where it was; other photos (new filters, sort or folder) start at the top. Closing
 *  the large or full screen view brings the photo you ended on into view, if it isn't already.
 *  `kind` keeps the grid's, the list's and the phone grid's places apart. */
export function useScrollResume(kind: string, wait = false) {
  const s = useStore()
  const ref = useRef<HTMLDivElement>(null)
  const at = s.activeTab + ' ' + kind
  const q = queryKey(s.sort, s.filters, s.seed)
  const lay = [s.group, s.gran, s.thumb].join()
  const ready = s.itemsKey === q  // the photos on the page are the ones asked for
  const placed = useRef('')       // the photos the position was last set for
  const bring = (id?: number) => {
    const el = ref.current, t = el && id != null ? locate(el, id) : null
    if (!el || !t) return
    const a = el.getBoundingClientRect(), b = t.getBoundingClientRect()
    if (b.top < a.top || b.bottom > a.bottom) t.scrollIntoView({ block: 'center' })
  }
  useLayoutEffect(() => {
    const el = ref.current
    if (!el || wait || !ready || placed.current === q) return  // wait: the view cannot lay its photos out yet
    const k = libScroll.get(at)
    const back = !placed.current && k && k.q === q && k.lay === lay ? k : null  // just opened, on the photos it was left on
    if (back && s.items.length < Math.min(back.n, s.total)) return  // not loaded that far yet
    placed.current = q
    el.scrollTop = back ? back.top : 0
    if (!back) libScroll.set(at, { q, lay, top: 0, n: 0 })
    if (shown && shown.tab === s.activeTab) { bring(shown.id); shown = null }
  }, [ready, q, s.items.length, wait])
  const viewing = s.viewer != null || !!s.fullscreen
  const was = useRef(viewing)
  useEffect(() => { if (was.current && !viewing) bring(s.sel[0]); was.current = viewing }, [viewing])
  const onScroll = (e: React.UIEvent<HTMLDivElement>) => {
    if (ready && placed.current === q) libScroll.set(at, { q, lay, top: e.currentTarget.scrollTop, n: s.items.length })
  }
  return { ref, onScroll }
}

/** What a tile or row does when clicked: the same two functions for as long as the view is open, so a photo that
 *  did not change is not drawn again (see Tile). */
interface Acts { select: (id: number, e: React.MouseEvent) => void; view: (id: number) => void }
function useActs(): Acts {
  const s = useStore()
  const live = useRef(s); live.current = s
  return useMemo(() => ({ select: (id, e) => live.current.clickSelect(id, e), view: id => live.current.setViewer(id) }), [])
}

/** One photo in the grid. Memoised: the library is drawn again on every click, every filter and every few seconds
 *  (device status), and after scrolling far there are thousands of tiles; only the ones that changed are redone. */
const Tile = memo(function Tile({ p, sel, caps, act }: { p: Photo; sel: boolean; caps: string; act: Acts }) {
  return (
    <div data-pid={p.id} className={'tile' + (sel ? ' sel' : '') + (p.rating < 0 ? ' rej' : '') + (p.hidden ? ' hid' : '')}>
      <button className="img" onClick={e => act.select(p.id, e)} onDoubleClick={() => act.view(p.id)} aria-label={p.filename}>
        <Thumb p={p} />
        <span className="badges">{p.labels.map(l => <span key={l} style={{ background: LABELS[l].c }} />)}</span>
        {p.rating > 0 && <span className="stars">{stars(p.rating)}</span>}
        {!!p.edited && <span className="dt">dt</span>}
        <VersionBadge p={p} />
      </button>
      <span className="name ellipsis">{p.filename}</span>
      <span className="cap ellipsis">{(caps ? caps.split(',') : []).map(f => captionValue(p, f)).filter(Boolean).join(' · ')}</span>
    </div>
  )
})

/** One photo in the list, memoised like Tile. */
const Row = memo(function Row({ p, sel, act }: { p: Photo; sel: boolean; act: Acts }) {
  return (
    <tr data-pid={p.id} className={sel ? 'sel' : ''} onClick={e => act.select(p.id, e)} onDoubleClick={() => act.view(p.id)} style={{ cursor: 'pointer', opacity: p.rating < 0 || p.hidden ? .5 : 1 }}>
      <td><Thumb p={p} /></td>
      <td>{p.filename}</td>
      <td>{p.taken ? p.taken.replace('T', ' ').slice(0, 16) : ''}</td>
      <td title={p.folder}>{p.folder}</td>
      <td>{p.camera}</td>
      <td title={p.lens || ''}>{p.lens}</td>
      <td>{captionValue(p, 'focal')}</td>
      <td>{captionValue(p, 'aperture')}</td>
      <td>{captionValue(p, 'exposure')}</td>
      <td>{p.iso || ''}</td>
      <td style={{ color: '#f3e3b0' }}>{stars(p.rating)}</td>
      <td>{p.labels.map(l => <span key={l} style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 5, background: LABELS[l].c, marginRight: 3 }} />)}</td>
      <td title={p.tags.join(', ')}>{p.tags.map(leaf).join(', ')}</td>
      <td>{p.edited ? '●' : ''}</td>
    </tr>
  )
})

/** Shows a part of the grid only while it is near what you see. One IntersectionObserver for the whole grid. */
class Watcher {
  private io: IntersectionObserver | null = null
  private cbs = new Map<Element, (near: boolean) => void>()
  constructor(private root: () => Element | null) {}
  watch(el: Element, cb: (near: boolean) => void) {
    if (!this.io) this.io = new IntersectionObserver(es => { for (const e of es) this.cbs.get(e.target)?.(e.isIntersecting) }, { root: this.root(), rootMargin: '1400px 0px' })
    this.cbs.set(el, cb); this.io.observe(el)
    return () => { this.cbs.delete(el); this.io?.unobserve(el) }
  }
}

/** A few rows of the grid. After scrolling far the library holds thousands of photos, and with all of them on the
 *  page every filter, click and status update took seconds. Away from the view, a part is only its height: one
 *  empty box per row, as tall as a tile (styles.css, .ghost), so the page keeps its length and scroll position. */
const Chunk = memo(function Chunk({ items, from, n, cols, selKey, caps, act, watcher, first }: {
  items: Photo[]; from: number; n: number; cols: number; selKey: string; caps: string; act: Acts; watcher: Watcher; first: boolean
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [near, setNear] = useState(first)
  useEffect(() => watcher.watch(ref.current!, setNear), [watcher])
  const part = items.slice(from, from + n)
  if (!near) return <div ref={ref} className="grid win" data-has={part.map(p => p.id).join(' ')}>{Array.from({ length: Math.ceil(part.length / cols) }, (_, i) => <i key={i} className="ghost" />)}</div>
  const sel = new Set(selKey ? selKey.split(',').map(Number) : [])
  return <div ref={ref} className="grid win">{part.map(p => <Tile key={p.id} p={p} sel={sel.has(p.id)} caps={caps} act={act} />)}</div>
})

const GAP = 12, ROWS = 6  // the grid's gap (styles.css) and the rows in one part

export function GridView() {
  const s = useStore()
  useReveal()
  const [width, setWidth] = useState(0)  // of the room for tiles; 0 until measured
  const resume = useScrollResume('grid', !width)
  useLayoutEffect(() => {
    const el = resume.ref.current
    if (!el) return
    const measure = () => setWidth(Math.max(1, el.clientWidth - 36))  // .scroll's padding, left and right
    measure()
    const ro = new ResizeObserver(measure); ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const cols = Math.max(1, Math.floor((width + GAP) / (s.thumb + GAP)))
  const { groups, canGroup } = useGroups(s.items)
  const caps = (canGroup ? s.sort.slice(1, 3) : s.sort.slice(0, 2)).map(l => l.f).join()
  const selSet = new Set(s.sel)
  const act = useActs()
  const watcher = useMemo(() => new Watcher(() => resume.ref.current), [])
  const per = cols * ROWS
  let seen = 0
  return (
    <div className="scroll" {...resume} style={{ ['--thumb' as any]: s.thumb + 'px', ['--cols' as any]: cols }}>
      {width > 0 && groups.map((g, gi) => {
        const parts: JSX.Element[] = []
        for (let from = 0; from < g.items.length; from += per) {
          const n = Math.min(per, g.items.length - from)
          let selKey = ''
          if (selSet.size) for (let i = from; i < from + n; i++) if (selSet.has(g.items[i].id)) selKey += (selKey ? ',' : '') + g.items[i].id
          parts.push(<Chunk key={from + '/' + cols} items={g.items} from={from} n={n} cols={cols} selKey={selKey} caps={caps} act={act} watcher={watcher} first={seen < 150} />)
          seen += n
        }
        return (
          <div className="group" key={gi + g.label}>
            {canGroup && <div className="group-h"><span className="display">{g.label}</span><span className="small muted">{g.items.length}{g.items.length === 1 ? ' photo' : ' photos'}</span></div>}
            {parts}
          </div>
        )
      })}
      {!s.loading && s.items.length === 0 && <div className="muted" style={{ padding: 40, textAlign: 'center' }}>No photos match these filters.</div>}
      <Sentinel />
      {s.loading && <div className="muted small" style={{ padding: 16, textAlign: 'center' }}>loading…</div>}
    </div>
  )
}

const COLS: [string, string][] = [['name', 'filename'], ['taken', 'taken'], ['path', 'folder'], ['camera', 'camera'], ['lens', 'lens'], ['focal', 'focal'], ['aperture', 'f'], ['exposure', 'shutter'], ['iso', 'iso'], ['rating', 'rating'], ['label', 'labels'], ['tag', 'tags'], ['edited', 'dt']]

export function ListView() {
  const s = useStore()
  useReveal()
  const resume = useScrollResume('list')
  const { groups, canGroup } = useGroups(s.items)
  const selSet = new Set(s.sel)
  const act = useActs()
  const sortBy = (f: string) => {
    const cur = s.sort
    if (cur[0]?.f === f) s.setSort([{ f, d: cur[0].d === 'asc' ? 'desc' : 'asc' }, ...cur.slice(1)])
    else s.setSort([{ f, d: 'asc' }, ...cur.filter(l => l.f !== f)])
  }
  const addLevel = (f: string) => { if (!s.sort.some(l => l.f === f)) s.setSort([...s.sort, { f, d: 'asc' }]) }
  return (
    <div className="scroll" {...resume}>
      <div className="list">
        <table>
          <thead>
            <tr>
              <th />
              {COLS.map(([f, l]) => {
                const i = s.sort.findIndex(x => x.f === f)
                return (
                  <th key={f} className={i >= 0 ? 'on' : ''}>
                    <button onClick={() => sortBy(f)} title="Sort by this column">{l} {i >= 0 ? `${i + 1}${s.sort[i].d === 'asc' ? '↑' : '↓'}` : ''}</button>
                    <button className="add" onClick={() => addLevel(f)} aria-label={`Add ${l} as next sort level`}>+</button>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {groups.map((g, gi) => [
              canGroup ? <tr className="gh" key={'g' + gi}><td colSpan={COLS.length + 1}>{g.label} <span className="muted">· {g.items.length}</span></td></tr> : null,
              ...g.items.map(p => <Row key={p.id} p={p} sel={selSet.has(p.id)} act={act} />),
            ])}
          </tbody>
        </table>
      </div>
      <Sentinel />
    </div>
  )
}
