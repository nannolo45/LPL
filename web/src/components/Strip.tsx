// SPDX-License-Identifier: GPL-3.0-or-later
import { blurIsFocusHandBack, GRIP_HOLD_MS, gripDragStarts, isNameTapRename } from '../stripTouch'
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, GroupInfo, Lane, Photo, SeriesFolder, StripData, Target, thumbUrl } from '../api'
import { useStore } from '../store'
import { getSettings } from '../settings'
import { actionFor, keysOf, typingIn, useShortcutsVersion } from '../shortcuts'
import { buildTree, dropBefore, folderPath, folderSubtree, keyOf, movedLanes, num2, numAtSlot, renumber, slotAt } from '../seriesnav'
import { bumpSeries, MenuButton, MenuItem, SeriesOps, seriesRev, showFrameOnBoard, useSeriesRev } from '../seriesops'
import { useBackLayer } from '../back'
import { selectionIds } from '../devices'
import { DeviceSheet, EditOnDevice, Handoff, useEditTarget } from './DeviceSheet'
import { headingsAbove, idsOfLanes, nestJoin, seriesParts, stripHandoff, underHeading } from '../stripedit'
import { UndoBar } from './UndoBar'
import { FolderIcon, LinkIcon } from './SeriesTree'
import { VersionBadge } from './Versions'
import { byDay, tray, useTray } from '../tray'
import { FindCount, FindReq, useFind } from '../find'
import { gesture } from '../gestures'
import { arrange, isFiltered, isSorted, matches, SeriesScope, useMatch } from '../seriesfilter'

const hexA = (hex: string, a: number) => { const n = parseInt(hex.slice(1), 16); return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})` }
const Grip = () => <svg width="14" height="16" viewBox="0 0 14 16" fill="currentColor" aria-hidden="true"><circle cx="4" cy="3" r="1.3" /><circle cx="10" cy="3" r="1.3" /><circle cx="4" cy="8" r="1.3" /><circle cx="10" cy="8" r="1.3" /><circle cx="4" cy="13" r="1.3" /><circle cx="10" cy="13" r="1.3" /></svg>

export interface StripInfo { photos: number; hidden: number; lanes: number
  /** which lane each photo of the strip is in (its label): the photo panel dims those and says where they are */
  members?: Map<number, string> }

/** Dragging photos in from outside the strip (the photo panel next to it): the panel starts the drag and feeds it
 *  the pointer; the strip shows where they would land and does the drop. */
export interface ExtDrag { begin: (ids: number[], label: string, from: HTMLElement | null, x: number, y: number, touch: boolean) => void
  move: (x: number, y: number) => void; end: (commit: boolean) => void }

const Pencil = () => <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z" /><path d="M13.5 6.5l4 4" /></svg>

/** The name of a lane or a group heading, renamed in place: double-click (or the pencil, F2, or on a phone a tap on the
 *  name) opens it; Enter / the keyboard's Done keeps it, Esc does not. A blur in its first moments (the menu that opened it
 *  closing and handing focus back) does not count: it takes the focus again. */
function NameEdit({ value, label, onDone }: { value: string; label: string; onDone: (name: string | null) => void }) {
  const done = useRef(false)
  const born = useRef(Date.now())
  const finish = (v: string | null) => { if (!done.current) { done.current = true; onDone(v) } }
  return <form className="lane-form" onSubmit={e => { e.preventDefault(); finish((e.currentTarget.elements[0] as HTMLInputElement).value) }}>
    <input className="lane-edit display" defaultValue={value} aria-label={label} autoFocus enterKeyHint="done" autoComplete="off" autoCapitalize="sentences" spellCheck={false}
      onFocus={e => e.currentTarget.select()}
      onKeyDown={e => { e.stopPropagation(); if (e.key === 'Escape') finish(null) }}
      onBlur={e => {
        const el = e.currentTarget
        if (!done.current && blurIsFocusHandBack(born.current, Date.now())) { window.setTimeout(() => { if (!done.current && el.isConnected) el.focus() }, 0); return }
        finish(el.value)
      }}
      onPointerDown={e => e.stopPropagation()} />
  </form>
}

type LaneProps = {
  lane: Lane; shown: Photo[]; selKey: string; folder: boolean; linked: boolean; canReorder: boolean; phone: boolean; menu: MenuItem[] | null; depth?: number
  editing: boolean; canRename: boolean; act: LaneActs; trayN: number
  of?: number         // filtered: out of how many photos
  foundKey?: string   // photos matching the find box
  grid?: boolean      // shown alone, its photos wrapping in rows (no sideways scrolling)
}
/** What a lane's header can do (one object for all lanes, so a lane is drawn again only when its own things change). */
type LaneActs = { edit: (key: string | null) => void; rename: (key: string, name: string | null) => void; trayAdd: (key: string) => void; focus: (key: string | null) => void; onBoard: (key: string) => void }
/** photos in rows that scroll sideways: the strips (the way back from a lane shown as a grid) */
function RowsIcon() {
  return <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="4" rx="1" /><rect x="1.5" y="9.5" width="13" height="4" rx="1" /></svg>
}
function GridIcon() {
  return <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><rect x="2" y="2" width="5" height="5" rx="1" /><rect x="9" y="2" width="5" height="5" rx="1" /><rect x="2" y="9" width="5" height="5" rx="1" /><rect x="9" y="9" width="5" height="5" rx="1" /></svg>
}

/** One lane: its header and its photos in a row that scrolls sideways (or, shown alone as a grid, in rows). Drawn again only when its own photos,
 *  numbers or selection change; everything that happens while dragging is done on the page directly (StripView). */
const LaneRow = memo(function LaneRow({ lane, shown, selKey, folder, linked, canReorder, phone, menu, depth = 0, editing, canRename, act, trayN, of, foundKey, grid }: LaneProps) {
  const sel = useMemo(() => new Set(selKey ? selKey.split(',').map(Number) : []), [selKey])
  const found = useMemo(() => new Set(foundKey ? foundKey.split(',').map(Number) : []), [foundKey])
  const c = lane.color
  const n = shown.length
  return (
    <section className={'lane' + (lane.maybe ? ' maybe' : '') + (grid ? ' grid' : '')} aria-label={lane.label} data-lane={lane.key}
      data-skey={folder && lane.series ? 's' + lane.series.id : undefined} data-parent={folder ? lane.folder_id ?? undefined : undefined} data-depth={depth || undefined}
      style={{ ...(c ? { borderColor: hexA(c, .55), background: hexA(c, .07) } : {}), ...(depth ? { marginLeft: depth * (phone ? 10 : 22) } : {}) }}>
      <div className="lane-h">
        {canReorder && !grid && <button type="button" className="lane-grip" data-grip={lane.key} aria-label={`${phone ? 'Hold and drag' : 'Drag'} to reorder the series ${lane.label}`}><Grip /></button>}
        <span className="lane-chip" style={c ? { background: c } : undefined} />
        {editing
          ? <NameEdit value={lane.label} label={`New name for ${lane.label}`} onDone={v => act.rename(lane.key, v)} />
          : <span className={'lane-name display' + (isNameTapRename(phone, canRename) ? ' tap' : '')} onDoubleClick={canRename ? () => act.edit(lane.key) : undefined} onClick={isNameTapRename(phone, canRename) ? () => act.edit(lane.key) : undefined} title={canRename ? 'Double-click to rename' : undefined}>{lane.label}</span>}
        {canRename && !editing && !phone && <button type="button" className="lane-ren" aria-label={`Rename ${lane.label}`} title={phone ? `Rename ${lane.label}` : 'Rename (or double-click the name, or F2)'} onClick={() => act.edit(lane.key)}><Pencil /></button>}
        <span className="lane-n">{of != null ? `${n} of ${of}` : phone ? n : `${n} photo${n === 1 ? '' : 's'}`}{lane.maybe ? ' · not in series' : ''}</span>
        <div className="grow" />
        {!phone && lane.frame && (lane.series || lane.key[0] === 'f') && (
          // the lane's frame on the board: one click goes there (the board zooms to it and picks it)
          <button type="button" className="lane-tool lane-onboard" onClick={() => act.onBoard(lane.key)}
            aria-label={`Show ${lane.label} on the board`}
            title={(linked ? 'Linked: this strip and its frame on the board follow each other. ' : 'Not linked: the frame on the board is only a visual group. ') + 'Click to see it on the board.'}>
            <LinkIcon off={!linked} />{!phone && <span>{linked ? 'On the board' : 'Show on board'}</span>}
          </button>
        )}
        {trayN > 0 && !lane.maybe && <button type="button" className="btn lane-tray" onClick={() => act.trayAdd(lane.key)}>+ {trayN} here</button>}
        {n > 0 && !phone && (grid
          ? <button type="button" className="lane-tool on" aria-label={`Back to the strips of ${lane.label}`} title="Back to the strips (photos in a row)" onClick={() => act.focus(null)}><RowsIcon />{!phone && <span>Strips</span>}</button>
          : <button type="button" className="lane-tool" aria-label={`Show ${lane.label} as a grid`} title="Show only this one, its photos in rows (a grid)" onClick={() => act.focus(lane.key)}><GridIcon />{!phone && <span>Grid</span>}</button>)}
        {menu && <MenuButton label={folder ? `More for ${lane.label}: rename, colour, move to another folder, delete` : `More for ${lane.label}`} items={menu} className="smore lane-more" />}
      </div>
      <div className={'srow' + (grid ? ' grid' : '')} data-row={lane.key}>
        {shown.map(p => (
          <button key={p.id} type="button" className={'sth' + (sel.has(p.id) ? ' sel' : '') + (found.has(p.id) ? ' found' : '') + (p.hidden ? ' hid' : '')} data-id={p.id} aria-label={`${num2(p.num) || (p.hidden ? 'hidden' : 'not in the order')} ${p.filename}`} aria-pressed={sel.has(p.id)}>
            <span className="box"><img src={thumbUrl(p)} alt="" draggable={false} loading="lazy" />
              <VersionBadge p={p} />
              {!p.hidden && <span className={'num' + (p.num ? '' : ' maybe')}>{num2(p.num) || '?'}</span>}</span>
            <span className="cap">{p.filename}</span>
          </button>
        ))}
        {!n && <span className="srow-empty">{of ? 'None match the filters' : 'Drop photos here'}</span>}
      </div>
    </section>
  )
})

type DragState = {
  kind: 'photos' | 'lane'
  ids: number[]               // photos being moved, in display order
  from: string                // lane the grabbed photo (or the lane header) came from
  label: string; num: number | null
  x: number; y: number
  drop: { lane: string; slot: number; into?: number | null; onto?: number | null; before?: number | null } | null
  touch: boolean
  /** photos from outside the strip (the photo panel): added where they are dropped, or to a new series */
  ext?: boolean
}

/** Strip mode: one lane per series of a folder (or per frame of a single linked series), photos as numbered
 *  thumbnails in order. Drag a photo to another place or lane, several at once with Ctrl/Shift, a lane by its
 *  handle; on a touch screen press and hold first. While dragging nothing is drawn again by React: the lifted
 *  photo, the drop mark and the note next to the pointer are moved on the page directly. */
export function StripView({ target, name, folder, ops, onInfo, onNewSeries, ext, onAdded, find, onFind, newReq, scope, onShown }: {
  target: Target; name: string; folder: SeriesFolder | null; ops: SeriesOps
  onInfo?: (i: StripInfo) => void; onNewSeries?: (ids?: number[]) => void
  /** filled by the strip: lets the photo panel drag photos in */
  ext?: React.MutableRefObject<ExtDrag | null>
  /** photos came in from outside (the panel shows them as placed) */
  onAdded?: (ids: number[]) => void
  /** find a photo by name (the box is in the Series view's header) */
  find?: FindReq; onFind?: (c: FindCount) => void
  /** bumped by the header's "+ Add › New strip": name a new strip in place at the end, scrolled into view */
  newReq?: number
  /** the filters and sort of the strip (only what is shown), and how many photos they leave */
  scope?: SeriesScope; onShown?: (n: number | null) => void
}) {
  const s = useStore()
  const rev = useSeriesRev()
  const phone = s.isMobile
  const [data, setData] = useState<StripData | null>(null)
  // group headings that are folded, remembered on this device
  const [folded, setFolded] = useState<number[]>(() => { try { const v = JSON.parse(localStorage.getItem('lpl.strip.folded') || '[]'); return Array.isArray(v) ? v : [] } catch { return [] } })
  const fold = (id: number) => setFolded(o => { const n = o.includes(id) ? o.filter(x => x !== id) : [...o, id]; try { localStorage.setItem('lpl.strip.folded', JSON.stringify(n)) } catch { /* ignore */ } return n })
  const [lifted, setLifted] = useState(false)   // a drag is on (the phone's Back lets go of it)
  const [tipOff, setTipOff] = useState(() => { try { return localStorage.getItem('lpl.strip.tipOff') === '1' } catch { return false } })
  const [liftedPhotos, setLiftedPhotos] = useState(false)  // ... of photos: the "new strip" drop zone shows at the bottom
  // a new strip (series) being named in place: in which folder, with which photos (dropped on "Drop here for a new strip")
  const [naming, setNaming] = useState<{ folder: number; ids: number[]; ext: boolean } | null>(null)
  const root = useRef<HTMLDivElement>(null)
  const ghost = useRef<HTMLDivElement>(null)
  const mark = useRef<HTMLDivElement>(null)
  const tip = useRef<HTMLDivElement>(null)
  const drag = useRef<DragState | null>(null)
  const raf = useRef(0)
  const anchor = useRef<number | null>(null)
  const req = useRef(0)
  const isFolder = target.kind === 'folder'
  const showHidden = !!s.filters.show_hidden
  const [editKey, setEditKey] = useState<string | null>(null)
  const [focusKey, setFocusKey] = useState<string | null>(null)  // a lane shown alone, as a grid
  const focusRef = useRef<string | null>(null)
  focusRef.current = focusKey
  const trayIds = useTray()
  const [traySel, setTraySel] = useState<number[]>([])
  const [trayPhotos, setTrayPhotos] = useState<Photo[]>([])
  const trayOn = phone && trayIds.length > 0

  const load = useCallback(() => {
    const id = ++req.current
    api.tstrip(target).then(r => { if (id === req.current) setData(r) }).catch(e => { if (!/not found/.test(e.message)) s.toast(e.message) })  // not found: it was just deleted, the view is about to change
  }, [target.kind, target.id])
  useEffect(() => { setData(null); load() }, [load])
  // the phone: a series' strip opens with nothing picked (a selection carried in from "Add to series" opened the bar)
  useEffect(() => { if (phone) s.setSel([]) }, [target.kind, target.id])
  // something changed elsewhere: load again (not for a change this strip made itself: it has the answer already)
  const ownRev = useRef(0)
  const told = () => { ownRev.current = seriesRev() + 1; bumpSeries() }  // the board, if it is there, loads again when it is shown
  useEffect(() => { if (rev && rev !== ownRev.current) load() }, [rev])

  const lanes = data?.lanes || []
  const laneIds = useMemo(() => lanes.flatMap(l => l.photos.map(p => p.id)), [lanes])
  const match = useMatch(scope, target, laneIds, true, s.toast)
  const sorted = !!match && !!scope && isSorted(scope.sort), filtered = !!match && !!scope && isFiltered(scope.filters)
  const shownOf = useMemo(() => new Map(lanes.map(l => [l.key, arrange(showHidden ? l.photos : l.photos.filter(p => !p.hidden), match, filtered, sorted)])), [lanes, showHidden, match, filtered, sorted])
  const all = useMemo(() => lanes.flatMap(l => shownOf.get(l.key) || []), [lanes, shownOf])
  const byId = useMemo(() => new Map(all.map(p => [p.id, p])), [all])
  const laneOf = useMemo(() => { const m = new Map<number, string>(); for (const l of lanes) for (const p of l.photos) m.set(p.id, l.key); return m }, [lanes])
  const selHere = s.sel.filter(id => byId.has(id))
  // find by name, in the order the lanes are shown (a folder with subfolders: the tree's order)
  const findList = useMemo(() => {
    const tree = data?.tree
    if (!isFolder || !tree?.length) return all
    const at = new Map<number, number>(); tree.forEach((e, i) => { if (e.series != null) at.set(e.series, i) })
    const rank = (l: Lane) => (l.series && at.has(l.series.id) ? at.get(l.series.id)! : 1e9)
    return [...lanes].sort((a, b) => rank(a) - rank(b)).flatMap(l => shownOf.get(l.key) || [])
  }, [all, lanes, shownOf, data?.tree, isFolder])
  const allPhotos = useMemo(() => lanes.flatMap(l => l.photos).filter(p => !filtered || matches(match, p.id)), [lanes, match, filtered])
  // photos the filters leave out don't stay selected: a rating given now must not reach photos you don't see
  useEffect(() => {
    onShown?.(filtered ? all.length : null)
    if (filtered && s.sel.some(id => laneOf.has(id) && !matches(match, id))) s.setSel(s.sel.filter(id => !laneOf.has(id) || matches(match, id)))
  }, [all, filtered, match])
  const found = useFind({
    list: findList, all: allPhotos, req: find, active: true, onCount: onFind, startAt: s.sel[0],
    reveal: p => {
      s.setSel([p.id]); anchor.current = p.id
      // inside a folded folder: unfold it and the folders around it
      const l = lanes.find(x => x.key === laneOf.get(p.id))
      const up: number[] = []
      for (let f = l?.folder_id ?? null, n = 0; f != null && n < 50; f = (data?.groups || []).find(g => g.id === f)?.parent_id ?? null, n++) up.push(f)
      if (up.some(f => folded.includes(f))) setFolded(o => { const v = o.filter(x => !up.includes(x)); try { localStorage.setItem('lpl.strip.folded', JSON.stringify(v)) } catch { /* ignore */ } return v })
      const go = (tries: number) => {
        const el = root.current?.querySelector<HTMLElement>(`.sth[data-id="${p.id}"]`)
        if (el) el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'smooth' })
        else if (tries > 0) window.setTimeout(() => go(tries - 1), 60)
      }
      requestAnimationFrame(() => go(10))
    },
  })
  const state = useRef({ lanes, shownOf, all, byId, laneOf, sel: s.sel, selHere, linked: !!data?.linked, nested: false, sorted: false, filtered: false })
  state.current = { lanes, shownOf, all, byId, laneOf, sel: s.sel, selHere, linked: !!data?.linked, nested: !isFolder && !!data?.linked && !!data?.ftree?.length, sorted, filtered }

  useEffect(() => {
    if (!data) return
    const members = new Map<number, string>()
    for (const l of lanes) for (const p of l.photos) members.set(p.id, l.label)
    onInfo?.({ photos: lanes.reduce((n, l) => n + l.photos.filter(p => !p.hidden).length, 0), hidden: lanes.reduce((n, l) => n + l.photos.filter(p => p.hidden).length, 0), lanes: lanes.length, members })
  }, [data])

  // ---- what the photos do
  const pageList = () => state.current.all
  const openPhoto = (id: number) => {
    const how = getSettings().boardPhotoDouble
    if (how === 'darktable') { s.editInDarktable([id]); return }
    const fk = focusRef.current
    const list = (fk && state.current.shownOf.get(fk)) || pageList(), k = list.findIndex(p => p.id === id)
    if ((how === 'fullscreen' || phone) && k >= 0) s.setFullscreen({ list, index: k })
    else s.setViewer(id)
  }
  const openFull = (id: number) => {  // full screen from the selection bar, paging through this lane (grid) or the page
    const fk = focusRef.current
    const list = (fk && state.current.shownOf.get(fk)) || pageList(), k = list.findIndex(p => p.id === id)
    if (k >= 0) s.setFullscreen({ list, index: k })
  }
  const pick = (id: number, e: { ctrlKey?: boolean; metaKey?: boolean; shiftKey?: boolean }) => {
    const st = state.current
    if (e.shiftKey && anchor.current != null && st.byId.has(anchor.current)) {
      const ids = st.all.map(p => p.id), a = ids.indexOf(anchor.current), b = ids.indexOf(id)
      s.setSel(Array.from(new Set([...st.sel, ...ids.slice(Math.min(a, b), Math.max(a, b) + 1)])))
      return
    }
    anchor.current = id
    if (e.ctrlKey || e.metaKey) s.setSel(st.sel.includes(id) ? st.sel.filter(x => x !== id) : [...st.sel, id])
    else s.setSel([id])
  }
  // ---- Undo / Redo: before each edit the server keeps a snapshot of the strip (series, order, frames); Undo puts
  // it back and answers a snapshot of what was there, which Redo puts back in turn
  const undoS = useRef<number[]>([]), redoS = useRef<number[]>([])
  const [, setHist] = useState(0)
  useEffect(() => { undoS.current = []; redoS.current = []; setHist(h => h + 1) }, [target.kind, target.id])
  const snapshot = async () => {
    try {
      const t = (await api.tsnapshot(target)).undo
      undoS.current.push(t); if (undoS.current.length > 30) undoS.current.shift()
      redoS.current = []; setHist(h => h + 1)
    } catch { /* an older server: the edit goes ahead without undo */ }
  }
  const histChain = useRef<Promise<void>>(Promise.resolve())
  const stripStep = (dir: 'undo' | 'redo') => {
    histChain.current = histChain.current.then(async () => {
      const from = dir === 'undo' ? undoS : redoS, to = dir === 'undo' ? redoS : undoS
      const t = from.current.pop()
      if (t == null) { s.toast(`Nothing to ${dir}`); return }
      setHist(h => h + 1)
      try {
        const r = await api.snapshotRestore(t)
        to.current.push(r.redo); setHist(h => h + 1)
        s.toast(dir === 'undo' ? 'Undone' : 'Redone')
      } catch (e: any) { s.toast(e.message) }
      s.reloadSeries(); s.reloadTags(); load(); told()
    })
  }
  const apply = async (ids: number[], laneKey: string, before: number | null) => {
    const st = state.current
    const lane = st.lanes.find(l => l.key === laneKey)
    if (!lane || !data) return
    const id = ++req.current
    setData({ ...data, lanes: renumber(movedLanes(st.lanes, ids, laneKey, before), isFolder) })  // at once; the server's answer follows
    if (phone) s.setSel([])  // dropped: the selection bar goes away
    try {
      await snapshot()
      const r = await api.tstripMove(target, ids, lane, before)
      if (id === req.current) setData(r)
      told()
      if (isFolder) { s.reloadSeries(); s.reloadTags() }
    } catch (e: any) { s.toast(e.message); load() }
  }
  const removeSel = async () => {
    const st = state.current
    if (!st.selHere.length) return
    const groups = new Map<number, number[]>()
    for (const id of st.selHere) {
      const sid = isFolder ? st.lanes.find(l => l.key === st.laneOf.get(id))?.series?.id : target.id
      if (sid != null) groups.set(sid, [...(groups.get(sid) || []), id])
    }
    try {
      await snapshot()
      for (const [sid, ids] of groups) await api.seriesRemove(sid, ids)
      s.toast(`${st.selHere.length} photo${st.selHere.length > 1 ? 's' : ''} taken out of ${groups.size > 1 ? 'their series' : 'the series'} (files untouched)`, undoS.current.length ? { label: 'Undo', run: () => stripStep('undo') } : undefined)
      s.setSel(st.sel.filter(id => !st.selHere.includes(id)))
      s.reloadSeries(); s.reloadTags(); load(); told()
    } catch (e: any) { s.toast(e.message) }
  }
  const toggleHidden = async () => {
    const st = state.current
    if (!st.selHere.length) return
    await s.hidePhotos(st.selHere, !st.selHere.every(id => st.byId.get(id)?.hidden))
    load(); told()
  }

  // ---- keys: the same as on the board where they mean the same
  useShortcutsVersion()
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && drag.current) { e.preventDefault(); endDrag(false); return }
      if (s.viewer != null || s.fullscreen || typingIn(e.target) || !root.current || root.current.offsetParent === null) return
      const st = state.current
      if (e.key === 'F2' && !e.ctrlKey && !e.metaKey && !e.altKey && st.selHere.length) {
        const k = st.laneOf.get(st.selHere[0]), l = k ? st.lanes.find(x => x.key === k) : undefined
        if (l && canRename(l)) { e.preventDefault(); setEditKey(l.key) }
        return
      }
      const a = actionFor(e, ['board', 'photos'])
      if (a === 'selectAll') { e.preventDefault(); s.setSel(st.all.map(p => p.id)) }
      else if (a === 'fullscreen') {
        const k = st.all.findIndex(p => p.id === st.selHere[0])
        if (k >= 0) { e.preventDefault(); s.setFullscreen({ list: st.all, index: k }) }
      }
      else if (a === 'hide') { e.preventDefault(); toggleHidden() }
      else if (a === 'boardDelete' && st.selHere.length) { e.preventDefault(); removeSel() }
      else if (a === 'undo') { e.preventDefault(); stripStep('undo') }
      else if (a === 'redo') { e.preventDefault(); stripStep('redo') }
    }
    window.addEventListener('keydown', down)
    return () => window.removeEventListener('keydown', down)
  })

  // ---- dragging, done on the page itself
  const rows = () => Array.from(root.current?.querySelectorAll<HTMLElement>('.srow') || [])
  const srows = () => Array.from(root.current?.querySelectorAll<HTMLElement>('[data-skey]') || [])  // a folder's lanes and group headings, top to bottom
  const sections = () => Array.from(root.current?.querySelectorAll<HTMLElement>('section.lane') || [])
  const cellOf = (row: HTMLElement) => {
    const a = row.querySelector<HTMLElement>('.sth')
    const gap = parseFloat(getComputedStyle(row).columnGap || '8') || 8
    return { w: (a ? a.offsetWidth : (phone ? 108 : 96)) + gap, gap }
  }
  const frame = () => {
    raf.current = 0
    const d = drag.current, r = root.current
    if (!d || !r) return
    if (ghost.current) ghost.current.style.transform = `translate(${d.x}px, ${d.y}px)`
    const rr = r.getBoundingClientRect()
    // near the top or bottom edge the page of lanes moves; near a lane's left or right edge that lane moves
    const edge = phone ? 56 : 44
    if (d.y < rr.top + edge) r.scrollTop -= Math.ceil((rr.top + edge - d.y) / 4)
    else if (d.y > rr.bottom - edge) r.scrollTop += Math.ceil((d.y - rr.bottom + edge) / 4)
    let again = d.y < rr.top + edge || d.y > rr.bottom - edge
    const m = mark.current
    if (d.kind === 'lane' && isFolder) {
      // a lane or a group heading among the rows of the tree: in front of the row the pointer is above (in that row's
      // folder); on the middle of a group heading: into that folder, at its end; under everything: last in the open folder
      const els = srows()
      let slot = els.length, top = 0, into: number | null = null, left = 0, onto: number | null = null
      for (let i = 0; i < els.length; i++) {
        const b = els[i].getBoundingClientRect(), key = els[i].dataset.skey!
        // the middle of another strip's header: into it, like apps into a folder on a home screen (its top quarter
        // and the rest of the strip still mean "in front of it")
        const lh = key[0] === 's' && key !== d.from ? els[i].querySelector('.lane-h')?.getBoundingClientRect() : undefined
        if (lh && d.y > lh.top + lh.height * .25 && d.y < lh.bottom + 4) { onto = +key.slice(1); slot = i; break }
        // most of a folder heading (all but its top fifth, which is "in front of it") drops into that folder
        if (key[0] === 'f' && key !== d.from && d.y > b.top + b.height * .2 && d.y < b.bottom) { into = +key.slice(1); slot = i; top = b.bottom + 1; left = b.left - rr.left + 22; break }
        if (d.y < b.top + b.height / 2) { slot = i; top = b.top - 6; left = b.left - rr.left; break }
        top = b.bottom + 4
      }
      d.drop = { lane: '', slot, into, onto }
      // the folder (or the strip) it would go into lights up
      els.forEach(el => { const hot = (into != null && el.dataset.skey === 'f' + into) || (onto != null && el.dataset.skey === 's' + onto); if (hot !== !!el.dataset.hot) { if (hot) el.dataset.hot = '1'; else delete el.dataset.hot } })
      if (m && onto != null) m.style.display = 'none'
      else if (m) { if (m.className !== 'strip-mark h') m.className = 'strip-mark h'; m.style.transform = `translate(${rr.left + Math.max(12, left)}px, ${top}px)`; m.style.width = rr.width - 12 - Math.max(12, left) + 'px'; m.style.height = ''; m.style.display = 'block' }
    } else if (d.kind === 'lane' && state.current.nested) {
      // a series whose frames hold frames: the rows of the tree (frames and headings of frames); the line shows the
      // level the frame goes to (indented: inside that heading's frame; full width: the top level)
      const rows = Array.from(root.current?.querySelectorAll<HTMLElement>('section.lane[data-lane^="f"]:not(.maybe), .strip-group[data-fgroup]') || [])
      const me = +d.from.slice(1)
      const fid = (el: HTMLElement) => el.dataset.fgroup ? +el.dataset.fgroup : +el.dataset.lane!.slice(1)
      let before: number | null = null, top = 0, left = 12, onto: number | null = null
      for (const el of rows) {
        const b = el.getBoundingClientRect(), id = fid(el)
        const h = el.dataset.fgroup ? b : el.querySelector<HTMLElement>('.lane-h')?.getBoundingClientRect() || b
        if (id !== me && d.y > h.top + h.height * .25 && d.y < h.bottom + 4) { onto = id; break }
        if (d.y < b.top + b.height / 2) { before = id; top = b.top - 6; left = Math.max(12, b.left - rr.left); break }
        top = b.bottom + 4
      }
      if (before == null && onto == null) left = 12
      rows.forEach(el => { const hot = onto != null && fid(el) === onto; if (hot !== !!el.dataset.hot) { if (hot) el.dataset.hot = 'frame'; else delete el.dataset.hot } })
      d.drop = { lane: '', slot: 0, onto, before }
      if (m && onto != null) m.style.display = 'none'
      else if (m) { if (m.className !== 'strip-mark h') m.className = 'strip-mark h'; m.style.transform = `translate(${rr.left + left}px, ${top}px)`; m.style.width = rr.width - 12 - left + 'px'; m.style.height = ''; m.style.display = 'block' }
    } else if (d.kind === 'lane') {
      const secs = sections()
      let slot = secs.length, top = 0
      for (let i = 0; i < secs.length; i++) { const b = secs[i].getBoundingClientRect(); if (d.y < b.top + b.height / 2) { slot = i; top = b.top - 6; break } top = b.bottom + 4 }
      const lim = isFolder ? secs.length : state.current.lanes.filter(l => l.frame && !l.maybe).length  // a series' frames come before "Outside" and the maybes
      if (slot > lim && lim > 0) { slot = lim; top = secs[lim - 1].getBoundingClientRect().bottom + 4 }
      // a linked series: the middle of another frame's header (or of a heading of frames) puts the frame inside it
      let onto: number | null = null
      if (!isFolder && state.current.linked) {
        const heads = [...secs.filter(el => el.dataset.lane !== d.from && el.dataset.lane?.[0] === 'f' && !el.classList.contains('maybe')).map(el => ({ el, h: el.querySelector<HTMLElement>('.lane-h'), id: +el.dataset.lane!.slice(1) })),
          ...Array.from(root.current?.querySelectorAll<HTMLElement>('.strip-group[data-fgroup]') || []).map(el => ({ el, h: el, id: +el.dataset.fgroup! }))]
        for (const x of heads) {
          const hb = x.h?.getBoundingClientRect()
          if (hb && 'f' + x.id !== d.from && d.y > hb.top + hb.height * .25 && d.y < hb.bottom + 4) { onto = x.id; break }
        }
        heads.forEach(x => { const hot = onto != null && x.id === onto; if (hot !== !!x.el.dataset.hot) { if (hot) x.el.dataset.hot = 'frame'; else delete x.el.dataset.hot } })
      }
      d.drop = { lane: '', slot, onto }
      if (m && onto != null) m.style.display = 'none'
      else if (m) { if (m.className !== 'strip-mark h') m.className = 'strip-mark h'; m.style.transform = `translate(${rr.left + 12}px, ${top}px)`; m.style.width = rr.width - 24 + 'px'; m.style.height = ''; m.style.display = 'block' }
    } else {
      const nz = isFolder || state.current.linked ? root.current?.querySelector<HTMLElement>('.strip-new.main') : null
      if (nz) {
        const b = nz.getBoundingClientRect()
        const inZone = d.x >= b.left && d.x <= b.right && d.y >= b.top - 8 && d.y <= b.bottom + 8
        if (inZone !== !!nz.dataset.hot) { if (inZone) nz.dataset.hot = '1'; else delete nz.dataset.hot }
        if (inZone) {
          d.drop = { lane: '__new', slot: 0 }
          if (m) m.style.display = 'none'
          if (tip.current) {
            const text = `${d.ids.length > 1 ? d.ids.length + ' photos' : d.label} → a new ${isFolder ? 'strip' : 'frame'}`
            if (tip.current.textContent !== text) tip.current.textContent = text
            tip.current.style.transform = `translate(${Math.min(window.innerWidth - tip.current.offsetWidth - 8, d.x + 22)}px, ${d.y - 10}px)`
          }
          if (again) raf.current = requestAnimationFrame(frame)
          return
        }
      }
      let hit: HTMLElement | null = null, best = 1e9
      for (const row of rows()) {  // the lane the pointer is in, else the nearest one
        const b = row.parentElement!.getBoundingClientRect()
        const dist = d.y < b.top ? b.top - d.y : d.y > b.bottom ? d.y - b.bottom : 0
        if (dist < best) { best = dist; hit = row }
      }
      if (hit) {
        const b = hit.getBoundingClientRect()
        if (hit.scrollWidth > hit.clientWidth) {
          if (d.x < b.left + edge && hit.scrollLeft > 0) { hit.scrollLeft -= Math.ceil((b.left + edge - d.x) / 3); again = true }
          else if (d.x > b.right - edge && hit.scrollLeft < hit.scrollWidth - hit.clientWidth) { hit.scrollLeft += Math.ceil((d.x - b.right + edge) / 3); again = true }
        }
        const key = hit.dataset.row!
        const shown = state.current.shownOf.get(key) || []
        const { w, gap } = cellOf(hit)
        let slot: number, x: number, y = b.top
        if (hit.classList.contains('grid')) {  // photos in rows: the photo the pointer is before, line by line
          const cells = [...hit.querySelectorAll<HTMLElement>('.sth')]
          slot = cells.length
          x = b.left
          for (let i = 0; i < cells.length; i++) {
            const r = cells[i].getBoundingClientRect()
            if (d.y < r.top || (d.y <= r.bottom && d.x < r.left + r.width / 2)) { slot = i; x = r.left - gap / 2 - 2; y = r.top; break }
            x = r.right + gap / 2 - 2; y = r.top
          }
        } else {
          slot = slotAt(d.x - b.left + hit.scrollLeft, w, shown.length)
          x = b.left - hit.scrollLeft + slot * w - gap / 2 - 2
        }
        d.drop = { lane: key, slot }
        if (m) {
          const box = hit.querySelector<HTMLElement>('.box')
          if (m.className !== 'strip-mark') m.className = 'strip-mark'
          m.style.width = ''; m.style.height = (box ? box.offsetHeight : 64) + 'px'
          m.style.transform = `translate(${Math.max(b.left - 3, Math.min(b.right - 1, x))}px, ${y}px)`
          m.style.display = 'block'
        }
        if (tip.current) {
          const lane = state.current.lanes.find(l => l.key === key)
          const to = lane?.maybe || state.current.sorted || state.current.filtered ? null : numAtSlot(shown, d.ids, slot, isFolder ? 0 : (state.current.lanes.slice(0, state.current.lanes.findIndex(l => l.key === key)).reduce((n, l) => n + (l.maybe ? 0 : (state.current.shownOf.get(l.key) || []).filter(p => !p.hidden && !d.ids.includes(p.id)).length), 0)))
          const where = key !== d.from && lane ? ` in ${lane.label}` : ''
          const text = d.ids.length > 1 ? `${d.ids.length} photos → ${to ? num2(to) : lane?.label}${to ? where : ''}`
            : `${d.label} · ${d.num ? num2(d.num) + ' → ' : '→ '}${to ? num2(to) : lane?.label}${to ? where : ''}`
          if (tip.current.textContent !== text) tip.current.textContent = text
          tip.current.style.transform = `translate(${Math.min(window.innerWidth - tip.current.offsetWidth - 8, d.x + (d.touch ? -40 : 22))}px, ${d.y + (d.touch ? -96 : -10)}px)`
        }
      }
    }
    if (again) raf.current = requestAnimationFrame(frame)
  }
  const tick = () => { if (!raf.current) raf.current = requestAnimationFrame(frame) }

  const startDrag = (kind: 'photos' | 'lane', id: number | string, x: number, y: number, touch: boolean) => {
    const st = state.current
    const g = ghost.current
    if (kind === 'lane') {
      const grp = isFolder && String(id)[0] === 'f' ? (data?.groups || []).find(x => 'f' + x.id === id) : undefined  // a group heading: the subfolder moves
      const fgrp = !isFolder && String(id)[0] === 'h' ? (data?.fgroups || []).find(x => 'h' + x.id === id) : undefined  // a heading of frames: that frame moves
      const lane = st.lanes.find(l => l.key === id)
      if ((!lane && !grp && !fgrp) || !g) return
      const key = grp ? 'f' + grp.id : fgrp ? 'h' + fgrp.id : lane!.key, label = grp ? grp.name : fgrp ? fgrp.label : lane!.label
      drag.current = { kind, ids: [], from: key, label, num: null, x, y, drop: null, touch }
      g.className = 'strip-ghost lane'; g.textContent = label
      root.current?.querySelector(grp ? `.strip-group[data-skey="${key}"]` : fgrp ? `.strip-group[data-fgroup="${fgrp.id}"]` : `section.lane[data-lane="${key}"]`)?.setAttribute('data-moving', '1')
    } else {
      const pid = id as number
      const p = st.byId.get(pid)
      if (!p || !g) return
      let ids = st.sel.includes(pid) ? selectionIds(st.all.map(q => q.id), st.selHere) : [pid]
      if (!st.sel.includes(pid)) { s.setSel([pid]); anchor.current = pid }
      ids = ids.filter(i => st.byId.has(i))
      drag.current = { kind, ids, from: st.laneOf.get(pid) || '', label: p.filename, num: p.num ?? null, x, y, drop: null, touch }
      const src = root.current?.querySelector<HTMLElement>(`.sth[data-id="${pid}"] .box`)
      g.className = 'strip-ghost'
      g.innerHTML = ''
      if (src) {
        const c = src.cloneNode(true) as HTMLElement
        c.style.width = src.offsetWidth + 'px'; c.style.height = src.offsetHeight + 'px'
        g.appendChild(c)
      }
      if (ids.length > 1) { const b = document.createElement('span'); b.className = 'count'; b.textContent = String(ids.length); g.appendChild(b) }
      // the empty place it came from (an attribute of its own: React rewrites the class when the selection changes)
      for (const i of ids) root.current?.querySelector(`.sth[data-id="${i}"]`)?.setAttribute('data-moving', '1')
      if (tip.current) { tip.current.textContent = ''; tip.current.style.display = 'block' }
    }
    g.style.display = 'block'
    root.current?.setAttribute('data-dragging', '1')
    setLifted(true); setLiftedPhotos(kind === 'photos')
    if (touch) try { navigator.vibrate?.(12) } catch { /* ignore */ }
    tick()
  }
  const endDrag = (commit: boolean) => {
    cancelAnimationFrame(raf.current)
    if (commit && drag.current) frame()  // where the pointer is now, not where it was at the last drawn frame
    const d = drag.current
    drag.current = null
    cancelAnimationFrame(raf.current); raf.current = 0
    for (const el of [ghost.current, mark.current, tip.current]) if (el) el.style.display = 'none'
    root.current?.removeAttribute('data-dragging')
    root.current?.querySelectorAll('[data-moving]').forEach(el => el.removeAttribute('data-moving'))
    root.current?.querySelectorAll<HTMLElement>('[data-hot]').forEach(el => { delete el.dataset.hot })
    setLifted(false); setLiftedPhotos(false)
    if (!d || !commit || !d.drop) return
    const st = state.current
    if (d.drop.lane === '__new') { setNaming({ folder: target.id, ids: d.ids, ext: !!d.ext }); return }  // named in place, then made
    if (d.ext) { dropIn(d.ids, d.drop.lane, d.drop.slot); return }
    if (d.kind === 'lane' && isFolder && d.drop.onto != null) {  // dropped on another strip: both in a folder (one undo step)
      const onto = d.drop.onto
      api.stripNest(target.id, d.from, onto).then(r => {
        undoS.current.push(r.undo); redoS.current = []; setHist(h => h + 1)
        s.toast(`In the folder “${r.name}”`, { label: 'Undo', run: () => stripStep('undo') })
        s.reloadSeries(); s.reloadTags(); load(); told()
      }).catch(e => { s.toast(e.message); load() })
      return
    }
    if (d.kind === 'lane' && isFolder) {  // a series or a subfolder to another place in the tree (the server moves frames and tags)
      const els = srows(), key = d.from, id = +key.slice(1)
      const el = d.drop.into == null ? els[d.drop.slot] : undefined
      const parent = d.drop.into != null ? d.drop.into : el ? +(el.dataset.parent || target.id) : target.id
      const before = el ? el.dataset.skey! : null
      if (before === key) return
      const own = els.findIndex(x => x.dataset.skey === key), ownParent = own >= 0 ? +(els[own].dataset.parent || target.id) : null
      if (key[0] === 'f' && folderSubtree(s.seriesFolders, id).has(parent)) return  // (not into itself)
      if (key[0] === 's' && d.drop.into == null && ownParent === parent && d.drop.slot === own + 1) return  // dropped where it is
      const bs = before && before[0] === 's' ? +before.slice(1) : null, bf = before && before[0] === 'f' ? +before.slice(1) : null
      const p = snapshot().then(() => key[0] === 'f' ? api.folderMove(id, parent, bs, bf) : api.seriesMove(id, parent, bs, bf))
      p.then(() => { s.reloadSeries(); if (ownParent !== parent) s.reloadTags(); load(); told() }).catch(e => { s.toast(e.message); load() })
      return
    }
    if (d.kind === 'lane' && d.drop.onto != null) {  // a frame dropped on another frame: inside it on the board (one undo step)
      const into = d.drop.onto
      api.stripFrames(target.id, { op: 'nest', frame: +d.from.slice(1), into }).then(r => {
        setData(r); undoS.current.push(r.undo); redoS.current = []; setHist(h => h + 1)
        s.toast('Inside the frame on the board', { label: 'Undo', run: () => stripStep('undo') })
        told()
      }).catch(e => { s.toast(e.message); load() })
      return
    }
    if (d.kind === 'lane' && st.nested) {  // frames of frames: to its place in the tree (in or out of a frame), on the board too
      const frame = +d.from.slice(1), before = d.drop.before ?? null
      if (before === frame) return
      api.stripFrames(target.id, { op: 'move', frame, before, into: null }).then(r => {
        setData(r); undoS.current.push(r.undo); redoS.current = []; setHist(h => h + 1)
        told()
      }).catch(e => { s.toast(e.message); load() })
      return
    }
    if (d.kind === 'lane') {
      const keys = st.lanes.map(l => l.key), i = keys.indexOf(d.from)
      const rest = keys.filter(k => k !== d.from)
      const at = d.drop.slot > i ? d.drop.slot - 1 : d.drop.slot
      rest.splice(at, 0, d.from)
      if (rest.every((k, j) => k === keys[j]) || !data) return
      const order = rest.map(k => st.lanes.find(l => l.key === k)!)
      if (!folder) {  // the frames of a single series: the server moves the frame on the board to the matching place
        const next = order.find((l, j) => j > at && l.frame && !l.maybe)
        const id = ++req.current
        setData({ ...data, lanes: renumber(order, false) })
        snapshot().then(() => api.seriesLanes(target.id, d.from, next ? next.key : null)).then(r => { if (id === req.current) setData(r); told() }).catch(e => { s.toast(e.message); load() })
        return
      }
      setData({ ...data, lanes: order })
      snapshot().then(() => api.seriesOrder(folder.id, order.map(l => l.series!.id))).then(() => { s.reloadSeries(); load(); told() }).catch(e => { s.toast(e.message); load() })
      return
    }
    const shown = (st.shownOf.get(d.drop.lane) || []).map(p => p.id)
    const same = d.ids.every(i => st.laneOf.get(i) === d.drop!.lane)
    if (st.sorted) {  // no places to drop on: only to another lane, at its end
      if (same) s.toast('The strip is sorted, so photos have no place to drop on. Go back to the series order to arrange them.')
      else apply(d.ids, d.drop.lane, null)
      return
    }
    const { before, noop } = dropBefore(shown, d.ids, d.drop.slot, same)
    if (!noop) apply(d.ids, d.drop.lane, before)
  }
  // photos from outside the strip (the photo panel, the phone's tray) into a lane at a place, or into a new series
  const dropIn = async (ids: number[], laneKey: string, slot: number | null) => {
    if (laneKey === '__new') { setNaming({ folder: target.id, ids, ext: true }); return }
    const st = state.current
    const lane = st.lanes.find(l => l.key === laneKey)
    if (!lane || !ids.length) return
    const shown = (st.shownOf.get(laneKey) || []).map(p => p.id)
    const before = slot == null || st.sorted ? null : dropBefore(shown, ids, slot, false).before
    const id = ++req.current
    try {
      await snapshot()
      const r = await api.tstripMove(target, ids, lane, before)
      if (id === req.current) setData(r)
      if (phone) s.setSel([])
      told(); s.reloadSeries(); s.reloadTags()
      onAdded?.(ids)
      s.toast(`${ids.length} photo${ids.length > 1 ? 's' : ''} added to ${lane.label}`)
    } catch (e: any) { s.toast(e.message); load() }
  }
  const startExternal = (ids: number[], label: string, from: HTMLElement | null, x: number, y: number, touch: boolean) => {
    const g = ghost.current
    if (!g || !ids.length || drag.current) return
    drag.current = { kind: 'photos', ids, from: '', label, num: null, x, y, drop: null, touch, ext: true }
    g.className = 'strip-ghost'
    g.innerHTML = ''
    if (from) {
      const c = from.cloneNode(true) as HTMLElement
      c.style.width = Math.min(from.offsetWidth, 120) + 'px'; c.style.height = Math.min(from.offsetHeight, 80) + 'px'
      g.appendChild(c)
    }
    if (ids.length > 1) { const b = document.createElement('span'); b.className = 'count'; b.textContent = String(ids.length); g.appendChild(b) }
    if (tip.current) { tip.current.textContent = ''; tip.current.style.display = 'block' }
    g.style.display = 'block'
    root.current?.setAttribute('data-dragging', '1')
    setLifted(true); setLiftedPhotos(true)
    tick()
  }
  if (ext) ext.current = {
    begin: startExternal,
    move: (x, y) => { if (drag.current?.ext) { drag.current.x = x; drag.current.y = y; tick() } },
    end: commit => { if (drag.current?.ext) endDrag(commit) },
  }
  useEffect(() => () => { if (ext) ext.current = null }, [])

  // ---- renaming in place: a series (in a folder), a frame (of a single series), the series itself (its one lane)
  const canRename = (l: Lane) => !!l.series || (!isFolder && (l.frame || l.key === 'all'))
  const rename = async (key: string, raw: string | null) => {
    setEditKey(null)
    const v = (raw || '').trim()
    if (key[0] === 'g') {  // a group heading: a subfolder
      const f = s.seriesFolders.find(x => x.id === +key.slice(1))
      if (!f || !v || v === f.name) return
      try { await api.folderRename(f.id, v); s.reloadSeries(); s.reloadTags(); load(); told() } catch (e: any) { s.toast(e.message) }
      return
    }
    if (key[0] === 'h') {  // a heading: a frame holding frames on this series' board
      const g = data?.fgroups?.find(x => x.id === +key.slice(1))
      if (!g || !v || v === g.label) return
      try { setData(await api.frameRename(target.id, g.id, v)); told() } catch (e: any) { s.toast(e.message); load() }
      return
    }
    const l = state.current.lanes.find(x => x.key === key)
    if (!l || !v || v === l.label || !data) return
    setData({ ...data, lanes: data.lanes.map(x => x.key === key ? { ...x, label: v } : x) })  // at once
    try {
      if (l.series || l.key === 'all') {
        await api.seriesRename(l.series ? l.series.id : target.id, v)
        s.reloadSeries(); s.reloadTags(); load()
      } else {
        const r = await api.frameRename(target.id, +key.slice(1), v)
        setData(r)
      }
      told()
    } catch (e: any) { s.toast(e.message); load() }
  }
  // the phone's tray: the photos picked in it (none picked: all of them) go to the end of a lane
  const trayPick = () => (traySel.length ? traySel.filter(i => trayIds.includes(i)) : trayIds)
  const trayAdd = async (key: string) => {
    const ids = trayPick()
    await dropIn(ids, key, null)
    tray.remove(ids); setTraySel([])
  }
  // a lane's frame on this view's board (a series' frame on a folder's board, or a frame of a single series)
  const laneOnBoard = (key: string) => {
    const l = (data?.lanes || []).find(x => x.key === key)
    if (!l) return
    setFocusKey(null)
    showFrameOnBoard(target, l.series ? { series: l.series.id } : +l.key.slice(1))
  }
  const acts = useRef<LaneActs>({ edit: () => {}, rename: () => {}, trayAdd: () => {}, focus: () => {}, onBoard: () => {} })
  acts.current.edit = setEditKey; acts.current.rename = rename; acts.current.trayAdd = trayAdd; acts.current.focus = setFocusKey; acts.current.onBoard = laneOnBoard
  const stableActs = useMemo<LaneActs>(() => ({ edit: k => acts.current.edit(k), rename: (k, v) => acts.current.rename(k, v), trayAdd: k => acts.current.trayAdd(k), focus: k => acts.current.focus(k), onBoard: k => acts.current.onBoard(k) }), [])
  useEffect(() => { if (!trayOn) { setTrayPhotos([]); return } api.get(trayIds).then(r => setTrayPhotos(r.items)).catch(() => {}) }, [trayOn, trayIds.join(',')])
  const trayPerDay = async () => {
    if (!folder) return
    const ids = trayPick()
    const days = byDay(trayPhotos.filter(p => ids.includes(p.id)))
    let made = 0
    for (const [day, group] of days) {
      const base = day ? new Date(day + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : 'No date'
      for (let k = 1; k <= 6; k++) {
        try { await api.seriesCreate(k === 1 ? base : `${base} (${k})`, group, folder.id); made++; break }
        catch (e: any) { if (k === 6 || !/exist|taken|already|unique/i.test(e.message)) { s.toast(e.message); break } }
      }
    }
    tray.remove(ids); setTraySel([])
    s.reloadSeries(); s.reloadTags(); load(); told()
    s.toast(`${made} new series in ${folder.name}, one per day`)
  }
  useBackLayer(lifted && phone, () => endDrag(false))

  // mouse and pen: press, move a little, and the photo (or the lane) comes along
  const press = useRef<{ kind: 'photos' | 'lane'; id: number | string; x: number; y: number; e: { ctrlKey: boolean; metaKey: boolean; shiftKey: boolean } } | null>(null)
  const lastClick = useRef<{ id: number; t: number } | null>(null)
  const targetOfEvent = (el: EventTarget | null): { kind: 'photos' | 'lane'; id: number | string } | null => {
    const t = el as HTMLElement | null
    const th = t?.closest?.<HTMLElement>('.sth')
    if (th) return { kind: 'photos', id: +th.dataset.id! }
    const grip = t?.closest?.<HTMLElement>('.lane-grip')
    return grip ? { kind: 'lane', id: grip.dataset.grip! } : null  // (a group heading's grip names its folder: "f<id>")
  }
  const onPointerDown = (e: React.PointerEvent) => {
    const touch = e.pointerType === 'touch'
    if (e.button !== 0) return
    const t = targetOfEvent(e.target)
    if (touch && t?.kind !== 'lane') return  // a finger on a photo: the long-press code below
    if (!t) { if (!(e.target as HTMLElement).closest('button, input, .smenu, .strip-tray')) s.setSel(s.sel.filter(id => !byId.has(id))); return }
    e.preventDefault()
    press.current = { ...t, x: e.clientX, y: e.clientY, e: { ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey } }
    // a finger on a lane's handle (touch-action: none, so the page never takes the gesture for a scroll): press and drag, or hold a moment
    let hold = 0
    const begin = (x: number, y: number) => { window.clearTimeout(hold); if (press.current && !drag.current) startDrag(press.current.kind, press.current.id, x, y, touch) }
    if (touch) { try { (e.target as Element).setPointerCapture?.(e.pointerId) } catch { /* ignore */ } hold = window.setTimeout(() => begin(e.clientX, e.clientY), GRIP_HOLD_MS) }
    const move = (ev: PointerEvent) => {
      const p = press.current
      if (!p) return
      if (!drag.current) {
        if (!gripDragStarts(ev.clientX - p.x, ev.clientY - p.y, 0, touch)) return
        begin(ev.clientX, ev.clientY)
        if (!drag.current) return
      }
      drag.current.x = ev.clientX; drag.current.y = ev.clientY
      tick()
    }
    const up = (ev: PointerEvent) => {
      window.clearTimeout(hold)
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up)
      const p = press.current
      press.current = null
      if (drag.current) { endDrag(ev.type === 'pointerup'); return }
      if (p?.kind === 'photos' && ev.type === 'pointerup') {
        const id = p.id as number, now = Date.now(), lc = lastClick.current
        if (lc && lc.id === id && now - lc.t < 400 && !p.e.ctrlKey && !p.e.shiftKey && !p.e.metaKey) { lastClick.current = null; openPhoto(id); return }
        lastClick.current = { id, t: now }
        pick(id, p.e)
      }
    }
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up)
  }

  // touch: press and hold lifts the photo (a short move before that is the lane scrolling, as usual)
  useEffect(() => {
    const el = root.current
    if (!el) return
    let timer = 0
    let t0: { kind: 'photos' | 'lane'; id: number | string; x: number; y: number; moved: boolean } | null = null
    let lastTap: { id: number; t: number } | null = null
    const start = (e: TouchEvent) => {
      if (e.touches.length !== 1) { window.clearTimeout(timer); t0 = null; if (drag.current) endDrag(false); return }
      const t = targetOfEvent(e.target)
      if (!t || t.kind === 'lane') return  // (a lane's handle is the pointer code's: onPointerDown)
      const p = e.touches[0]
      t0 = { ...t, x: p.clientX, y: p.clientY, moved: false }
      window.clearTimeout(timer)
      timer = window.setTimeout(() => { if (t0 && !t0.moved) startDrag(t0.kind, t0.id, t0.x, t0.y, true) }, 350)
    }
    const move = (e: TouchEvent) => {
      const p = e.touches[0]
      if (drag.current) {  // lifted: the finger moves the photo, not the page
        if (e.cancelable) e.preventDefault()
        drag.current.x = p.clientX; drag.current.y = p.clientY
        tick()
        return
      }
      if (t0 && Math.hypot(p.clientX - t0.x, p.clientY - t0.y) > 8) { t0.moved = true; window.clearTimeout(timer) }
    }
    const end = (e: TouchEvent) => {
      window.clearTimeout(timer)
      const was = t0
      t0 = null
      if (drag.current) { if (e.cancelable) e.preventDefault(); endDrag(e.type === 'touchend'); return }
      if (was && !was.moved && was.kind === 'photos' && e.type === 'touchend') {
        if (e.cancelable) e.preventDefault()  // no click after it
        const id = was.id as number, now = Date.now()
        // what a tap and a double tap do: Settings › Gestures (src/gestures.ts)
        if (lastTap && lastTap.id === id && now - lastTap.t < 350) {
          lastTap = null
          const g = gesture('strip.photo.double', true)
          if (g === 'fullscreen') openPhoto(id); else if (g === 'darktable') s.editInDarktable([id])
          return
        }
        lastTap = { id, t: now }
        const st = state.current, g = gesture('strip.photo.tap', true)
        if (g === 'fullscreen') { lastTap = null; openPhoto(id); return }
        if (g === 'select') s.setSel(st.sel.length === 1 && st.sel[0] === id ? [] : [id])
      }
    }
    const menu = (e: Event) => { if ((e.target as HTMLElement).closest?.('.sth, .lane-grip')) e.preventDefault() }  // no "save image" menu on a long press
    // the wheel moves a lane sideways while it can still go that way; at its end the page of lanes scrolls on
    const wheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return
      const row = (e.target as HTMLElement).closest?.<HTMLElement>('.srow')
      if (!row || row.scrollWidth <= row.clientWidth) return
      const max = row.scrollWidth - row.clientWidth
      if ((e.deltaY < 0 && row.scrollLeft <= 0) || (e.deltaY > 0 && row.scrollLeft >= max - 1)) return
      e.preventDefault()
      row.scrollLeft += e.deltaMode === 1 ? e.deltaY * 32 : e.deltaY
    }
    el.addEventListener('touchstart', start, { passive: true })
    el.addEventListener('touchmove', move, { passive: false })
    el.addEventListener('touchend', end, { passive: false })
    el.addEventListener('touchcancel', end, { passive: false })
    el.addEventListener('contextmenu', menu)
    el.addEventListener('wheel', wheel, { passive: false })
    return () => {
      window.clearTimeout(timer)
      el.removeEventListener('touchstart', start); el.removeEventListener('touchmove', move); el.removeEventListener('touchend', end)
      el.removeEventListener('touchcancel', end); el.removeEventListener('contextmenu', menu); el.removeEventListener('wheel', wheel)
    }
  }, [data != null])
  useEffect(() => () => cancelAnimationFrame(raf.current), [])

  // ---- "+ New strip": an empty series (or one with the photos dropped on the zone), named in place
  const newName = () => {
    const taken = new Set(s.series.map(x => x.name))
    if (!isFolder) return 'New frame'
    let n = 'New strip'
    for (let k = 2; taken.has(n); k++) n = 'New strip ' + k
    return n
  }
  const makeStrip = async (raw: string | null) => {
    const nm = naming
    setNaming(null)
    const v = (raw || '').trim()
    if (!nm || !v) return
    if (!isFolder) {  // a linked series: a new frame on its board (inside a frame when named in its heading)
      try {
        const r = await api.stripFrames(target.id, { op: 'new', label: v, into: nm.folder < 0 ? -nm.folder : null, ids: nm.ids, first: !nm.ids.length })
        setData(r); undoS.current.push(r.undo); redoS.current = []; setHist(h => h + 1)
        if (nm.ext) { tray.remove(nm.ids); onAdded?.(nm.ids) }
        if (phone) s.setSel([])
        s.toast(nm.ids.length ? `New frame “${v}” with ${nm.ids.length} photo${nm.ids.length > 1 ? 's' : ''}` : `New frame “${v}”`, { label: 'Undo', run: () => stripStep('undo') })
        told()
      } catch (e: any) { s.toast(e.message); load() }
      return
    }
    try {
      await snapshot()
      await api.seriesCreate(v, nm.ids, nm.folder)
      if (nm.ext) { tray.remove(nm.ids); onAdded?.(nm.ids) }
      if (phone) s.setSel([])
      s.toast(nm.ids.length ? `New strip “${v}” with ${nm.ids.length} photo${nm.ids.length > 1 ? 's' : ''}` : `New strip “${v}”`)
      s.reloadSeries(); s.reloadTags(); load(); told()
    } catch (e: any) { s.toast(e.message); load() }
  }
  const newStrip = (folderId: number, main = false) => naming?.folder === folderId && (main || !naming.ids.length)
    ? <div key={'new' + folderId} className={'strip-new-name' + (main ? '' : ' in')}><NameEdit value={newName()} label={isFolder ? 'Name of the new strip' : 'Name of the new frame'} onDone={makeStrip} /></div>
    : null
  useEffect(() => {
    if (!newReq) return
    setNaming({ folder: target.id, ids: [], ext: false })
    window.setTimeout(() => root.current?.querySelector('.strip-new-name:not(.in)')?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 60)
  }, [newReq])
  // a linked series: a new frame ("+ Add › New frame") is named at the top of the strip (it goes first on the board too)
  const topNew = !isFolder && naming?.folder === target.id && !naming.ids.length ? newStrip(target.id, true) : null
  // a strip or a folder as its own board
  const openAsBoard = (t: Target) => { try { localStorage.setItem('lpl.seriesmode.' + keyOf(t), 'board') } catch { /* ignore */ } ops.open(t) }
  // a frame of a linked series goes; its photos stay in the series (and on the board), inner frames stay
  const deleteFrame = async (fid: number, label: string, inner: number) => {
    const yes = await ops.ask({ title: `Delete the frame “${label}”?`, ok: 'Delete frame', danger: true,
      text: `Its photos stay in the series and on the board${inner ? `; the ${inner} frame${inner > 1 ? 's' : ''} inside it stay too` : ''}. Undo brings the frame back.` })
    if (!yes) return
    try {
      const r = await api.stripFrames(target.id, { op: 'delete', frame: fid, into: null })
      setData(r); undoS.current.push(r.undo); redoS.current = []; setHist(h => h + 1)
      s.toast(`Frame “${label}” deleted`, { label: 'Undo', run: () => stripStep('undo') })
      told()
    } catch (e: any) { s.toast(e.message); load() }
  }
  // "Edit in darktable" (docs/strip-edit-nest.md): exactly these photos, in strip order, with the full nested name
  const [editReq, setEditReq] = useState<Handoff | null>(null)
  const et = useEditTarget(true)
  const targetParts = target.kind === 'folder' ? folderPath(s.seriesFolders, target.id) : seriesParts(s.series, s.seriesFolders, target.id)
  const sendToDarktable = (ids: number[], title: string, series: number | null) => {
    const h = stripHandoff(ids, title, series)
    if (!h) return
    if (phone && !s.isLocal) setEditReq(h)
    else s.editInDarktable(h.ids, undefined, h.title)
  }
  const editItem = (ids: number[], title: string, series: number | null = null): MenuItem =>
    ({ label: 'Edit in darktable', disabled: !ids.length, onClick: () => sendToDarktable(ids, title, series) })
  /** a lane's place: a series of the folder ("Grecia/Atene/02"), or a frame of this series (its path through the frames) */
  const lanePlace = (l: Lane): string => {
    if (l.series) {
      const p = seriesParts(s.series, s.seriesFolders, l.series.id)
      return nestJoin(p.length ? p : [...targetParts, l.label])
    }
    if (l.key === 'all') return nestJoin(targetParts)
    const rows = data?.ftree || []
    const i = rows.findIndex(r => r.lane === l.key)
    const above = i >= 0 ? headingsAbove(rows, i).map(r => (data?.fgroups || []).find(g => g.id === r.frame)?.label) : []
    return nestJoin([...targetParts, ...above, l.label])
  }
  const laneEdit = (l: Lane): MenuItem => {
    const ids = idsOfLanes([l.key], shownOf)
    return editItem(ids, lanePlace(l), l.series ? l.series.id : l.key === 'all' && target.kind === 'series' ? target.id : null)
  }
  /** P9g: the selection's place: the lane its photos are in (the names they share when they lie in several), not the open
   *  folder or series; selPlace(["Grecia","Athens","Bnw","02"]) for photos of strip 02 opened from Grecia */
  const selPlace = (): string => {
    const keys = [...new Set(selHere.map(id => laneOf.get(id)).filter((k): k is string => !!k))]
    const places = keys.map(k => lanes.find(l => l.key === k)).filter((l): l is Lane => !!l).map(l => lanePlace(l).split('/'))
    if (!places.length) return nestJoin(targetParts) || name
    const common: string[] = []
    for (let i = 0; i < places[0].length && places.every(p => p[i] === places[0][i]); i++) common.push(places[0][i])
    return nestJoin(common) || nestJoin(targetParts) || name
  }
  /** a subfolder heading: every strip inside it, in the order shown */
  const groupIds = (fid: number): number[] => {
    const rows = data?.tree || []
    const i = rows.findIndex(r => r.folder === fid)
    const keys = (i >= 0 ? underHeading(rows, i) : []).filter(r => r.series != null).map(r => lanes.find(x => x.series?.id === r.series)?.key || '')
    return idsOfLanes(keys, shownOf)
  }
  const groupEdit = (fid: number): MenuItem => editItem(groupIds(fid), nestJoin(folderPath(s.seriesFolders, fid)))
  /** a frame holding frames (a single series' board) */
  const frameGroupIds = (gid: number): number[] => {
    const rows = data?.ftree || []
    const i = rows.findIndex(r => r.frame === gid)
    return idsOfLanes((i >= 0 ? underHeading(rows, i) : []).filter(r => r.lane != null).map(r => r.lane!), shownOf)
  }
  const frameGroupEdit = (gid: number, label: string): MenuItem => {
    const rows = data?.ftree || []
    const i = rows.findIndex(r => r.frame === gid)
    const keys = (i >= 0 ? underHeading(rows, i) : []).filter(r => r.lane != null).map(r => r.lane!)
    const above = i >= 0 ? headingsAbove(rows, i).map(r => (data?.fgroups || []).find(g => g.id === r.frame)?.label) : []
    return editItem(idsOfLanes(keys, shownOf), nestJoin([...targetParts, ...above, label]))
  }
  /** the phone: the lane's board link and grid, which have no buttons of their own there */
  const lanePhoneItems = (l: Lane): MenuItem[] => !phone ? [] : [
    ...(l.frame && (l.series || l.key[0] === 'f') ? [{ label: `Show on the board${linked ? ' (linked)' : ''}`, onClick: () => laneOnBoard(l.key) }] : []),
    ...((shownOf.get(l.key) || []).length ? [focusKey === l.key ? { label: 'Back to the strips', onClick: () => setFocusKey(null) } : { label: 'Show as a grid', onClick: () => setFocusKey(l.key) }] : []),
  ]
  const laneDownload = (l: Lane): MenuItem => ops.downloadIdsItem(idsOfLanes([l.key], shownOf), lanePlace(l),
    l.series ? `the series “${l.label}”` : l.key === 'all' ? `the whole ${isFolder ? 'folder' : 'series'}` : l.frame ? `only the frame “${l.label}”` : `only “${l.label}”`)
  const laneMenu = (l: Lane): MenuItem[] | null => {
    const head = [laneEdit(l), laneDownload(l), ...lanePhoneItems(l)]
    if (!l.series) {
      const items: MenuItem[] = [...head]
      if (!phone && l.frame && l.key[0] === 'f') items.push({ label: 'Show on the board', onClick: () => laneOnBoard(l.key) })
      if (canRename(l) && l.key !== 'all') items.push({ label: 'Rename frame', onClick: () => setEditKey(l.key) })
      if (l.frame && l.key[0] === 'f' && linked) items.push({ label: 'Delete frame', danger: true, onClick: () => { deleteFrame(+l.key.slice(1), l.label, 0) } })
      return items.length ? items : null
    }
    const x = s.series.find(y => y.id === l.series!.id)
    if (!x) return null
    const others = buildTree(s.series, s.seriesFolders).folders.filter(f => f.folder.id !== x.folder_id)
    return [
      ...head,
      ...(l.frame && !phone ? [{ label: `Show on ${name}'s board`, onClick: () => laneOnBoard(l.key) }] : []),
      { label: 'Open its own board', onClick: () => openAsBoard({ kind: 'series', id: x.id }) },
      { label: 'Open this series alone', onClick: () => ops.open({ kind: 'series', id: x.id }) },
      { label: 'Rename', onClick: () => setEditKey(l.key) },
      { label: 'Colour', swatches: { value: l.color, pick: c => ops.colorSeries(x, c) } },
      { label: 'Move to folder…', sub: [{ label: 'Top level (out of the folder)', onClick: () => ops.moveSeries(x, null) }, ...others.map(f => ({ label: '\u2003'.repeat(f.depth) + f.folder.name, onClick: () => ops.moveSeries(x, f.folder.id) }))] },
      { label: 'Delete series', danger: true, onClick: () => { ops.deleteSeries(x) } },
    ]
  }
  const groupMenu = (g: GroupInfo): MenuItem[] => {
    const f = s.seriesFolders.find(x => x.id === g.id)
    if (!f) return []
    return [
      groupEdit(f.id),
      ops.downloadIdsItem(groupIds(f.id), nestJoin(folderPath(s.seriesFolders, f.id)), `the folder “${f.name}”`),
      { label: 'Open as board', onClick: () => openAsBoard({ kind: 'folder', id: f.id }) },
      { label: 'Open this folder alone', onClick: () => ops.open({ kind: 'folder', id: f.id }) },
      { label: 'New strip here', onClick: () => { if (folded.includes(f.id)) fold(f.id); setNaming({ folder: f.id, ids: [], ext: false }) } },
      { label: `New series in ${f.name}`, onClick: () => { ops.newSeries(f) } },
      { label: `New folder in ${f.name}`, onClick: () => { ops.newFolder(f) } },
      { label: 'Rename', onClick: () => setEditKey('g' + g.id) },
      { label: 'Colour', swatches: { value: g.color, pick: c => { api.folderColor(f.id, c).then(() => ops.done()).catch(e => ops.fail(e)) } } },
      { label: 'Delete folder', danger: true, onClick: () => { ops.deleteFolder(f) } },
    ]
  }
  const linked = !!data?.linked
  const groups = data?.groups || []
  const sel = new Set(s.sel)
  const where = isFolder ? name : 'this series'
  return (
    <div className={'strip' + (phone ? ' phone' : '')} ref={root} onPointerDown={onPointerDown}>
      {!data && <div className="muted" style={{ padding: 20 }}>Loading…</div>}
      {(() => {
        const row = (l: Lane, depth = 0, grid = false) => {
          const shown = shownOf.get(l.key) || []
          return <LaneRow key={l.key} of={filtered ? (showHidden ? l.photos : l.photos.filter(p => !p.hidden)).length || undefined : undefined} grid={grid} lane={l} shown={shown} selKey={shown.filter(p => sel.has(p.id)).map(p => p.id).join(',')} foundKey={found.size ? shown.filter(p => found.has(p.id)).map(p => p.id).join(',') : ''} folder={isFolder} linked={linked} depth={depth}
            canReorder={isFolder ? lanes.length > 1 || groups.length > 0 : linked && l.frame && !l.maybe && lanes.filter(x => x.frame && !x.maybe).length > 1} phone={phone} menu={laneMenu(l)}
            editing={editKey === l.key} canRename={canRename(l)} act={stableActs} trayN={trayOn ? trayPick().length : 0} />
        }
        const focused = focusKey ? lanes.find(l => l.key === focusKey) : undefined
        if (focused) return [
          <div key="focus-bar" className="strip-focus row">
            <button type="button" className="btn" onClick={() => setFocusKey(null)} aria-label={`Back to all of ${name}`}>‹ {isFolder || lanes.length > 1 ? `All of ${name}` : 'Row'}</button>
            <span className="small muted grow">{focused.label} as a grid · double-tap a photo for full screen</span>
          </div>,
          row(focused, 0, true),
        ]
        if (!isFolder && data?.ftree?.length) {
          // a series' board with frames inside frames: the same nesting, a frame holding frames as a heading that folds
          const out: React.ReactNode[] = [topNew]
          let hide = -1
          const open: { id: number; depth: number; label: string }[] = []
          const close = (depth: number) => {
            while (open.length && open[open.length - 1].depth >= depth) {
              const o = open.pop()!
              void o  // (a new frame is named first in its holder, under the heading: see below)
            }
          }
          for (const e of data.ftree) {
            if (hide >= 0 && e.depth > hide) continue
            hide = -1
            close(e.depth)
            if (e.lane != null) { const l = lanes.find(x => x.key === e.lane); if (l) out.push(row(l, e.depth)); continue }
            const g = (data.fgroups || []).find(x => x.id === e.frame)
            if (!g) continue
            const fk = -g.id   // folded headings are remembered by number: frames as negatives, folders positive
            const isFolded = folded.includes(fk)
            if (isFolded) hide = e.depth
            else open.push({ id: g.id, depth: e.depth, label: g.label })
            out.push(
              <div key={'h' + g.id} className={'strip-group' + (isFolded ? ' folded' : '')} role="group" aria-label={`Frame ${g.label}`} data-depth={e.depth} data-fgroup={g.id}
                style={{ marginLeft: e.depth * (phone ? 10 : 22), ...(g.color ? { borderColor: hexA(g.color, .6), background: hexA(g.color, .1) } : {}) }}>
                {linked && <button type="button" className="lane-grip" data-grip={'h' + g.id} aria-label={`${phone ? 'Hold and drag' : 'Drag'} to move the frame ${g.label} with the frames in it`}><Grip /></button>}
                <button type="button" className="sg-fold" aria-expanded={!isFolded} aria-label={`${isFolded ? 'Unfold' : 'Fold'} ${g.label}`} onClick={() => fold(fk)}>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ transform: isFolded ? 'none' : 'rotate(90deg)', transition: 'transform .12s' }}><path d="M9 6l6 6-6 6" /></svg>
                </button>
                {editKey === 'h' + g.id
                  ? <NameEdit value={g.label} label={`New name for the frame ${g.label}`} onDone={v => rename('h' + g.id, v)} />
                  : <><span className={'sg-name display' + (phone ? ' tap' : '')} onDoubleClick={() => setEditKey('h' + g.id)} onClick={phone ? () => setEditKey('h' + g.id) : undefined} title="Double-click to rename">{g.label}</span>
                    {!phone && <button type="button" className="lane-ren" aria-label={`Rename the frame ${g.label}`} title={phone ? `Rename ${g.label}` : 'Rename (or double-click the name)'} onClick={() => setEditKey('h' + g.id)}><Pencil /></button>}</>}
                <span className="lane-n">{phone ? `${g.frames} · ${g.count}` : `${g.frames} frame${g.frames === 1 ? '' : 's'} · ${g.count} photo${g.count === 1 ? '' : 's'}`}</span>
                <div className="grow" />
                <MenuButton label={linked ? `More for the frame ${g.label}: edit in darktable, open as board, new frame, delete` : `More for the frame ${g.label}: edit in darktable, rename`} className="smore lane-more" items={[
                  frameGroupEdit(g.id, g.label),
                  ops.downloadIdsItem(frameGroupIds(g.id), nestJoin([...targetParts, g.label]), `the frame “${g.label}” with its frames`),
                  ...(linked ? [{ label: 'Open as board', onClick: () => showFrameOnBoard(target, g.id) },
                    { label: 'New frame here', onClick: () => { if (folded.includes(fk)) fold(fk); setNaming({ folder: -g.id, ids: [], ext: false }) } }] : []),
                  { label: 'Rename', onClick: () => setEditKey('h' + g.id) },
                  ...(linked ? [{ label: 'Delete frame', danger: true, onClick: () => { deleteFrame(g.id, g.label, g.frames) } }] : []),
                ]} />
              </div>, newStrip(-g.id))
          }
          close(-1)
          return out
        }
        if (!isFolder) return [topNew, ...lanes.map(l => row(l))]
        if (!data?.tree || !groups.length) return lanes.map(l => row(l))
        // a folder with subfolders: each subfolder's lanes together under a heading that folds, indented per depth
        const out: React.ReactNode[] = []
        let hide = -1  // rows deeper than this are inside a folded group
        // an open subfolder ends with its own "+ New strip" (not a row of the tree: dragging lanes passes it by)
        const open: { id: number; depth: number; name: string }[] = []
        const close = (depth: number) => {
          while (open.length && open[open.length - 1].depth >= depth) {
            const o = open.pop()!
            out.push(newStrip(o.id) || <button key={'new' + o.id} type="button" className="strip-new in" style={{ marginLeft: (o.depth + 1) * (phone ? 10 : 22) }}
              onClick={() => setNaming({ folder: o.id, ids: [], ext: false })}>+ New strip in {o.name}</button>)
          }
        }
        for (const e of data.tree) {
          if (hide >= 0 && e.depth > hide) continue
          hide = -1
          close(e.depth)
          if (e.series != null) { const l = lanes.find(x => x.series?.id === e.series); if (l) out.push(row(l, e.depth)); continue }
          const g = groups.find(x => x.id === e.folder)
          if (!g) continue
          const isFolded = folded.includes(g.id)
          if (isFolded) hide = e.depth
          else open.push({ id: g.id, depth: e.depth, name: g.name })
          out.push(
            <div key={'g' + g.id} className={'strip-group' + (isFolded ? ' folded' : '')} role="group" aria-label={`Folder ${g.name}`} data-skey={'f' + g.id} data-parent={g.parent_id ?? undefined} data-depth={e.depth}
              style={{ marginLeft: e.depth * (phone ? 10 : 22), ...(g.color ? { borderColor: hexA(g.color, .6), background: hexA(g.color, .1) } : {}) }}>
              <button type="button" className="lane-grip" data-grip={'f' + g.id} aria-label={`${phone ? 'Hold and drag' : 'Drag'} to move the folder ${g.name}`}><Grip /></button>
              <button type="button" className="sg-fold" aria-expanded={!isFolded} aria-label={`${isFolded ? 'Unfold' : 'Fold'} ${g.name}`} onClick={() => fold(g.id)}>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ transform: isFolded ? 'none' : 'rotate(90deg)', transition: 'transform .12s' }}><path d="M9 6l6 6-6 6" /></svg>
              </button>
              <span className="sg-icon" style={g.color ? { color: g.color } : undefined}><FolderIcon size={16} /></span>
              {editKey === 'g' + g.id
                ? <NameEdit value={g.name} label={`New name for the folder ${g.name}`} onDone={v => rename('g' + g.id, v)} />
                : <><span className={'sg-name display' + (phone ? ' tap' : '')} onDoubleClick={() => setEditKey('g' + g.id)} onClick={phone ? () => setEditKey('g' + g.id) : undefined} title="Double-click to rename">{g.name}</span>
                  {!phone && <button type="button" className="lane-ren" aria-label={`Rename the folder ${g.name}`} title={phone ? `Rename ${g.name}` : 'Rename (or double-click the name)'} onClick={() => setEditKey('g' + g.id)}><Pencil /></button>}</>}
              <span className="lane-n">{phone ? `${g.series_count} · ${g.count}` : `${g.series_count} series · ${g.count} photo${g.count === 1 ? '' : 's'}`}</span>
              <div className="grow" />
              <MenuButton label={`More for the folder ${g.name}: open, rename, colour, new series, delete`} items={groupMenu(g)} className="smore lane-more" />
            </div>)
        }
        close(-1)
        return out
      })()}
      {data && (isFolder || (linked && (liftedPhotos || naming?.ids.length))) && !focusKey && (newStrip(target.id, true) || (
        <button type="button" className={'strip-new main' + (liftedPhotos ? ' drop' : '')} onClick={() => setNaming({ folder: target.id, ids: [], ext: false })}>
          {isFolder ? (liftedPhotos ? 'Drop here for a new strip' : `+ New strip in ${name}`) : liftedPhotos ? 'Drop here for a new frame' : '+ New frame'}</button>))}
      {data && !isFolder && !laneIds.length && <div className="muted" style={{ padding: '6px 2px' }}>No photos in this series yet. “+ Add photos” brings them in.</div>}
      {data && !(phone && (selHere.length > 0 || trayOn || tipOff)) && (
        <div className="strip-hint">
          {phone
            // one short line, and × puts it away for good (on this device)
            ? <><span className="grow ellipsis">Hold to drag · double-tap: full screen</span>
                <button type="button" className="strip-hint-x" aria-label="Hide this tip" onClick={() => { setTipOff(true); try { localStorage.setItem('lpl.strip.tipOff', '1') } catch { /* ignore */ } }}>×</button></>
            : isFolder
              ? <>Drag a photo to change its place, or drop it in another lane to move it to that series. Drag a lane by its handle to reorder the series. {linked ? 'The board follows.' : 'The board is not linked: it stays as it is.'}</>
              : <>Drag a photo to change its place{lanes.length > 1 ? ', or drop it in another lane to move it to that frame' : ''}. {linked && lanes.filter(l => l.frame && !l.maybe).length > 1 ? 'Drag a frame by its handle to change the reading order. ' : ''}Ctrl or Shift selects several. {linked ? 'The board follows.' : data.folder ? `The board of ${data.folder.name} follows if it is linked.` : 'The board is not linked: it stays as it is.'}</>}
        </div>
      )}
      {selHere.length > 0 && !lifted && (
        <div className="strip-sel" role="toolbar" aria-label="Selected photos">
          {phone && <button className="strip-sel-x" aria-label="Clear the selection" onClick={() => s.setSel(s.sel.filter(id => !byId.has(id)))}>×</button>}
          <span className="small soft">{selHere.length} photo{selHere.length > 1 ? 's' : ''}</span>
          <button className="btn" title="Full screen (or double-tap / double-click a photo)" onClick={() => openFull(selectionIds(all.map(p => p.id), selHere)[0])}>{phone ? 'Full screen' : 'View full screen'}</button>
          {phone && !s.isLocal
            // the phone: one "Edit in darktable", the device picker first (this phone's app is one of the devices)
            ? (() => { const ids = selectionIds(all.map(p => p.id), selHere); return <EditOnDevice ids={ids} start={ids[0]} series={isFolder ? null : target.id} title={selPlace()} className="btn" label="Edit in darktable" /> })()
            : <button className="btn" onClick={() => s.editInDarktable(selectionIds(all.map(p => p.id), selHere), undefined, selPlace())}>Edit in darktable</button>}
          <button className="btn" title={`Hide from the library, the board and the strip (${keysOf('hide')[0] || 'no key'})`} onClick={toggleHidden}>{selHere.every(id => byId.get(id)?.hidden) ? 'Unhide' : 'Hide'}</button>
          <button className="btn" title={`Take out of ${where}; the files stay (${keysOf('boardDelete').join(', ') || 'no key'})`} onClick={removeSel}>Remove from series</button>
        </div>
      )}
      {phone && !selHere.length && !lifted && !s.toastMsg && (undoS.current.length > 0 || redoS.current.length > 0) && (
        <UndoBar className="strip-undo" canUndo={undoS.current.length > 0} canRedo={redoS.current.length > 0} onUndo={() => stripStep('undo')} onRedo={() => stripStep('redo')} />
      )}
      {trayOn && !lifted && (
        <div className="strip-tray" role="region" aria-label="Tray">
          <div className="row" style={{ gap: 8 }}>
            <span className="caps">Tray</span>
            <span className="small muted grow">{traySel.length ? `${traySel.length} of ${trayIds.length} picked` : `${trayIds.length} photo${trayIds.length > 1 ? 's' : ''}: tap “+ here” on a lane`}</span>
            <button className="btn" onClick={() => { tray.clear(); setTraySel([]) }}>Clear</button>
          </div>
          <div className="tray-row">
            {trayIds.map(id => { const p = trayPhotos.find(x => x.id === id); const on = traySel.includes(id)
              return <button key={id} type="button" className={'tray-th' + (on ? ' sel' : '')} aria-pressed={on} aria-label={p ? p.filename : 'photo'}
                onClick={() => setTraySel(on ? traySel.filter(x => x !== id) : [...traySel, id])}>{p && <img src={thumbUrl(p)} alt="" />}</button> })}
          </div>
          {isFolder && <div className="row wrap" style={{ gap: 6 }}>
            <button className="btn" onClick={() => onNewSeries?.(trayPick())}>{traySel.length ? 'New series from these' : 'New series from all'}</button>
            <button className="btn" onClick={trayPerDay}>One series per day</button>
          </div>}
        </div>
      )}
      {et.status}
      {editReq && <DeviceSheet current={et.target} send={false} onPick={key => { et.choose(key); const h = editReq; setEditReq(null); et.edit(key, h) }} onClose={() => setEditReq(null)} />}
      <div className="strip-ghost" ref={ghost} style={{ display: 'none' }} aria-hidden="true" />
      <div className="strip-mark" ref={mark} style={{ display: 'none' }} aria-hidden="true" />
      <div className="strip-tip" ref={tip} style={{ display: 'none' }} role="status" />
    </div>
  )
}
