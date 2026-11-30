import { tray } from '../tray'
import { useEffect, useState } from 'react'
import { api, coverUrl, Photo } from '../api'
import { useStore } from '../store'
import { exifLine, fmtDay } from '../fields'
import { FilterPanel, SortPanel } from './Left'
import { HideButton, RatingLabels, SeriesPicker, TagPanel, WhereLine } from './Inspector'
import { AutotagLine, AutotagMany } from './Autotag'
import { LastEdit } from './EditRecord'
import { photoShown, Thumb } from './Library'
import { FoldersView } from './Folders'
import { WorkView } from './Work'
import { SeriesView } from './SeriesView'
import { FolderIcon, SeriesTree } from './SeriesTree'
import { buildTree, folderSubtree, targetName, targetOf } from '../seriesnav'
import { useSeriesOps } from '../seriesops'
import { DevicesIconPhone } from './DevicesIndicator'
import { SettingsDialog, SettingsSection } from './Shortcuts'
import { EditOnPhone, useListTitle } from './PhoneEdit'
import { ExportsList } from './Exports'
import { useVersionsFor, VersionBadge, VersionsStrip } from './Versions'
import { selectionIds, takeDeepLink } from '../devices'
import { useBackLayer } from '../back'
import { phoneSpot } from '../phonetabs'
import { IC, MenuSheet, MHeader, PhonePhotos, useTabLayout, ViewBar } from './PhoneLibrary'
import { TabsOverview, TabsStrip } from './PhoneTabs'
import { fmtCount, LayoutPage, makeDefault as makeLayoutDefault, PAGE_NAME } from '../phonelayout'
import { copyPhoneTab, setPhoneLayout, usePhoneLayout } from '../phonestate'
import { NewSeriesSheet } from './NewSeries'
import { RenderDialog, RenderProgress } from './RenderProgress'

type Tab = 'lib' | 'folders' | 'series'  // (same as PhoneTab; the Devices page is not a tab: `devices` below)

function Sheet({ onClose, title, children }: { onClose: () => void; title: string; children: React.ReactNode }) {
  useBackLayer(true, onClose)  // Back closes it
  return (
    <>
      <div className="backdrop" onClick={onClose} />
      <div className="sheet" role="dialog" aria-label={title}>
        <span className="grab" />
        <div className="row"><span className="display grow" style={{ fontSize: 19, fontWeight: 500 }}>{title}</span><button className="btn primary big" onClick={onClose}>Done</button></div>
        {children}
      </div>
    </>
  )
}

function PhotoPage({ id, onBack }: { id: number; onBack: () => void }) {
  const s = useStore()
  const idx = s.items.findIndex(p => p.id === id)
  const [extra, setExtra] = useState<Photo | null>(null)
  const list = useListTitle()
  useEffect(() => { if (idx < 0) api.photo(id).then(setExtra).catch(() => {}) }, [id, idx])
  const p = idx >= 0 ? s.items[idx] : extra
  const vv = useVersionsFor(p ?? null)  // versions (R17): rating, labels and tags below are those of the version being viewed
  if (!p) return null
  const nav = (d: number) => { const n = s.items[idx + d]; if (n) s.setSel([n.id]) }
  const openFull = () => s.setFullscreen(idx >= 0 ? { list: s.items, index: idx } : { list: [p], index: 0 })
  return (
    <div className="scroll" style={{ padding: 0 }}>
      <div style={{ background: '#0f0f10', height: '42vh', display: 'flex', alignItems: 'center', justifyContent: 'center', position: 'relative' }}
        onClick={openFull} role="button" aria-label="View full screen">
        <Thumb p={p} size="l" style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain' }} />
        <span className="fs-hint" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></svg>
        </span>
      </div>
      <div className="col" style={{ padding: 16, gap: 14 }}>
        <div className="row">
          <button className="btn big" disabled={idx <= 0} onClick={() => nav(-1)} aria-label="Previous">‹</button>
          <div className="col grow" style={{ gap: 2 }}>
            <b>{p.filename}</b>
            <span className="small muted">{p.taken ? fmtDay(p.taken) + ' ' + p.taken.slice(11, 16) : ''} · {p.folder.split('/').pop()}</span>
            <span className="small muted">{p.camera} · {exifLine(p)}</span>
          </div>
          <button className="btn big" disabled={idx < 0 || idx >= s.items.length - 1} onClick={() => nav(1)} aria-label="Next">›</button>
        </div>
        {vv.list && <VersionsStrip p={p} list={vv.list} n={vv.n} />}
        <RatingLabels photos={[vv.view ?? p]} big version={vv.mv} />
        <ExportsList p={p} />
        <LastEdit p={p} />
        <WhereLine id={p.id} />
        <button className="btn primary big" onClick={() => s.editInDarktable([p.id])}>Edit in darktable</button>
        <EditOnPhone ids={idx >= 0 ? s.items.map(x => x.id) : [p.id]} start={p.id} series={list.series} title={list.title} />
        <span className="small muted" style={{ marginTop: -6 }}>Opens on one of your devices (or as soon as it's online). Ratings, labels and tags are saved to the XMP right away.</span>
        <SeriesPicker ids={[p.id]} />
        <TagPanel photos={[vv.view ?? p]} version={vv.mv} />
        <AutotagLine id={p.id} />
        <HideButton photos={[p]} big />
        <button className="btn big" onClick={onBack}>Back to library</button>
      </div>
    </div>
  )
}

/** The Series tab's overview: folders (each with its series) and the series at the top level. `board` opens one
 *  (a series' id, or minus a folder's id); `open` shows its photos in order in the Library. */
function SeriesTab({ open, board }: { open: (key: number) => void; board: (key: number) => void }) {
  const s = useStore()
  const ops = useSeriesOps()
  const tree = buildTree(s.series, s.seriesFolders)
  const card = (key: number, name: string, sub: string, covers: { id: number; v: number }[], folder: boolean) => (
    <div key={key} className="card">
      <button style={{ border: 0, background: 'none', padding: 0, textAlign: 'left', color: 'inherit' }} className="col" onClick={() => board(key)}>
        <div className="row">{folder && <span style={{ color: 'var(--accent)', display: 'inline-flex' }}><FolderIcon size={18} /></span>}<b className="grow ellipsis">{name}</b><span className="muted">{sub}</span></div>
        <div className="row" style={{ gap: 3, overflow: 'hidden' }}>
          {covers.map(c => <img key={c.id} src={coverUrl(c)} alt="" style={{ width: 56, height: 56, objectFit: 'cover', borderRadius: 4 }} />)}
        </div>
      </button>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn primary big grow" onClick={() => board(key)}>{folder ? 'Open' : 'Board'}</button>
        <button className="btn big grow" onClick={() => open(key)}>Photos in order</button>
      </div>
    </div>
  )
  return (
    <div className="scroll">
      <div className="col" style={{ padding: '0 14px', gap: 12 }}>
        {tree.entries.map(e => e.kind === 'folder'
          ? card(-e.folder.id, e.folder.name, `${e.folder.total_series ?? e.folder.series_count} series · ${e.folder.total_count ?? e.folder.count}`, s.series.filter(x => x.folder_id != null && folderSubtree(s.seriesFolders, e.folder.id).has(x.folder_id)).flatMap(x => x.covers.slice(0, 2)).slice(0, 6), true)
          : card(e.series.id, e.series.name, String(e.series.count), e.series.covers, false))}
        {!s.series.length && !s.seriesFolders.length && <span className="muted">No series yet. Select photos and use “Add to series”.</span>}
        <button className="btn dashed big" onClick={() => ops.newFolder()}>+ New folder</button>
        <span className="small muted">A folder holds several series (and folders: “Series” at the top of an open folder lists them). In a folder or a series, “Strip” shows the photos in order: press and hold one to move it. On the board: drag empty space to move around, pinch to zoom, tap a photo to select it and drag it to move it. What happens on a double-tap and more are in Settings (⚙ at the top).</span>
      </div>
      {ops.node}
    </div>
  )
}

export function MobileApp() {
  const s = useStore()
  const list = useListTitle()
  const lay = usePhoneLayout()
  const [tab, setTab] = useState<Tab>('lib')
  const [sheet, setSheet] = useState<'' | 'sort' | 'filter' | 'edit'>('')
  const [selecting, setSelecting] = useState(false)
  const [photo, setPhoto] = useState<number | null>(null)
  const [board, setBoard] = useState<number | null>(null)
  const [settings, setSettings] = useState<SettingsSection | null>(null)
  const [tabsOpen, setTabsOpen] = useState(false)
  const [menu, setMenu] = useState(false)
  const [search, setSearch] = useState(!!s.filters.q)
  const [newSeries, setNewSeries] = useState(false)
  const [tree, setTree] = useState(false)  // the series tree, opened from the title of an open folder or series
  const [cameFrom, setCameFrom] = useState<'folders' | 'series' | null>(null)  // a folder or series opened from its overview
  const [devices, setDevices] = useState(false)  // the Devices page, over whatever was open; Back returns to that
  const closeDevices = () => { setDevices(false); if (s.view === 'work') s.setView('grid') }
  useEffect(() => { if (photo != null && s.sel.length === 1 && s.sel[0] !== photo) setPhoto(s.sel[0]) }, [s.sel])
  useEffect(() => { if (photo != null) photoShown(s.activeTab, photo) }, [photo])  // the grid shows it when you go back
  useEffect(() => { if (s.filters.q) setSearch(true) }, [s.filters.q, s.activeTab])  // a search is active: its field shows
  // show what the open tab shows (also a tab made or changed on the desktop); a view the phone has no
  // screen for is shown as the grid, without changing the tab
  useEffect(() => {
    const st = s.tabs.find(t => t.id === s.activeTab)?.st  // as stored: the live values may not be applied yet
    const sp = phoneSpot(st?.view ?? s.view, st ? st.boardSeries : s.boardSeries)
    setTab(sp.tab); setBoard(sp.board); setPhoto(null); setCameFrom(null); setSelecting(false); setDevices(!!sp.devices)
    setSearch(!!st?.filters?.q)
  }, [s.activeTab])
  // the phone's Back steps out of what is open, one thing at a time
  useBackLayer(photo != null, () => setPhoto(null))
  useBackLayer(board != null, () => { setBoard(null); s.setView('grid') })
  // another folder or series was opened from inside (the tree, a lane's menu), or the open one was deleted
  useEffect(() => { if (board != null && s.boardSeries !== board) { setBoard(s.boardSeries); if (s.boardSeries == null) s.setView('grid') } }, [s.boardSeries])
  useBackLayer(cameFrom != null && tab === 'lib', () => goTab(cameFrom!))
  useBackLayer(devices, closeDevices)
  // a deep link: ?photo=<id> opens the photo's page, ?series=<id> the series' board
  useEffect(() => {
    const d = takeDeepLink()
    if (d?.photo != null) { const id = d.photo; api.photo(id).then(() => { setTab('lib'); s.setSel([id]); setPhoto(id) }).catch(e => s.toast(e.message)) }
    else if (d?.series != null) {
      const id = d.series
      api.series().then(r => {
        if (r.series.some(x => x.id === id)) { setTab('series'); setPhoto(null); s.setBoardSeries(id); s.setView('board'); setBoard(id) }
        else s.toast('series not found')
      }).catch(e => s.toast(e.message))
    }
  }, [])
  // "Show in library" (e.g. from the Devices tab): go to the Library, where the grid scrolls to the photo
  useEffect(() => { if (s.revealId != null) { setTab('lib'); setPhoto(null); setDevices(false) } }, [s.revealId])
  const openPhoto = (p: Photo) => { s.setSel([p.id]); setPhoto(p.id) }
  const goTab = (t: Tab) => { setTab(t); setPhoto(null); setBoard(null); setCameFrom(null); if (t === 'lib') s.setView('grid'); if (t === 'folders') s.setView('folders'); setDevices(false) }
  const openBoard = (id: number) => { setTab('series'); setPhoto(null); setDevices(false); s.setBoardSeries(id); s.setView('board'); setBoard(id) }
  const lpg: LayoutPage = cameFrom ?? 'lib'  // whose layout settings the Library's photos follow
  const TL = useTabLayout(s.activeTab, lpg)
  const onLib = !devices && tab === 'lib' && photo == null && board == null
  const seriesName = (id: number) => s.series.find(x => x.id === id)?.name
  const f = s.filters
  const scope = f.series ? (seriesName(f.series) || 'series') : f.series_folder ? (s.seriesFolders.find(x => x.id === f.series_folder)?.name || 'series folder')
    : f.folder ? (f.folder.split('/').pop() || f.folder) : 'all folders'
  const clearScope = () => s.patchFilters({ folder: null, series: null, series_folder: null })
  const openNewTab = () => { const from = s.activeTab; const id = s.newTab(s.liveTab()); copyPhoneTab(from, id); s.toast('Opened in a new tab') }
  const makeDefault = () => {
    setPhoneLayout(st => makeLayoutDefault(st, lpg, { layout: TL.layout, perRowUp: TL.perRowUp, perRowSide: TL.perRowSide }))
    s.toast(`Default for ${PAGE_NAME[lpg]}: ${TL.layout}, ${TL.perRowUp} per row`)
  }
  const tabsBtn = lay.tabsWhere === 'header' && <button className="btn big" style={{ minWidth: 44, fontWeight: 600 }} aria-label={`Tabs: ${s.tabs.length} open`} title="Tabs" onClick={() => setTabsOpen(true)}>{s.tabs.length}</button>
  const devBtn = !s.isLocal && <DevicesIconPhone pressed={devices} onOpen={() => (devices ? closeDevices() : setDevices(true))} />
  const moreBtn = <button className="iconbtn" aria-label="More options" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(true)}>{IC.more}</button>
  const menuItems: ([string, () => void] | null)[] = onLib
    ? [['Select…', () => setSelecting(true)], ['Open in new tab', openNewTab], s.isLocal ? null : ['Devices', () => setDevices(true)],
       ['Settings › Layout & views', () => setSettings('layout')], [`Make this the default for ${PAGE_NAME[lpg]}`, makeDefault]]
    : [['Open in new tab', openNewTab], s.isLocal || devices ? null : ['Devices', () => setDevices(true)],
       ['Settings', () => setSettings(board != null ? 'board' : devices ? 'devices' : 'layout')]]
  let header: React.ReactNode
  if (devices) header = <MHeader title="Devices" onBack={closeDevices} large={lay.header === 'large'} right={<>{tabsBtn}{moreBtn}</>} />
  else if (photo != null) header = <MHeader title="Photo" onBack={() => setPhoto(null)} right={tabsBtn} />
  else if (board != null) {
    const title = targetName(targetOf(board), s.series, s.seriesFolders) || 'Series'
    header = <MHeader title={title} onBack={() => { setBoard(null); s.setView('grid') }} backLabel="Back to all series" right={<>{devBtn}{tabsBtn}{moreBtn}</>}
      titleNode={<button className="mtitle" aria-label={`${title}. Open the series tree to switch folder or series`} onClick={() => setTree(true)}>
        {board < 0 && <span style={{ color: 'var(--accent)', display: 'inline-flex', flex: '0 0 auto' }}><FolderIcon size={20} /></span>}
        <span className="display">{title}</span>
        <span className="mtitle-chev"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg></span>
      </button>} />
  } else if (tab === 'lib') header = <MHeader title="Library" large={lay.header === 'large'} onBack={cameFrom ? () => goTab(cameFrom) : undefined} backLabel={cameFrom === 'folders' ? 'Back to Folders' : 'Back to Series'}
    sub={<><span className="ellipsis">{fmtCount(s.total)} photos · {scope}</span>{!cameFrom && scope !== 'all folders' && <button className="subx" aria-label="Show all folders" onClick={clearScope}>×</button>}</>}
    right={<><button className={'iconbtn' + (search ? ' on' : '')} aria-label="Search" aria-expanded={search} onClick={() => { if (search && !s.filters.q) setSearch(false); else setSearch(true) }}>{IC.search}</button>{devBtn}{tabsBtn}{moreBtn}</>} />
  else if (tab === 'folders') header = <MHeader title="Folders" large={lay.header === 'large'} sub="folders on disk" right={<>{devBtn}{tabsBtn}{moreBtn}</>} />
  else header = <MHeader title="Series" large={lay.header === 'large'} sub={`${s.series.length} series${s.seriesFolders.length ? ` · ${s.seriesFolders.length} folders` : ''}`}
    right={<><button className="iconbtn" aria-label="New series" onClick={() => setNewSeries(true)}>{IC.plus}</button>{devBtn}{tabsBtn}{moreBtn}</>} />
  const barItems: [string, string, boolean, () => void][] = [
    ['lib', 'Library', !devices && board == null && tab === 'lib', () => goTab('lib')],
    ['folders', 'Folders', !devices && board == null && tab === 'folders', () => goTab('folders')],
    ['series', 'Series', !devices && board == null && tab === 'series', () => goTab('series')],
    ...(lay.barBoard ? [['board', 'Board', !devices && board != null, () => { const b = board ?? s.boardSeries; if (b != null) openBoard(b); else goTab('series') }] as [string, string, boolean, () => void]] : []),
    ...(lay.barDevices && !s.isLocal ? [['devices', 'Devices', devices, () => setDevices(true)] as [string, string, boolean, () => void]] : []),
  ]
  return (
    <div className="app">
      <RenderProgress />
      <RenderDialog />
      {header}
      {onLib && search && (
        <div className="msearch">
          <input className="input" autoFocus={!s.filters.q} placeholder="Search filename, folder, tag, lens…" value={s.filters.q || ''} onChange={e => s.patchFilters({ q: e.target.value })} aria-label="Search" />
          <button className="iconbtn" aria-label="Close search" onClick={() => { s.patchFilters({ q: '' }); setSearch(false) }}>{IC.close}</button>
        </div>
      )}
      {onLib && (selecting
        ? <div className="mview">
            <span className="grow" style={{ fontWeight: 600 }}>{s.sel.length} selected</span>
            <button className="btn big" onClick={() => s.selectAll()}>All</button>
            <button className="btn primary big" onClick={() => { setSelecting(false); s.setSel([]) }}>Done</button>
          </div>
        : <ViewBar layout={TL.layout} page={TL.page} onSort={() => setSheet('sort')} onFilter={() => setSheet('filter')} setLayout={TL.setLayout} />)}
      <div key={s.activeTab} style={{ flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        {devices ? <WorkView />
          : photo != null ? <PhotoPage id={photo} onBack={() => setPhoto(null)} />
          : board != null ? <div className="mboard"><SeriesView /></div>
          : tab === 'lib' ? <PhonePhotos key={lpg} pg={lpg} selecting={selecting} onOpen={openPhoto} onLong={p => { setSelecting(true); s.setSel(s.sel.includes(p.id) && selecting ? s.sel : [...(selecting ? s.sel : []), p.id]) }} seriesName={seriesName} />
          : tab === 'folders' ? <FoldersViewMobile onOpen={() => { goTab('lib'); setCameFrom('folders') }} />
          : tab === 'series' ? <SeriesTab board={openBoard} open={id => { s.patchFilters({ series: id > 0 ? id : null, series_folder: id < 0 ? -id : null, folder: null, tag: null, month: null }); s.setSort([{ f: 'custom', d: 'asc' }]); s.setGroup(false); goTab('lib'); setCameFrom('series') }} />
          : <WorkView />}
      </div>
      {selecting && s.sel.length > 0 && photo == null && !devices && (
        <div className="row" style={{ padding: '8px 14px', background: '#222226', borderTop: '1px solid var(--line)' }}>
          <span className="grow">{s.sel.length} selected</span>
          <button className="btn primary big" onClick={() => setSheet('edit')}>Rate & tag</button>
          <button className="btn big" onClick={() => s.editInDarktable(s.sel)}>darktable</button>
          <button className="btn big" title="Collect them to place into a series' Strip later" onClick={() => { const n = tray.add(selectionIds(s.items.map(x => x.id), s.sel)); s.toast(n ? `${n} added to the tray · open a series as Strip to place them` : 'Already in the tray') }}>Tray</button>
          {(() => { const ids = selectionIds(s.items.map(x => x.id), s.sel)  // only the selected photos
            return <EditOnPhone ids={ids} start={ids[0]} series={list.series} title={list.title} label="This phone" /> })()}
        </div>
      )}
      {lay.tabsWhere === 'strip' && <TabsStrip onOverview={() => setTabsOpen(true)} />}
      <nav className="mtabs">
        {barItems.map(([k, l, on, go]) => <button key={k} className={on ? 'on' : ''} aria-current={on ? 'page' : undefined} onClick={go}><i />{l}</button>)}
        {lay.tabsWhere === 'bar' && (
          <button className="mtabs-tabs" aria-label={`Tabs: ${s.tabs.length} open`} onClick={() => setTabsOpen(true)}><span className="sq">{s.tabs.length}</span>tabs</button>
        )}
      </nav>
      {menu && <MenuSheet items={menuItems} onClose={() => setMenu(false)} />}
      {settings && <SettingsDialog section={settings} onClose={() => setSettings(null)} />}
      {tabsOpen && <TabsOverview onClose={() => setTabsOpen(false)} />}
      {tree && <Sheet title="Series" onClose={() => setTree(false)}><SeriesTree phone current={targetOf(board)} onOpened={() => setTree(false)} /></Sheet>}
      {newSeries && <NewSeriesSheet onClose={() => setNewSeries(false)} onCreate={async name => {
        try {
          const r = await api.seriesCreate(name, [])
          s.toast(`Series “${name}” created`)
          s.reloadSeries(); s.setBoardSeries(r.id); s.setView('board'); setBoard(r.id)  // its empty board, with "+ Add photos"
          return true
        } catch (e: any) { s.toast(e.message); return false }
      }} />}
      {sheet === 'sort' && <Sheet title="Sort" onClose={() => setSheet('')}><SortPanel /></Sheet>}
      {sheet === 'filter' && <Sheet title="Filters" onClose={() => setSheet('')}><FilterPanel /></Sheet>}
      {sheet === 'edit' && <Sheet title={`${s.selPhotos.length} photos`} onClose={() => setSheet('')}>
        <RatingLabels photos={s.selPhotos} big />
        <SeriesPicker ids={s.sel} />
        <TagPanel photos={s.selPhotos} />
        {s.sel.length > 1 ? <AutotagMany ids={s.sel} /> : s.sel.length === 1 ? <AutotagLine id={s.sel[0]} /> : null}
        <HideButton photos={s.selPhotos} big />
      </Sheet>}
    </div>
  )
}

function FoldersViewMobile({ onOpen }: { onOpen: () => void }) {
  const s = useStore()
  // FoldersView switches to view 'grid' when a folder is opened; follow it back to the Library tab
  useEffect(() => { if (s.view === 'grid') onOpen() }, [s.view])
  return <FoldersView />
}
