// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's Library (docs/phone-library-ui.md): the header with a title and a subtitle, the view toolbar
// (Sort, Filters, grid / list), the photos as grid, justified rows, list or compact list, and the per-row control.
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Photo } from '../api'
import { useStore } from '../store'
import { fmtDay, LABELS, stars } from '../fields'
import { Thumb, useGroups, useReveal, useScrollResume } from './Library'
import { VersionBadge } from './Versions'
import { useBackLayer } from '../back'
import { aspectOf, clampPerRow, clampTiles, clampZoom, TILES_PER_ROW, filterLabel, groupPhotos, isBW, isListType, justifiedRows, Layout, LayoutPage, Orient, overlayClass, pageLayout, Shows, sortLabel, switchTo } from '../phonelayout'
import { getPhoneLayout, getPhoneTab, setPhoneLayout, setPhoneTab, usePhoneLayout, usePhoneTab } from '../phonestate'
import { phoneTabKey } from '../phonetabs'
import { gesture } from '../gestures'
import { dragModeFor, DragMode, dragRange, edgeSpeed } from '../dragselect'

const getPhoneLayoutOwn = () => getPhoneLayout().tabRemembers

// ------------------------------------------------------------ icons (24 px boxes, stroke = currentColor)
const sv = (d: React.ReactNode, size = 22) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
export const IC = {
  search: sv(<><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></>),
  more: sv(<><circle cx="12" cy="5" r="1.4" fill="currentColor" /><circle cx="12" cy="12" r="1.4" fill="currentColor" /><circle cx="12" cy="19" r="1.4" fill="currentColor" /></>),
  grid: sv(<><rect x="4" y="4" width="6.5" height="6.5" rx="1" /><rect x="13.5" y="4" width="6.5" height="6.5" rx="1" /><rect x="4" y="13.5" width="6.5" height="6.5" rx="1" /><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1" /></>, 20),
  list: sv(<><rect x="3.5" y="5" width="5" height="4" rx="1" /><rect x="3.5" y="15" width="5" height="4" rx="1" /><path d="M11.5 6h9M11.5 8.5h6M11.5 16h9M11.5 18.5h6" /></>, 20),
  devices: sv(<><rect x="2.5" y="5" width="14" height="10" rx="1.5" /><path d="M6 19h7M9.5 15v4" /><rect x="17" y="9" width="4.5" height="10" rx="1" /></>),
  plus: sv(<path d="M12 5v14M5 12h14" />),
  close: sv(<path d="M6 6l12 12M18 6L6 18" />, 20),
  back: sv(<path d="M15 5l-7 7 7 7" />),
}

/** The phone's orientation, live. */
export function useOrient(): Orient {
  const q = () => (typeof window !== 'undefined' && window.matchMedia?.('(orientation: landscape)').matches ? 'side' : 'up')
  const [o, setO] = useState<Orient>(q)
  useEffect(() => {
    const m = window.matchMedia?.('(orientation: landscape)')
    if (!m) return
    const f = () => setO(q())
    m.addEventListener?.('change', f); return () => m.removeEventListener?.('change', f)
  }, [])
  return o
}

/** The layout and photos per row in force for this tab and page, and how the toolbar changes them: for this
 *  tab only (Settings: "each tab remembers its layout", default), else the page's default. */
export function useTabLayout(tabId: string, pg: LayoutPage) {
  const st = usePhoneLayout()
  const key = phoneTabKey(tabId, pg)
  const t = usePhoneTab(key)
  const orient = useOrient()
  const pl = st.pages[pg]
  const own = st.tabRemembers
  const layout: Layout = (own && t.layout) || pageLayout(pl)
  const perRowUp = (own && t.perRowUp) || pl.perRowUp
  const perRowSide = (own && t.perRowSide) || pl.perRowSide
  const perRow = orient === 'side' ? perRowSide : perRowUp
  const setLayout = (l: Layout) => {
    if (own) setPhoneTab(key, { layout: l })
    else setPhoneLayout(s => ({ ...s, pages: { ...s.pages, [pg]: { ...s.pages[pg], start: isListType(l) ? 'list' : 'grid', ...(isListType(l) ? { listKind: l } : { gridKind: l }) } } }))
  }
  const setPerRow = (n: number) => {
    const v = clampPerRow(n, orient)
    if (own) setPhoneTab(key, orient === 'side' ? { perRowSide: v } : { perRowUp: v })
    else setPhoneLayout(s => ({ ...s, pages: { ...s.pages, [pg]: { ...s.pages[pg], ...(orient === 'side' ? { perRowSide: v } : { perRowUp: v }) } } }))
  }
  return { key, page: pl, layout, perRow, perRowUp, perRowSide, orient, setLayout, setPerRow, max: orient === 'side' ? 10 : 6 }
}

/** The Folders tab's tiles per row (upright 1-4, sideways 2-8) for this tab, else Settings' value; like the photo
 *  pages, the toolbar's − n/row + changes this tab only while "each tab remembers its layout" is on. */
export function useFolderTiles(tabId: string) {
  const st = usePhoneLayout()
  const key = phoneTabKey(tabId, 'folders-tiles')
  const t = usePhoneTab(key)
  const orient = useOrient()
  const own = st.tabRemembers
  const ft = st.folderTiles
  const perRow = orient === 'side' ? ((own && t.tilesSide) || ft.perRowSide) : ((own && t.tilesUp) || ft.perRowUp)
  const setPerRow = (n: number) => {
    const v = clampTiles(n, orient)
    if (own) setPhoneTab(key, orient === 'side' ? { tilesSide: v } : { tilesUp: v })
    else setPhoneLayout(s => ({ ...s, folderTiles: { ...s.folderTiles, ...(orient === 'side' ? { perRowSide: v } : { perRowUp: v }) } }))
  }
  const [min, max] = TILES_PER_ROW[orient]
  return { perRow, setPerRow, min, max, info: ft.info }
}

/** The board's zoom on the phone (its photo size): this tab's own, else Settings' "photo size". */
export function boardTabZoom(tabId: string, fallback: number): number {
  const own = getPhoneLayoutOwn()
  const z = own ? getPhoneTab(phoneTabKey(tabId, 'board')).zoom : undefined
  return z ?? fallback
}
export function rememberBoardZoom(tabId: string, zoom: number) {
  if (getPhoneLayoutOwn()) setPhoneTab(phoneTabKey(tabId, 'board'), { zoom: clampZoom(zoom) }, true)
}

/** The floating − n / row + control (photos on the Library, tiles on Folders). */
export function PerRowControl({ perRow, setPerRow, min = 1, max, what = 'Photos' }: { perRow: number; setPerRow: (n: number) => void; min?: number; max: number; what?: string }) {
  return (
    <div className="mperrow" role="group" aria-label={`${what} per row`}>
      <button aria-label="Fewer per row" disabled={perRow <= min} onClick={() => setPerRow(perRow - 1)}>−</button>
      <span aria-live="polite">{perRow} / row</span>
      <button aria-label="More per row" disabled={perRow >= max} onClick={() => setPerRow(perRow + 1)}>+</button>
    </div>
  )
}

// ------------------------------------------------------------ header
export function MHeader({ title, sub, onBack, backLabel, right, large, titleNode, onTitle }: {
  title: string; sub?: React.ReactNode; onBack?: () => void; backLabel?: string; right?: React.ReactNode; large?: boolean; titleNode?: React.ReactNode
  /** the title is the tab's own name: tapping it renames the tab */
  onTitle?: () => void
}) {
  return (
    <div className={'mhead' + (large ? ' large' : '')}>
      {onBack && <button className="iconbtn" onClick={onBack} aria-label={backLabel || 'Back'}>{IC.back}</button>}
      {titleNode ?? (
        <div className="mhead-t">
          <span className={'display' + (onTitle ? ' mhead-tabname' : '')} role={onTitle ? 'button' : undefined} tabIndex={onTitle ? 0 : undefined} onClick={onTitle} title={onTitle ? 'This tab’s name: tap to rename' : undefined}
            style={onTitle && title.length > 14 ? { fontSize: title.length > 24 ? 16 : 18 } : undefined}>{title}</span>
          {sub != null && <span className="mhead-sub">{sub}</span>}
        </div>
      )}
      <div className="mhead-r">{right}</div>
    </div>
  )
}

export function MenuSheet({ items, onClose, footer }: { items: ([string, () => void] | null)[]; onClose: () => void; footer?: React.ReactNode }) {
  useBackLayer(true, onClose)
  return (
    <>
      <div className="backdrop clear" onClick={onClose} />
      <div className="mmenu" role="menu">
        {items.filter(Boolean).map(it => <button key={it![0]} role="menuitem" onClick={() => { onClose(); it![1]() }}>{it![0]}</button>)}
        {footer}
      </div>
    </>
  )
}

// ------------------------------------------------------------ view toolbar
export function ViewBar({ layout, page, onSort, onFilter, setLayout }: {
  layout: Layout; page: { gridKind: Layout; listKind: Layout } & any; onSort: () => void; onFilter: () => void; setLayout: (l: Layout) => void
}) {
  const s = useStore()
  const f = filterLabel(s.filters)
  const list = isListType(layout)
  return (
    <div className="mview">
      <div className="mswitch" role="group" aria-label="Layout">
        <button className={!list ? 'on' : ''} aria-pressed={!list} aria-label={layout === 'justified' || (list && page.gridKind === 'justified') ? 'Justified' : 'Grid'} onClick={() => setLayout(switchTo('grid', page))}>{IC.grid}</button>
        <button className={list ? 'on' : ''} aria-pressed={list} aria-label={layout === 'compact' || (!list && page.listKind === 'compact') ? 'Compact list' : 'List'} onClick={() => setLayout(switchTo('list', page))}>{IC.list}</button>
      </div>
      <span className="grow" />
      <button className="pill sort" onClick={onSort} aria-label={'Sort: ' + sortLabel(s.sort).slice(2)}><span className="ellipsis">{sortLabel(s.sort)}</span></button>
      <button className={'pill filt' + (f.on ? ' on' : '')} onClick={onFilter} aria-label={f.on ? 'Filters: ' + f.text.slice(2) : 'Filters'}><span className="ellipsis">{f.text}</span></button>
    </div>
  )
}

// ------------------------------------------------------------ the photos
function Marks({ p, show }: { p: Photo; show: Shows }) {
  return (
    <>
      {show.labels && p.labels.length > 0 && <span className="m-labels">{p.labels.map(l => <span key={l} style={{ background: LABELS[l].c }} />)}</span>}
      {show.stars && p.rating > 0 && <span className="stars">{stars(p.rating)}</span>}
      {show.edited && !!p.edited && <span className="m-dt">dt</span>}
      {show.bw && isBW(p) && <span className="m-bw">B&amp;W</span>}
      {show.name && <span className="m-name ellipsis">{p.filename}</span>}
      <VersionBadge p={p} />
    </>
  )
}

/** A photo's button: tap opens it (or toggles it while selecting), a long press starts selecting with it. With the
 *  long press set to "Select (drag to select more)" (the phone's default), keeping the finger down and dragging over
 *  other photos selects the range from the first one (docs/phone-drag-select.md, src/dragselect.ts). */
function usePress(selecting: boolean, onOpen: (p: Photo) => void, onLong: (p: Photo) => void, box: React.RefObject<HTMLDivElement>) {
  const s = useStore()
  const timer = useRef<number>(0), longed = useRef(false), at = useRef<[number, number]>([0, 0])
  const selSet = new Set(s.sel)
  const now = useRef({ selecting, sel: s.sel, setSel: s.setSel }); now.current = { selecting, sel: s.sel, setSel: s.setSel }
  // the drag in progress: the order shown, the selection when it started, its first photo, add or take out
  const drag = useRef<{ order: number[]; base: number[]; start: number; cur: number; mode: DragMode; x: number; y: number; raf: number } | null>(null)
  const endDrag = () => { const d = drag.current; if (d) { cancelAnimationFrame(d.raf); drag.current = null } }
  // the photo under the finger joins the range
  const track = (x: number, y: number) => {
    const d = drag.current
    if (!d) return
    d.x = x; d.y = y
    const el = document.elementFromPoint(x, y)?.closest('[data-pid]') as HTMLElement | null
    const id = el ? Number(el.dataset.pid) : NaN
    if (!Number.isFinite(id) || id === d.cur || !d.order.includes(id)) return
    d.cur = id
    now.current.setSel(dragRange(d.order, d.base, d.start, id, d.mode))
  }
  // near the top or bottom edge the grid scrolls by itself, and the photos coming in join the range
  const scrollLoop = () => {
    const d = drag.current, el = box.current
    if (!d || !el) return
    const r = el.getBoundingClientRect(), v = edgeSpeed(d.y, r.top, r.bottom)
    if (v) { el.scrollTop += v; track(d.x, d.y) }
    d.raf = requestAnimationFrame(scrollLoop)
  }
  const startDrag = (p: Photo) => {
    const el = box.current
    if (!el) return
    const order = Array.from(el.querySelectorAll<HTMLElement>('[data-pid]')).map(n => Number(n.dataset.pid))
    const { selecting: on, sel } = now.current
    const base = on ? sel : [], mode = dragModeFor(on, sel, p.id)
    onLong(p)  // selecting starts (the header shows "n selected")
    now.current.setSel(dragRange(order, base, p.id, p.id, mode))
    drag.current = { order, base, start: p.id, cur: p.id, mode, x: at.current[0], y: at.current[1], raf: 0 }
    drag.current.raf = requestAnimationFrame(scrollLoop)
    try { navigator.vibrate?.(12) } catch { /* ignore */ }
  }
  // while dragging, the finger does not scroll the grid; lifting it (or a second finger) ends the drag
  useEffect(() => {
    const el = box.current
    if (!el) return
    const tmove = (e: TouchEvent) => {
      if (!drag.current) return
      if (e.touches.length > 1) { endDrag(); return }
      if (e.cancelable) e.preventDefault()
      track(e.touches[0].clientX, e.touches[0].clientY)
    }
    const tstart = (e: TouchEvent) => { if (e.touches.length > 1) { window.clearTimeout(timer.current); endDrag() } }
    const pmove = (e: PointerEvent) => { if (drag.current && e.pointerType !== 'touch') track(e.clientX, e.clientY) }
    const up = () => endDrag()
    // 4 Dec (owner: drag didn't select): Android sends pointercancel for a touch as soon as the finger moves, even when
    // touchmove is prevented, so a touch drag ends only with touchend/touchcancel, never with pointercancel
    const pcancel = (e: PointerEvent) => { if (e.pointerType !== 'touch') endDrag() }  // also used for pointerup
    el.addEventListener('touchmove', tmove, { passive: false })
    el.addEventListener('touchstart', tstart, { passive: true })
    window.addEventListener('pointermove', pmove)
    window.addEventListener('pointerup', pcancel); window.addEventListener('pointercancel', pcancel)
    window.addEventListener('touchend', up); window.addEventListener('touchcancel', up)
    return () => {
      endDrag()
      el.removeEventListener('touchmove', tmove); el.removeEventListener('touchstart', tstart)
      window.removeEventListener('pointermove', pmove)
      window.removeEventListener('pointerup', pcancel); window.removeEventListener('pointercancel', pcancel)
      window.removeEventListener('touchend', up); window.removeEventListener('touchcancel', up)
    }
  }, [])
  // what a tap and a long press do: Settings › Gestures (src/gestures.ts)
  const act = (g: string, p: Photo) => {
    if (g === 'open') onOpen(p)
    else if (g === 'select') onLong(p)
    else if (g === 'dragselect') startDrag(p)
    else if (g === 'fullscreen') { const k = s.items.findIndex(x => x.id === p.id); if (k >= 0) s.setFullscreen({ list: s.items, index: k }) }
  }
  return (p: Photo) => ({
    'data-pid': p.id,
    'aria-label': p.filename,
    className: (selSet.has(p.id) ? 'sel' : '') + (p.hidden ? ' hid' : ''),  // hid: shown greyed out ("Show hidden")
    onPointerDown: (e: React.PointerEvent) => {
      longed.current = false; at.current = [e.clientX, e.clientY]
      window.clearTimeout(timer.current)
      timer.current = window.setTimeout(() => { longed.current = true; act(gesture('library.photo.long', true), p) }, 480)
    },
    onPointerMove: (e: React.PointerEvent) => { if (Math.abs(e.clientX - at.current[0]) + Math.abs(e.clientY - at.current[1]) > 10) window.clearTimeout(timer.current) },
    onPointerUp: () => window.clearTimeout(timer.current),
    onPointerCancel: () => window.clearTimeout(timer.current),
    onContextMenu: (e: React.MouseEvent) => e.preventDefault(),
    onClick: () => {
      if (longed.current) { longed.current = false; return }
      if (selecting) s.setSel(selSet.has(p.id) ? s.sel.filter(x => x !== p.id) : [...s.sel, p.id]); else act(gesture('library.photo.tap', true), p)
    },
  })
}

/** Pinch on the grid: spreading the fingers shows fewer photos per row, pinching more. */
function usePinch(ref: React.RefObject<HTMLDivElement>, perRow: number, set: (n: number) => void, on: boolean) {
  const cur = useRef({ perRow, set }); cur.current = { perRow, set }
  useEffect(() => {
    const el = ref.current
    if (!el || !on) return
    let d0 = 0, base = 0
    const dist = (e: TouchEvent) => Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY)
    const start = (e: TouchEvent) => { if (e.touches.length === 2) { d0 = dist(e); base = cur.current.perRow } }
    const move = (e: TouchEvent) => {
      if (e.touches.length !== 2 || !d0) return
      e.preventDefault()
      const r = dist(e) / d0
      const n = Math.round(base / r)
      if (n !== cur.current.perRow) cur.current.set(n)
    }
    const end = (e: TouchEvent) => { if (e.touches.length < 2) d0 = 0 }
    el.addEventListener('touchstart', start, { passive: true })
    el.addEventListener('touchmove', move, { passive: false })
    el.addEventListener('touchend', end)
    return () => { el.removeEventListener('touchstart', start); el.removeEventListener('touchmove', move); el.removeEventListener('touchend', end) }
  }, [on])
}

function useWidth(ref: React.RefObject<HTMLDivElement>) {
  const [w, setW] = useState(0)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    setW(el.clientWidth)
    const ro = new ResizeObserver(() => setW(el.clientWidth))
    ro.observe(el); return () => ro.disconnect()
  }, [])
  return w
}

export function PhonePhotos({ pg, selecting, onOpen, onLong, seriesName }: {
  pg: LayoutPage; selecting: boolean; onOpen: (p: Photo) => void; onLong: (p: Photo) => void; seriesName: (id: number) => string | undefined
}) {
  const s = useStore()
  const L = useTabLayout(s.activeTab, pg)
  const { groups: sortGroups, canGroup } = useGroups(s.items)
  const by = L.page.groupBy
  const groups = by === 'sort' ? (canGroup ? sortGroups : [{ label: '', items: s.items }]) : by === 'none' ? [{ label: '', items: s.items }] : groupPhotos(s.items, by, seriesName)
  const showHead = by === 'sort' ? canGroup : by !== 'none'
  const show = L.page.show
  useReveal()
  const resume = useScrollResume('phone')  // the photo page takes the grid's place: back from it, resume
  const press = usePress(selecting, onOpen, onLong, resume.ref)
  const width = useWidth(resume.ref)
  const gridType = !isListType(L.layout)
  usePinch(resume.ref, L.perRow, L.setPerRow, gridType)
  useEffect(() => {
    const el = document.getElementById('m-sentinel')
    if (!el) return
    const io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) s.loadMore() }, { rootMargin: '600px' })
    io.observe(el); return () => io.disconnect()
  }, [s.loadMore, s.items.length])
  // the scroll position is kept per tab (also over a reload): put back once, when the photos have loaded that far
  const restored = useRef(false)
  useEffect(() => {
    const el = resume.ref.current, want = getPhoneTab(L.key).scroll || 0
    if (restored.current || !el || !s.items.length) return
    if (el.scrollTop > 0 || want <= 0) { restored.current = true; return }
    el.scrollTop = want
    if (el.scrollTop >= want - 2 || s.items.length >= s.total) restored.current = true
  }, [s.items.length])
  const saveT = useRef(0)
  const onScroll = (e: React.UIEvent<HTMLDivElement>) => {
    resume.onScroll(e)
    const top = e.currentTarget.scrollTop
    window.clearTimeout(saveT.current)
    saveT.current = window.setTimeout(() => { if (restored.current) setPhoneTab(L.key, { scroll: top }, true) }, 250)
  }
  const gap = 2
  const body = (items: Photo[]) => {
    if (L.layout === 'list' || L.layout === 'compact') {
      const compact = L.layout === 'compact'
      return (
        <div className={'mlist' + (compact ? ' compact' : '')}>
          {items.map(p => (
            <button key={p.id} {...press(p)} className={'mrow ' + press(p).className} style={{ opacity: p.rating < 0 ? .45 : 1 }}>
              <span className="mrow-th"><Thumb p={p} /></span>
              <span className="mrow-t">
                <span className="mrow-n ellipsis">{p.filename}{compact && p.taken ? <span className="muted"> · {fmtDay(p.taken)}</span> : null}</span>
                {!compact && <span className="mrow-l ellipsis">{[p.taken ? fmtDay(p.taken) : '', p.camera, p.lens, p.aperture ? 'f/' + p.aperture : ''].filter(Boolean).join(' · ')}</span>}
                {!compact && <span className="mrow-l ellipsis">{p.folder.split('/').pop()}{(p as any).series != null && seriesName((p as any).series) ? ' · ' + seriesName((p as any).series) : ''}</span>}
              </span>
              <span className="mrow-r">
                {show.stars && p.rating > 0 && <span className="mrow-s">{stars(p.rating)}</span>}
                {show.labels && p.labels.length > 0 && <span className="m-labels inline">{p.labels.map(l => <span key={l} style={{ background: LABELS[l].c }} />)}</span>}
              </span>
            </button>
          ))}
        </div>
      )
    }
    if (L.layout === 'justified' && width > 0) {
      const rows = justifiedRows(items.map(aspectOf), width, L.perRow, gap)
      return (
        <div className={'mjust ' + overlayClass(L.perRow)}>
          {rows.map(r => (
            <div key={r.start} className="mjrow" style={{ height: r.height }}>
              {items.slice(r.start, r.start + r.count).map(p => (
                <button key={p.id} {...press(p)} style={{ width: aspectOf(p) * r.height, opacity: p.rating < 0 ? .45 : 1 }}>
                  <Thumb p={p} /><Marks p={p} show={show} />
                </button>
              ))}
            </div>
          ))}
        </div>
      )
    }
    return (
      <div className={'mgrid ' + overlayClass(L.perRow)} style={{ gridTemplateColumns: `repeat(${L.perRow}, minmax(0, 1fr))` }}>
        {items.map(p => (
          <button key={p.id} {...press(p)} style={{ opacity: p.rating < 0 ? .45 : 1 }}>
            <Thumb p={p} /><Marks p={p} show={show} />
          </button>
        ))}
      </div>
    )
  }
  return (
    <div style={{ position: 'relative', flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <div className="scroll mphotos" ref={resume.ref} onScroll={onScroll}>
        {groups.map((g, gi) => (
          <div key={gi + g.label} style={{ marginBottom: 8 }}>
            {showHead && g.label && <div className="group-h" style={{ marginBottom: 4 }}><b>{g.label}</b><span className="small muted">{g.items.length}</span></div>}
            {body(g.items)}
          </div>
        ))}
        {!s.loading && !s.items.length && <div className="muted" style={{ padding: 30, textAlign: 'center' }}>No photos match.</div>}
        <div id="m-sentinel" style={{ height: 1 }} />
      </div>
      {gridType && !selecting && <PerRowControl perRow={L.perRow} setPerRow={L.setPerRow} max={L.max} />}
    </div>
  )
}
