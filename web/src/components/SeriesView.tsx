// SPDX-License-Identifier: GPL-3.0-or-later
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, LinkState, SeriesFolder, Target } from '../api'
import { DEFAULTS, useStore } from '../store'
import { buildTree, folderSubtree, keyOf, resolveTarget } from '../seriesnav'
import { bumpSeries, setPendingUndo, MenuButton, MenuItem, useSeriesOps } from '../seriesops'
import { useBackLayer } from '../back'
import { BoardView } from './Board'
import { ExtDrag, StripView } from './Strip'
import { StripSource } from './StripSource'
import { tray } from '../tray'
import { FolderIcon, LinkIcon, SeriesTree } from './SeriesTree'
import { AddPhotosDialog } from './AddPhotos'
import { getFindState, setFindState, useFindState } from '../find'
import { FindBox, SearchIcon } from './FindBox'
import { FilterIcon, SeriesFilterPanel } from './SeriesFilter'
import { EMPTY_SCOPE, isFiltered, isSorted, SERIES_SORT, useSeriesScope } from '../seriesfilter'
import { activeFilters, sortLabel } from '../phonelayout'
import { actionFor, keysOf } from '../shortcuts'
import { updatePreviews } from './RenderProgress'

// Full screen for the board or the strip: the app's tab bar, top bar, series list and inspector are hidden
// (class on <body>) and the browser goes full screen too when it allows it. The header row stays, so Board/Strip
// can still be switched. Leaving: the button, the shortcut, or the browser's own Esc.
function FullIcon({ on }: { on: boolean }) {
  return (
    <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {on ? <path d="M6 2v4H2M10 2v4h4M6 14v-4H2M10 14v-4h4" /> : <path d="M2 6V2h4M14 6V2h-4M2 10v4h4M14 10v4h-4" />}
    </svg>
  )
}

type Mode = 'board' | 'strip'
const BoardIcon = () => <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="4" width="8" height="6" rx="1" /><rect x="13" y="4" width="8" height="10" rx="1" /><rect x="3" y="12" width="8" height="8" rx="1" /><rect x="13" y="16" width="8" height="4" rx="1" /></svg>
const StripIcon = () => <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="5" width="5" height="5.5" rx="1" /><rect x="9.5" y="5" width="5" height="5.5" rx="1" /><rect x="16" y="5" width="5" height="5.5" rx="1" /><rect x="3" y="13.5" width="5" height="5.5" rx="1" /><rect x="9.5" y="13.5" width="5" height="5.5" rx="1" /><rect x="16" y="13.5" width="5" height="5.5" rx="1" /></svg>
function readMode(key: number): Mode {
  try { return localStorage.getItem('lpl.seriesmode.' + key) === 'strip' ? 'strip' : 'board' } catch { return 'board' }
}

const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`
const ORD = ['', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth']

/** "Link this board again": the board and the strip went apart while unlinked; which one wins, in plain words. */
function LinkDialog({ target, name, st, canUndo, onPick, onClose }: {
  target: Target; name: string; st: LinkState; canUndo: boolean; onPick: (mode: 'strip' | 'board') => void; onClose: () => void
}) {
  const s = useStore()
  useBackLayer(true, onClose)
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [])
  const folder = target.kind === 'folder'
  const free = st.free_frames || [], loose = st.loose || [], missing = st.missing_frames || []
  const quote = (xs: string[]) => xs.map(x => `“${x}”`).join(', ')
  const nf = st.new_folders || []
  let intro: string, a: string, b: string
  if (folder) {
    const parts = [
      free.length || missing.length ? `the board has ${plural(st.frames, 'frame')}, the strip has ${st.series} series` : '',
      st.moves ? `${plural(st.moves, 'photo')} ${st.moves === 1 ? 'lies' : 'lie'} in another series' frame` : '',
      st.refiled ? `${st.refiled} frame${st.refiled === 1 ? ' lies' : 's lie'} in another folder's group frame than in the tree` : '',
      nf.length ? `${quote(nf)} hold${nf.length === 1 ? 's' : ''} frames but ${nf.length === 1 ? 'is' : 'are'} no folder yet` : '',
      !free.length && !missing.length && !st.moves && st.reordered ? `the photos of ${plural(st.reordered!, 'series', 'series')} stand in another order on the board` : '',
    ].filter(Boolean)
    intro = `The board and the strip of ${name} no longer match: ${parts.join('; ') || 'they differ'}. Which one wins?`
    const fp = free.reduce((n, f) => n + f.photos, 0)
    a = 'One frame per series, photos placed in strip order.'
      + (free.length ? ` The frame${free.length > 1 ? 's' : ''} ${quote(free.map(f => f.label))} ${free.length > 1 ? 'are' : 'is'} removed${fp ? `; ${fp === 1 ? 'its photo goes' : `${free.length > 1 ? 'their' : 'its'} ${fp} photos go`} back to ${fp === 1 ? 'its series' : 'their series'}` : ''}.` : '')
      + (missing.length ? ` ${quote(missing)} get${missing.length === 1 ? 's' : ''} a frame.` : '')
      + (st.refiled || nf.length ? ' Group frames are rebuilt from the folder tree: every subfolder gets its frame around its series.' + (nf.length ? ` ${quote(nf)} ${nf.length === 1 ? 'is' : 'are'} removed.` : '') : '')
      + (loose.length ? ` ${plural(loose.length, 'photo')} on the board ${loose.length === 1 ? 'is' : 'are'} in no series (${loose.slice(0, 4).map(p => p.filename).join(', ')}${loose.length > 4 ? ', …' : ''}): ${loose.length === 1 ? 'it stays' : 'they stay'} on the board, outside the frames.` : '')
    b = 'Each frame becomes a series, photos in board order.'
      + (free.length ? ` ${quote(free.map(f => f.label))} become${free.length === 1 ? `s a ${ORD[st.series!] || 'new'} series` : ' new series'} in ${name}.` : '')
      + (st.moves ? ` ${plural(st.moves, 'photo')} change${st.moves === 1 ? 's' : ''} series (their tags follow).` : '')
      + (nf.length ? ` ${quote(nf)} become${nf.length === 1 ? 's a subfolder' : ' subfolders'} of ${name}.` : '')
      + (st.refiled ? ` ${st.refiled} series or folder${st.refiled === 1 ? '' : 's'} move${st.refiled === 1 ? 's' : ''} to the folder whose group frame ${st.refiled === 1 ? 'it lies' : 'they lie'} in (their tags follow).` : '')
      + (missing.length ? ` ${quote(missing)} get${missing.length === 1 ? 's' : ''} a frame.` : '')
  } else {
    intro = `The board and the strip of ${name} no longer match: ${plural(st.differs || 0, 'photo')} ${st.differs === 1 ? 'stands' : 'stand'} in another place. Which one wins?`
    a = `The photos are placed into the frame${st.frames === 1 ? '' : 's'} in strip order${st.frames > 1 ? ' (each frame keeps its number of photos, the last one takes the rest)' : ''}.`
    b = 'The order is read from the board: frame by frame, row by row, left to right.' + (st.maybe ? ` ${plural(st.maybe, 'photo')} in “maybe” frames ${st.maybe === 1 ? 'has' : 'have'} no place in the order.` : '')
  }
  const strip = <span className="lk-ic"><StripIcon /></span>, board = <span className="lk-ic"><BoardIcon /></span>
  return (
    <>
      <div className="backdrop" onClick={onClose} />
      <div className={(s.isMobile ? 'sheet' : 'dialog') + ' linkdlg'} role="dialog" aria-label="Link this board again">
        {s.isMobile && <span className="grab" />}
        <span className={'display' + (s.isMobile ? ' sheet-t' : '')} style={s.isMobile ? undefined : { fontSize: 19, fontWeight: 500 }}>Link this board again</span>
        <span className="soft" style={{ lineHeight: 1.5 }}>{intro}</span>
        <button type="button" className="lk-choice" onClick={() => onPick('strip')}>
          <span className="lk-how">{strip}<span className="lk-arrow">→</span>{board}</span>
          <span className="col" style={{ gap: 3 }}><b>Arrange the board from the strip</b><span className="small soft">{a}{canUndo ? ' Undo on the board brings the old layout back (unlinked again).' : ''}</span></span>
        </button>
        <button type="button" className="lk-choice" onClick={() => onPick('board')}>
          <span className="lk-how">{board}<span className="lk-arrow">→</span>{strip}</span>
          <span className="col" style={{ gap: 3 }}><b>Take the order from the board</b><span className="small soft">{b}{canUndo ? ' Undo on the board puts the old order, series and tags back (unlinked again).' : ''}</span></span>
        </button>
        <div className="row">
          <span className="small muted grow">After linking, board and strip change together.</span>
          <button type="button" className={'btn' + (s.isMobile ? ' big' : '')} onClick={onClose}>Keep it unlinked</button>
        </div>
      </div>
    </>
  )
}

const PlusIcon = () => <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M8 3v10M3 8h10" /></svg>

/** The Series view: a folder of series or a single series, as Board or Strip, with the link between the two. */
export function SeriesView() {
  const s = useStore()
  const ops = useSeriesOps()
  const phone = s.isMobile
  const target = useMemo(() => resolveTarget(s.boardSeries, s.series, s.seriesFolders), [s.boardSeries, s.series, s.seriesFolders])
  const key = target ? keyOf(target) : 0
  const [mode, setModeRaw] = useState<Mode>(() => readMode(key))
  const [boardSeen, setBoardSeen] = useState(mode === 'board')  // the board is made when first shown and then kept (its undo history lives in it)
  const [adding, setAdding] = useState(false)
  const [newStripReq, setNewStripReq] = useState(0)  // "+ Add › New strip": the strip names a new one in place
  const [dlg, setDlg] = useState<LinkState | null>(null)
  const [info, setInfo] = useState<{ hidden: number; maybe: number }>({ hidden: 0, maybe: 0 })
  const [busy, setBusy] = useState(false)
  // the left side in Strip mode: the series tree, or the photo panel to drag photos in from (remembered on this device)
  const [side, setSideRaw] = useState<'series' | 'photos' | 'filters'>(() => { try { const v = localStorage.getItem('lpl.strip.side'); return v === 'photos' || v === 'filters' ? v : 'series' } catch { return 'series' } })
  // the filters and sort of what is open: only what is shown, nothing in the series changes
  const [scope, setScope] = useSeriesScope(s.activeTab + ':' + key)
  const [shownN, setShownN] = useState<number | null>(null)   // photos the filters leave (null: no filter)
  const [sheet, setSheet] = useState(false)                   // phone: the filters sheet
  useBackLayer(phone && sheet, () => setSheet(false))
  const setSide = (v: 'series' | 'photos' | 'filters') => { setSideRaw(v); try { localStorage.setItem('lpl.strip.side', v) } catch { /* ignore */ } }
  const [members, setMembers] = useState<Map<number, string>>(new Map())
  const [srcRev, setSrcRev] = useState(0)
  const ext = useRef<ExtDrag | null>(null)
  // find a photo by name: the text stays when switching between board and strip; another series starts empty
  const { req: find } = useFindState()
  const setFind = (f: (r: typeof find) => typeof find) => setFindState({ req: f(getFindState().req) })
  const setFindCount = (c: Parameters<typeof setFindState>[0]['count']) => setFindState({ count: c })
  const [findOpen, setFindOpen] = useState(false)   // phone: the find row is open
  useEffect(() => { const m = readMode(key); setModeRaw(m); setBoardSeen(m === 'board'); setAdding(false); setSheet(false); setShownN(null); setDlg(null); setInfo({ hidden: 0, maybe: 0 }); setFind(f => ({ q: '', n: f.n, dir: 1 })); setFindCount(null); setFindOpen(false) }, [key])
  useBackLayer(phone && findOpen, () => { setFindOpen(false); setFind(f => ({ ...f, q: '' })) })
  // "Open as board" on a frame's lane: to the board, which then shows the frame
  useEffect(() => {
    const h = (e: Event) => { if (target && (e as CustomEvent).detail === target.kind + target.id) setMode('board') }
    window.addEventListener('lpl-series-board', h)
    return () => window.removeEventListener('lpl-series-board', h)
  })
  const setMode = (m: Mode) => { setModeRaw(m); if (m === 'board') setBoardSeen(true); try { localStorage.setItem('lpl.seriesmode.' + key, m) } catch { /* ignore */ } }

  // full screen (desktop): see FullIcon above
  const [full, setFull] = useState(false)
  const wentFull = useRef(false)          // the browser really went full screen for us
  const photoAt = useRef(0)               // when a photo's own full screen was last open (its Esc must not end ours)
  useEffect(() => { if (s.fullscreen) photoAt.current = Date.now() }, [s.fullscreen])
  const toggleFull = (on = !full) => {
    setFull(on)
    if (on) {
      if (!document.fullscreenElement) document.documentElement.requestFullscreen?.().then(() => { wentFull.current = true }).catch(() => {})
    } else {
      if (wentFull.current && document.fullscreenElement) document.exitFullscreen().catch(() => {})
      wentFull.current = false
    }
  }
  useEffect(() => {
    if (!full) return
    document.body.classList.add('sv-full')
    const onFs = () => {
      if (document.fullscreenElement || !wentFull.current) return
      wentFull.current = false
      if (Date.now() - photoAt.current > 1500 && !s.fullscreen) setFull(false)   // the browser's Esc ends it, unless it was closing a photo
    }
    document.addEventListener('fullscreenchange', onFs)
    return () => { document.body.classList.remove('sv-full'); document.removeEventListener('fullscreenchange', onFs) }
  }, [full, s.fullscreen])
  useEffect(() => () => { if (wentFull.current && document.fullscreenElement) document.exitFullscreen().catch(() => {}) }, [])
  useEffect(() => {
    if (phone) return
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (s.fullscreen || (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)))) return
      if (actionFor(e, ['board']) === 'seriesFull') { e.preventDefault(); toggleFull() }
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  })

  const folder = target?.kind === 'folder' ? s.seriesFolders.find(f => f.id === target.id) || null : null
  const series = target?.kind === 'series' ? s.series.find(x => x.id === target.id) || null : null
  const parent = series?.folder_id != null ? s.seriesFolders.find(f => f.id === series.folder_id) || null : null
  const name = folder?.name || series?.name || ''
  useEffect(() => { setFindState({ where: name }) }, [name])
  useEffect(() => () => setFindState({ where: '', count: null }), [])
  const linked = folder ? folder.linked : !!series?.linked
  // nested folders: the folders above what is open (the way back), and the top-level folder whose board a subfolder is on
  const crumbs = useMemo(() => {
    const out: SeriesFolder[] = []
    for (let f = s.seriesFolders.find(x => x.id === (folder ? folder.parent_id : series?.folder_id)), n = 0; f && n < 50; f = s.seriesFolders.find(x => x.id === f!.parent_id), n++) out.unshift(f)
    return out
  }, [folder, series, s.seriesFolders])
  const rootFolder = folder && crumbs.length ? crumbs[0] : folder
  const showHidden = !!s.filters.show_hidden

  const photosSide = !phone && side === 'photos' && mode === 'strip' && !!target
  const filterSide = !phone && side === 'filters' && !!target
  const filtOn = isFiltered(scope.filters), sortOn = isSorted(scope.sort) && mode === 'strip'
  const sideSeg = !phone && !!target && (
    <div className="seg ssrc-seg" role="group" aria-label="Left panel">
      <button className={!photosSide && !filterSide ? 'on' : ''} aria-pressed={!photosSide && !filterSide} onClick={() => setSide('series')}>Series</button>
      {mode === 'strip' && <button className={side === 'photos' ? 'on' : ''} aria-pressed={side === 'photos'} onClick={() => setSide('photos')}>Photos</button>}
      <button className={side === 'filters' ? 'on' : ''} aria-pressed={side === 'filters'} onClick={() => setSide('filters')}>Filters{filtOn || sortOn ? ' •' : ''}</button>
    </div>
  )
  const tree = !phone && (filterSide ? (
    <nav className="series-list filt" aria-label="Filters and sort">
      {sideSeg}
      <SeriesFilterPanel scope={scope} onScope={setScope} strip={mode === 'strip'} />
    </nav>
  ) : photosSide ? (
    <nav className="series-list wide" aria-label="Photos to add">
      {sideSeg}
      <StripSource target={target!} name={folder?.name || series?.name || ''} members={members} ext={ext} rev={srcRev} />
    </nav>
  ) : (
    <nav className="series-list" aria-label="Series">
      {sideSeg}
      <SeriesTree current={target} />
      <details className="st-help small muted">
        <summary>How the board works</summary>
        “+ Add photos” brings in whole folders or everything matching a rating, label, tag or date. Add a frame with the frame button on the left, double-click its name to rename it, drag it by its name bar or edges. Shift+1 shows everything, Shift+2 the selection, [ and ] jump between frames, and the frames button lists them all.
        <br /><br />Drag on empty space to select several things (Shift adds). Drag with the right or middle mouse button, or hold Space and drag, to move around; on a touch screen drag empty space with one finger and pinch with two to zoom. How the mouse, wheel and double-click behave is in Settings (⚙ at the top). Keys: V select, N note, A arrow, Delete takes what's selected off the board (change them with the keyboard button at the top). Double-click empty space for a note, an arrow to write on it.
      </details>
    </nav>
  ))

  if (!target || (!folder && !series)) {
    return (
      <div className="board-wrap">
        {tree}
        <div className="center">
          <div className="col" style={{ padding: 40, alignItems: 'flex-start' }}>
            <span className="display" style={{ fontSize: 20 }}>No series yet</span>
            <span className="muted">Select photos in the Library, then use “Add to series… → new series”; or start an empty one here and add photos to it.</span>
            <div className="row">
              <button className={'btn primary' + (phone ? ' big' : '')} onClick={() => ops.newSeries(null, s.sel)}>New series</button>
              <button className={'btn' + (phone ? ' big' : '')} onClick={() => ops.newFolder()}>New folder</button>
              <button className={'btn' + (phone ? ' big' : '')} onClick={ops.importMiro}>Import from Miro…</button>
            </div>
          </div>
        </div>
        {ops.node}
      </div>
    )
  }

  const changed = () => { s.reloadSeries(); s.reloadTags(); bumpSeries() }
  const toggleLink = async () => {
    if (busy || parent) return
    setBusy(true)
    try {
      if (linked) {
        await api.tlinkSet(target, false)
        s.toast(folder ? 'Board not linked: frames are only visual groups now, the strip keeps the order.' : 'Board not linked: the strip keeps the order now.')
        changed()
      } else {
        const st = await api.tlink(target)
        if (st.same) { await api.tlinkSet(target, true, 'board'); s.toast(`Board linked to ${rootFolder?.name || name} again; nothing had changed.`); changed() }
        else setDlg(st)
      }
    } catch (e: any) { s.toast(e.message) }
    setBusy(false)
  }
  const relink = async (m: 'strip' | 'board') => {
    setDlg(null)
    try {
      const r = await api.tlinkSet(target, true, m)
      if (m === 'board' && r.undo != null && boardSeen) setPendingUndo(target, r.undo)
      const bits = [
        m === 'strip' ? 'Board arranged from the strip.' : 'Order taken from the board.',
        r.removed_frames?.length ? `Removed: ${r.removed_frames.map(x => `“${x}”`).join(', ')}.` : '',
        r.created?.length ? `New series: ${r.created.map(x => `“${x}”`).join(', ')}.` : '',
        r.created_folders?.length ? `New folder${r.created_folders.length > 1 ? 's' : ''}: ${r.created_folders.map(x => `“${x}”`).join(', ')}.` : '',
        r.loose?.length ? `${plural(r.loose.length, 'photo')} in no series left outside the frames.` : '',
      ]
      s.toast(bits.filter(Boolean).join(' '))
      changed()
    } catch (e: any) { s.toast(e.message) }
  }
  const showInLibrary = () => {
    const here = s.sel
    if (here.length === 1) { s.reveal(here[0]); return }
    s.patchFilters({ series: series ? series.id : null, series_folder: folder ? folder.id : null, folder: null, folders: [], month: null, tag: null })
    s.setSort([{ f: 'custom', d: 'asc' }]); s.setView('grid')
  }
  const total = folder ? folder.total_count ?? folder.count : series!.count
  const menu: MenuItem[] = [
    { label: s.sel.length === 1 ? "Show the selected photo's folder in the library" : `Show ${folder ? 'the folder' : 'the series'} in the library, in order`, onClick: showInLibrary },
    ops.editItem(target, total),
    ops.downloadItem(target, name, folder ? folder.total_count ?? folder.count : series!.count),
    ...(folder ? [{ label: `New series in ${folder.name}`, onClick: () => { ops.newSeries(folder) } }, { label: `New folder in ${folder.name}`, onClick: () => { ops.newFolder(folder) } }] : []),
    ...(folder && crumbs.length ? [{ label: `Open the folder ${crumbs[crumbs.length - 1].name}`, onClick: () => ops.open({ kind: 'folder', id: crumbs[crumbs.length - 1].id }) }] : []),
    ...(!s.isLocal ? [
      { label: 'Update previews from the darktable edits', onClick: () => updatePreviews(folder ? { series_folder: folder.id } : { series: series!.id }, `“${name}”`, s.toast) },
      { label: 'Show the photos whose preview is not updated', onClick: () => s.newTab({ view: 'grid', filters: { ...DEFAULTS.filters, ...(folder ? { series_folder: folder.id } : { series: series!.id }), preview: 'stale' } }, `${name} · preview not updated`) },
    ] : []),
    { label: 'Rename', onClick: () => (folder ? ops.renameFolder(folder) : ops.renameSeries(series!)) },
    ...(series && parent ? [{ label: `Open the folder ${parent.name}`, onClick: () => ops.open({ kind: 'folder', id: parent.id }) }] : []),
    { label: folder ? 'Delete folder' : 'Delete', danger: true, onClick: () => { folder ? ops.deleteFolder(folder) : ops.deleteSeries(series!) } },
  ]
  const counts = folder ? `${folder.total_series ?? folder.series_count} series · ${plural(folder.total_count ?? folder.count, 'photo')}` : plural(series!.count, 'photo') + (info.maybe ? ` · ${info.maybe} in maybe piles` : '')
  const phoneCount = plural(folder ? folder.total_count ?? folder.count : series!.count, 'photo')
  const linkTitle = parent ? `Inside a folder the order of a series comes from the folder: ${parent.name}'s board${parent.linked ? '' : ' or strip'}. This board is free.`
    : `Link or unlink the board and the ${folder ? 'series of ' + name : 'order of ' + name}`
  const linkText = parent ? (phone ? `Order from ${parent.name}` : `Order follows ${parent.name}`) : linked ? (phone ? 'Board linked' : `Board linked to ${rootFolder?.name || name}`) : phone ? 'Not linked' : 'Board not linked'
  const seg = (
    <div className="sv-seg" role="group" aria-label={`Show ${name} as`}>
      <button type="button" className={mode === 'board' ? 'on' : ''} aria-pressed={mode === 'board'} aria-label="Board" title="Board" onClick={() => setMode('board')}><BoardIcon /><span>Board</span></button>
      <button type="button" className={mode === 'strip' ? 'on' : ''} aria-pressed={mode === 'strip'} aria-label="Strip" title="Strip" onClick={() => setMode('strip')}><StripIcon /><span>Strip</span></button>
    </div>
  )
  const link = (
    <button type="button" role="switch" aria-checked={linked && !parent} className={'sv-link' + (linked && !parent ? ' on' : '')} disabled={!!parent || busy} title={linkTitle} onClick={toggleLink}>
      <span className="row" style={{ gap: 8 }}><LinkIcon off={!linked || !!parent} /><span>{linkText}</span></span>
      {!parent && <span className="sv-sw"><i /></span>}
    </button>
  )
  const hiddenChip = (info.hidden > 0 || showHidden) && (
    <button className={'chip' + (showHidden ? ' on' : '')} title="Photos you hid from the library. They stay in the series and keep their place." onClick={() => s.patchFilters({ show_hidden: !showHidden, only_hidden: false })}>
      {showHidden ? 'showing' : 'show'} {info.hidden} hidden
    </button>
  )
  // what the filters and sort are doing, with a way out of them wherever you are
  const af = activeFilters(scope.filters)
  const filterChip = filtOn && (
    <button className="chip on sv-filt" title={`Filters: ${af.join(' · ')}. Click to clear them.`} aria-label="Clear the filters" onClick={() => setScope({ filters: EMPTY_SCOPE.filters })}>
      <span className="ellipsis">{af.length === 1 ? af[0] : `${af.length} filters`}{shownN != null ? ` · ${shownN}` : ''}</span><span>×</span>
    </button>
  )
  const sortChip = sortOn && (
    <button className="chip on sv-filt" title="Only the view is sorted; the series keeps its own order. Click to go back to it." aria-label="Back to the series order" onClick={() => setScope({ sort: SERIES_SORT })}><span className="ellipsis">{sortLabel(scope.sort)}</span><span>×</span></button>
  )
  const filterBtn = <button type="button" className={'btn sv-findbtn' + (filtOn || sortOn ? ' primary' : '')} aria-label="Filters and sort" onClick={() => setSheet(true)}><FilterIcon /></button>
  // "+ Add": photos, or a new strip (a series; a frame in a linked single series), straight into a folder if wanted
  const ftree = buildTree(s.series, s.seriesFolders).folders
  const under = folder ? folderSubtree(s.seriesFolders, folder.id) : null
  const inside = folder ? ftree.filter(f => f.folder.id !== folder.id && under!.has(f.folder.id)) : []
  const base = folder ? (ftree.find(f => f.folder.id === folder.id)?.depth ?? 0) + 1 : 0
  const ind = (d: number) => '\u2003'.repeat(Math.max(0, d - base))
  const addItems: MenuItem[] = [
    { label: 'Photos…', onClick: () => setAdding(true) },
    ...(folder ? [
      { label: `New strip in ${folder.name}`, onClick: () => { if (mode === 'strip') setNewStripReq(n => n + 1); else ops.newSeries(folder) } },
      ...(inside.length ? [{ label: 'New strip inside a subfolder…', sub: inside.map(f => ({ label: ind(f.depth) + f.folder.name, onClick: () => { ops.newSeries(f.folder) } })) }] : []),
      { label: `New folder in ${folder.name}`, onClick: () => { ops.newFolder(folder) } },
    ] : [
      ...(linked && !parent ? [{ label: `New frame in ${name}`, onClick: () => { setMode('strip'); setNewStripReq(n => n + 1) } }] : []),
      { label: 'New series…', sub: [
        { label: 'At the top level', onClick: () => { ops.newSeries(null) } },
        ...ftree.map(f => ({ label: ind(f.depth) + f.folder.name, onClick: () => { ops.newSeries(f.folder) } })),
      ] },
    ]),
  ]
  const add = <MenuButton label={folder ? 'Add: photos, a new strip, a new folder' : 'Add: photos, a new frame or series'} className="btn primary sv-add" items={addItems}>
    <span className="row" style={{ gap: 6 }}><PlusIcon /><span className="sv-add-t">Add</span></span>
  </MenuButton>
  // the phone: one toolbar row (docs/strip-edit-nest.md); the board link and "show hidden" are in the ⋯ menu, first
  const phoneMenu: MenuItem[] = [
    parent ? { label: `Order follows ${parent.name}'s board`, disabled: true }
      : { label: linked ? `Unlink the board (now linked to ${rootFolder?.name || name})` : 'Link the board again…', onClick: () => { toggleLink() } },
    ...(info.hidden > 0 || showHidden ? [{ label: showHidden ? `Hide the ${info.hidden} hidden photo${info.hidden === 1 ? '' : 's'}` : `Show ${info.hidden} hidden photo${info.hidden === 1 ? '' : 's'}`,
      onClick: () => s.patchFilters({ show_hidden: !showHidden, only_hidden: false }) }] : []),
    ...menu,
  ]
  const more = <MenuButton label={phone ? 'More: board link, hidden photos, show in library, rename, delete' : 'More: show in library, rename, delete'} items={phone ? phoneMenu : menu} className="sv-more" />
  // the find box: on desktop it is the top bar's search box while the Series view is open (App.tsx); on the phone a row here
  const findBox = phone && findOpen && <FindBox variant="phone" onClose={() => { setFindOpen(false); setFind(f => ({ ...f, q: '' })) }} />
  const findBtn = phone && !findOpen && <button type="button" className="btn sv-findbtn" aria-label="Find a photo by name" onClick={() => setFindOpen(true)}><SearchIcon /></button>
  return (
    <div className="board-wrap">
      {tree}
      <div className="center">
        {phone ? (
          <div className="sv-head phone">
            {crumbs.length > 0 && <div className="row sv-crumbs" style={{ gap: 6 }}>{crumbs.map(f => <button key={f.id} className="linkbtn muted sv-crumb" onClick={() => ops.open({ kind: 'folder', id: f.id })}>{f.name} /</button>)}<span className="small">{name}</span></div>}
            <div className="row sv-bar">
              {seg}
              <span className="sv-count grow" title={counts}>{phoneCount}</span>
              {findBtn}{filterBtn}{add}{more}
            </div>
            {(filterChip || sortChip) && <div className="row wrap" style={{ gap: 6 }}>{filterChip}{sortChip}</div>}
            {findBox}
          </div>
        ) : (
          <div className="ctxbar sv-head">
            {folder && <span className="sv-ficon"><FolderIcon size={18} /></span>}
            {crumbs.map(f => <button key={f.id} className="linkbtn muted sv-crumb" onClick={() => ops.open({ kind: 'folder', id: f.id })} title={`Open the folder ${f.name}`}>{f.name} /</button>)}
            <span className="display" style={{ fontSize: 17, fontWeight: 500 }}>{name}</span>
            <span className="muted" style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>{counts}</span>
            {seg}{link}{hiddenChip}{filterChip}{sortChip}
            <div className="grow" />
            {ops.editButton(target, total)}
            {add}
            <button type="button" className="sv-more sv-full-btn" aria-pressed={full} onClick={() => toggleFull()}
              aria-label={full ? 'Leave full screen' : `Full screen ${mode === 'board' ? 'board' : 'strip'}`}
              title={(full ? 'Leave full screen' : `Show the ${mode} full screen`) + ` (${keysOf('seriesFull').join(' or ') || 'no key set'})`}>
              <FullIcon on={full} />
            </button>
            {more}
          </div>
        )}
        <div className="sv-body">
          {boardSeen && <div className={'sv-pane' + (mode === 'board' ? '' : ' off')}><BoardView key={key} target={target} active={mode === 'board'} onInfo={i => { if (mode === 'board') setInfo(i) }} find={find} onFind={setFindCount} scope={scope} onShown={setShownN} /></div>}
          {mode === 'strip' && <div className="sv-pane"><StripView key={key} target={target} name={name} folder={folder} ops={ops} ext={ext} newReq={newStripReq} find={find} onFind={setFindCount} scope={scope} onShown={setShownN}
            onInfo={i => { setInfo({ hidden: i.hidden, maybe: 0 }); if (i.members) setMembers(i.members) }}
            onAdded={() => setSrcRev(r => r + 1)}
            onNewSeries={async ids => {
              if (!folder) return
              const id = await ops.newSeries(folder, ids || [])
              if (id && ids?.length) { tray.remove(ids); setSrcRev(r => r + 1) }
            }} /></div>}
        </div>
      </div>
      {phone && sheet && (
        <>
          <div className="backdrop" onClick={() => setSheet(false)} />
          <div className="sheet" role="dialog" aria-label="Filters and sort">
            <span className="grab" />
            <div className="row sheet-h"><span className="display grow sheet-t">Filters and sort</span><button className="btn big sheet-x" onClick={() => setSheet(false)}>Done</button></div>
            <SeriesFilterPanel scope={scope} onScope={setScope} strip={mode === 'strip'} />
          </div>
        </>
      )}
      {adding && <AddPhotosDialog target={target} name={name} onClose={() => setAdding(false)} onAdded={n => { setAdding(false); s.toast(`${n} photo${n === 1 ? '' : 's'} added to “${name}”`); changed() }} />}
      {dlg && <LinkDialog target={target} name={name} st={dlg} canUndo={boardSeen} onPick={relink} onClose={() => setDlg(null)} />}
      {ops.node}
    </div>
  )
}
