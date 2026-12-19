import { tray, useTray } from '../tray'
import { useEffect, useRef, useState } from 'react'
import { api, coverUrl, Photo } from '../api'
import { useStore } from '../store'
import { FilterPanel, SortPanel } from './Left'
import { HideButton, RatingLabels, SeriesPicker, TagPanel } from './Inspector'
import { AutotagLine, AutotagMany } from './Autotag'
import { photoShown } from './Library'
import { FoldersView } from './Folders'
import { WorkView } from './Work'
import { SeriesView } from './SeriesView'
import { FolderIcon, SeriesTree } from './SeriesTree'
import { buildTree, folderSubtree, targetName, targetOf } from '../seriesnav'
import { MenuButton, useSeriesOps } from '../seriesops'
import { DevicesIconPhone } from './DevicesIndicator'
import { SettingsDialog, SettingsSection } from './Shortcuts'
import { useListTitle } from './PhoneEdit'
import { EditOnDevice } from './DeviceSheet'
import { PhonePhotoPage } from './PhonePhoto'
import { selectionIds, takeDeepLink } from '../devices'
import { useBackLayer } from '../back'
import { phoneSpot } from '../phonetabs'
import { IC, MenuSheet, MHeader, PerRowControl, PhonePhotos, useFolderTiles, useTabLayout, ViewBar } from './PhoneLibrary'
import { TabsOverview, TabsStrip } from './PhoneTabs'
import { tabTitle } from './Tabs'
import { useAsk } from './Ask'
import { VersionLine } from './Shortcuts'
import { UndoBar } from './UndoBar'
import { fmtCount, LayoutPage, makeDefault as makeLayoutDefault, PAGE_NAME } from '../phonelayout'
import { copyPhoneTab, setPhoneLayout, usePhoneLayout } from '../phonestate'
import { NewSeriesSheet } from './NewSeries'
import { RenderDialog, RenderProgress } from './RenderProgress'
import { NasDialog } from './NasDialog'
import { downloadFull, downloadLabel, downloadPhotos, fullDevices, fullOnLabel } from '../download'
import { refreshFromDisk } from '../refresh'
import { NoticeBell } from './NoticeBell'

type Tab = 'lib' | 'folders' | 'series'  // (same as PhoneTab; the Devices page is not a tab: `devices` below)

function Sheet({ onClose, title, children }: { onClose: () => void; title: string; children: React.ReactNode }) {
  useBackLayer(true, onClose)  // Back closes it
  return (
    <>
      <div className="backdrop" onClick={onClose} />
      <div className="sheet" role="dialog" aria-label={title}>
        <span className="grab" />
        <div className="row sheet-h"><span className="display grow sheet-t">{title}</span><button className="btn big sheet-x" onClick={onClose}>Done</button></div>
        {children}
      </div>
    </>
  )
}

/** The Series tab's overview: folders (each with its series) and the series at the top level. `board` opens one
 *  (a series' id, or minus a folder's id); `open` shows its photos in order in the Library. */
function SeriesTab({ open, board }: { open: (key: number) => void; board: (key: number) => void }) {
  const s = useStore()
  const ops = useSeriesOps()
  const tree = buildTree(s.series, s.seriesFolders)
  // 19 Dec (owner): "Board" also opened the strip and "Open photos" read as "where the files are": the first button
  // names what opens (the board or the strip, whichever was used last), the second where the photos are listed
  const modeOf = (key: number) => { try { return localStorage.getItem('lpl.seriesmode.' + key) === 'strip' ? 'strip' : 'board' } catch { return 'board' } }
  const card = (key: number, name: string, sub: string, covers: { id: number; v: number }[], folder: boolean, n: number) => (
    <div key={key} className="card">
      <button style={{ border: 0, background: 'none', padding: 0, textAlign: 'left', color: 'inherit' }} className="col" onClick={() => board(key)}>
        <div className="row">{folder && <span style={{ color: 'var(--accent)', display: 'inline-flex' }}><FolderIcon size={18} /></span>}<b className="grow ellipsis mcard-t">{name}</b><span className="muted">{sub}</span></div>
        <div className="row" style={{ gap: 3, overflow: 'hidden' }}>
          {covers.map(c => <img key={c.id} src={coverUrl(c)} alt="" style={{ width: 56, height: 56, objectFit: 'cover', borderRadius: 4 }} />)}
        </div>
      </button>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn primary big grow" onClick={() => board(key)} title={`Open ${name} as the ${modeOf(key)} you last used (switch to the ${modeOf(key) === 'board' ? 'strip' : 'board'} at the top)`}>Open {modeOf(key)}</button>
        <button className="btn big grow" onClick={() => open(key)} title={`Show the photos of ${name} in the Library tab, in the series' order`}>See in Library</button>
        <MenuButton label={`Download the photos of ${name}`} className="btn big mcard-dl" items={ops.downloadCardItems(targetOf(key)!, name, n)}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 4v11M7 10l5 5 5-5M5 20h14" /></svg>
        </MenuButton>
      </div>
    </div>
  )
  const trayIds = useTray()
  return (
    <div className="scroll">
      <div className="col" style={{ padding: '0 14px', gap: 12 }}>
        {trayIds.length > 0 && (  // 4 Dec: the tray shows here too, where its photos get placed
          <div className="card" aria-label="Tray">
            <div className="row"><b className="grow">Tray</b><span className="muted">{trayIds.length}</span></div>
            <div className="row" style={{ gap: 3, overflow: 'hidden' }}>
              {trayIds.slice(0, 6).map(id => <img key={id} src={coverUrl({ id, v: 0 })} alt="" style={{ width: 56, height: 56, objectFit: 'cover', borderRadius: 4 }} />)}
            </div>
            <div className="row" style={{ gap: 8 }}>
              <span className="small muted grow">Photos you collected with “Tray”. Open a series (board or strip) to place them.</span>
              <button className="btn big" onClick={() => tray.clear()}>Clear</button>
            </div>
          </div>
        )}
        {tree.entries.map(e => e.kind === 'folder'
          ? card(-e.folder.id, e.folder.name, `${e.folder.total_series ?? e.folder.series_count} series · ${e.folder.total_count ?? e.folder.count}`, s.series.filter(x => x.folder_id != null && folderSubtree(s.seriesFolders, e.folder.id).has(x.folder_id)).flatMap(x => x.covers.slice(0, 2)).slice(0, 6), true, e.folder.total_count ?? e.folder.count)
          : card(e.series.id, e.series.name, String(e.series.count), e.series.covers, false, e.series.count))}
        {!s.series.length && !s.seriesFolders.length && <span className="muted">No series yet. Select photos and use “Add to series”.</span>}
        <button className="btn dashed big" onClick={() => ops.newFolder()}>+ New folder</button>
        <details className="mhelp">
          <summary>How it works</summary>
          <ul>
            <li>A folder holds series and other folders.</li>
            <li>“Strip” shows the photos in order: press and hold one to move it.</li>
            <li>On the board: drag empty space to move around, pinch to zoom, tap a photo to select it, drag it to move it.</li>
            <li>Double-tap and more: Settings (⋮ at the top).</li>
          </ul>
        </details>
      </div>
      {ops.node}
    </div>
  )
}

export function MobileApp() {
  const s = useStore()
  // the phone's type, button and spacing scale (styles.css, "phone UI scale") applies under body.phone-ui only:
  // the desktop layout never gets the class (docs/phone-ui-consistency.md)
  useEffect(() => { document.body.classList.add('phone-ui'); return () => document.body.classList.remove('phone-ui') }, [])
  const list = useListTitle()
  const lay = usePhoneLayout()
  const [tab, setTab] = useState<Tab>('lib')
  const [sheet, setSheet] = useState<'' | 'sort' | 'filter' | 'edit' | 'more'>('')
  const [selecting, setSelecting] = useState(false)
  const [photo, setPhoto] = useState<number | null>(null)
  const [board, setBoard] = useState<number | null>(null)
  const [settings, setSettings] = useState<SettingsSection | null>(null)
  const [tabsOpen, setTabsOpen] = useState(false)
  const [menu, setMenu] = useState(false)
  const [search, setSearch] = useState(!!s.filters.q)
  const [fSearch, setFSearch] = useState(false)  // the Folders page's search: folders by name
  const [fFind, setFFind] = useState('')
  const [newSeries, setNewSeries] = useState(false)
  const [tree, setTree] = useState(false)  // the series tree, opened from the title of an open folder or series
  const [cameFrom, setCameFrom] = useState<'folders' | 'series' | null>(null)  // a folder or series opened from its overview
  const reopen = useRef<number | null>(null)
  const [askNode, ask] = useAsk()
  const [devices, setDevices] = useState(false)  // the Devices page, over whatever was open; Back returns to that
  const closeDevices = () => { setDevices(false); if (s.view === 'work') s.setView('grid') }
  // 4 Dec (owner): unselecting the last photo (or "Select none") leaves select mode, as Android's gallery apps do
  const hadSel = useRef(0)
  useEffect(() => { if (selecting && hadSel.current > 0 && s.sel.length === 0) setSelecting(false); hadSel.current = s.sel.length }, [s.sel, selecting])
  useEffect(() => { if (photo != null && s.sel.length === 1 && s.sel[0] !== photo) setPhoto(s.sel[0]) }, [s.sel])
  useEffect(() => { if (photo != null) photoShown(s.activeTab, photo) }, [photo])  // the grid shows it when you go back
  useEffect(() => { if (s.filters.q) setSearch(true) }, [s.filters.q, s.activeTab])  // a search is active: its field shows
  // show what the open tab shows (also a tab made or changed on the desktop); a view the phone has no
  // screen for is shown as the grid, without changing the tab
  useEffect(() => {
    const st = s.tabs.find(t => t.id === s.activeTab)?.st  // as stored: the live values may not be applied yet
    const sp = phoneSpot(st?.view ?? s.view, st ? st.boardSeries : s.boardSeries)
    const again = reopen.current; reopen.current = null  // "Open in new tab" from a photo: the new tab shows it too
    setTab(again != null ? 'lib' : sp.tab); setBoard(again != null ? null : sp.board); setPhoto(again); setCameFrom(null); setSelecting(false); setDevices(!!sp.devices && again == null)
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
  // new ratings, labels and edits made outside LPL (darktable on the PC): the open folder only, or the whole library
  const refresh = () => { s.toast('Refreshing…'); refreshFromDisk(s.filters.folder || '', s.toast, s.reload).catch(e => s.toast(String(e.message || e))) }
  const bell = <NoticeBell phone />
  const moreBtn = <button className="iconbtn" aria-label="More options" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(true)}>{IC.more}</button>
  const menuItems: ([string, () => void] | null)[] = onLib
    ? [['Select…', () => setSelecting(true)], [s.filters.folder ? 'Refresh this folder from disk' : 'Refresh from disk', refresh], ['Open in new tab', openNewTab], s.isLocal ? null : ['Devices', () => setDevices(true)],
       ['Settings › Layout & views', () => setSettings('layout')], [`Make this the default for ${PAGE_NAME[lpg]}`, makeDefault]]
    : [['Open in new tab', openNewTab], s.isLocal || devices ? null : ['Devices', () => setDevices(true)],
       ['Settings', () => setSettings(board != null ? 'board' : devices ? 'devices' : tab === 'folders' ? 'layout-folders' : 'layout')]]
  // the open tab's name (its own title if it has one), first on the line under the page title
  const curTab = s.tabs.find(t => t.id === s.activeTab)
  const tabName = curTab ? (curTab.title || tabTitle({ ...curTab, st: { ...curTab.st, ...s.liveTab() } }, s.series, s.seriesFolders)) : ''
  // tapping the tab's name (or the title when it is the tab's own name) renames the tab
  const renameTab = async () => {
    if (!curTab) return
    const v = await ask({ title: 'Name this tab', field: 'Tab name', initial: curTab.title || tabName, ok: 'Rename',
      text: 'Shown at the top while this tab is open, and in the tabs overview. Empty: the automatic name again.' })
    if (v != null) s.renameTab(curTab.id, v === tabName && !curTab.title ? '' : v)
  }
  const withTab = (sub: React.ReactNode) => tabName
    ? <><span className="mhead-tab ellipsis" role="button" tabIndex={0} title={`Tab: ${tabName}. Tap to rename`} onClick={renameTab}><span className="mhead-tab-k">Tab</span>{tabName}</span><span className="mhead-dot" aria-hidden="true">·</span>{sub}</>
    : sub
  // the open tab's name is the header's big line, the page and what it shows under it
  // 4 Dec (owner): the tab's automatic name too ("All photos", "Grecia · ★4+"), not only one given by hand
  const H = (page: string, sub: React.ReactNode) => tabName
    ? { title: tabName, onTitle: renameTab, sub: <><span className="mhead-page">{page}</span>{sub != null && <span className="mhead-dot" aria-hidden="true">·</span>}{sub}</> }
    : { title: page, sub: withTab(sub) }
  const libSub = <><span className="ellipsis">{fmtCount(s.total)} photos · {scope}</span>{!cameFrom && scope !== 'all folders' && <button className="subx" aria-label="Show all folders" onClick={clearScope}>×</button>}</>
  let header: React.ReactNode
  if (devices)  header = <MHeader {...H('Devices', null)} onBack={closeDevices} large={lay.header === 'large'} right={<>{bell}{tabsBtn}{moreBtn}</>} />
  else if (photo != null) header = null  // the photo page has its own header
  else if (board != null) {
    const title = targetName(targetOf(board), s.series, s.seriesFolders) || 'Series'
    header = <MHeader title={title} onBack={() => { setBoard(null); s.setView('grid') }} backLabel="Back to all series" right={<>{bell}{devBtn}{tabsBtn}{moreBtn}</>}
      titleNode={<button className="mtitle" aria-label={`${title}. Open the series tree to switch folder or series`} onClick={() => setTree(true)}>
        {board < 0 && <span style={{ color: 'var(--accent)', display: 'inline-flex', flex: '0 0 auto' }}><FolderIcon size={20} /></span>}
        <span className="display">{title}</span>
        <span className="mtitle-chev"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg></span>
      </button>} />
  } else if (tab === 'lib') header = <MHeader {...H('Library', libSub)} large={lay.header === 'large'} onBack={cameFrom ? () => goTab(cameFrom) : undefined} backLabel={cameFrom === 'folders' ? 'Back to Folders' : 'Back to Series'}
   
    right={<><button className={'iconbtn' + (search ? ' on' : '')} aria-label="Search" aria-expanded={search} onClick={() => { if (search && !s.filters.q) setSearch(false); else setSearch(true) }}>{IC.search}</button>{bell}{devBtn}{tabsBtn}{moreBtn}</>} />
  else if (tab === 'folders') header = <MHeader {...H('Folders', <span className="ellipsis">folders on disk</span>)} large={lay.header === 'large'}
    right={<><button className={'iconbtn' + (fSearch ? ' on' : '')} aria-label="Search folders" aria-expanded={fSearch} onClick={() => { if (fSearch) setFFind(''); setFSearch(!fSearch) }}>{IC.search}</button>{bell}{devBtn}{tabsBtn}{moreBtn}</>} />
  else header = <MHeader {...H('Series', <span className="ellipsis">{`${s.series.length} series${s.seriesFolders.length ? ` · ${s.seriesFolders.length} folders` : ''}`}</span>)} large={lay.header === 'large'}
    right={<><button className="iconbtn" aria-label="New series" onClick={() => setNewSeries(true)}>{IC.plus}</button>{bell}{devBtn}{tabsBtn}{moreBtn}</>} />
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
      <NasDialog />
      {header}
      {onLib && search && (
        <div className="msearch">
          <input className="input" autoFocus={!s.filters.q} placeholder="Search filename, folder, tag, lens…" value={s.filters.q || ''} onChange={e => s.patchFilters({ q: e.target.value })} aria-label="Search" />
          <button className="iconbtn" aria-label="Close search" onClick={() => { s.patchFilters({ q: '' }); setSearch(false) }}>{IC.close}</button>
        </div>
      )}
      {!devices && tab === 'folders' && photo == null && board == null && fSearch && (
        <div className="msearch">
          <input className="input" autoFocus placeholder="Find a folder by name" value={fFind} onChange={e => setFFind(e.target.value)} aria-label="Find a folder" />
          <button className="iconbtn" aria-label="Close search" onClick={() => { setFFind(''); setFSearch(false) }}>{IC.close}</button>
        </div>
      )}
      {onLib && (selecting
        ? <div className="mview">
            {/* 4 Dec (owner): only ✕ and the count up here; every action is in the bar at the bottom */}
            <button className="iconbtn" aria-label="Done selecting" onClick={() => { setSelecting(false); s.setSel([]) }}>{IC.close}</button>
            <span className="grow" style={{ fontWeight: 600 }}>{s.sel.length ? `${s.sel.length} selected` : 'Tap photos to select them'}</span>
            {!s.sel.length && <button className="btn big" onClick={() => s.selectAll()}>All</button>}
          </div>
        : <ViewBar layout={TL.layout} page={TL.page} onSort={() => setSheet('sort')} onFilter={() => setSheet('filter')} setLayout={TL.setLayout} />)}
      <div key={s.activeTab} style={{ flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        {devices ? <WorkView />
          : photo != null ? <PhonePhotoPage id={photo} onBack={() => setPhoto(null)}
              onNewTab={() => { reopen.current = photo; openNewTab() }}
              onOpenFolder={folder => { s.patchFilters({ folder, series: null, series_folder: null, tag: null, month: null }); goTab('lib'); setCameFrom('folders') }}
              onOpenSeries={openBoard} />
          : board != null ? <div className="mboard"><SeriesView /></div>
          : tab === 'lib' ? <PhonePhotos key={lpg} pg={lpg} selecting={selecting} onOpen={openPhoto} onLong={p => { setSelecting(true); s.setSel(s.sel.includes(p.id) && selecting ? s.sel : [...(selecting ? s.sel : []), p.id]) }} seriesName={seriesName} />
          : tab === 'folders' ? <FoldersViewMobile find={fSearch ? fFind : ''} onOpen={() => { goTab('lib'); setCameFrom('folders') }} />
          : tab === 'series' ? <SeriesTab board={openBoard} open={id => { s.patchFilters({ series: id > 0 ? id : null, series_folder: id < 0 ? -id : null, folder: null, tag: null, month: null }); s.setSort([{ f: 'custom', d: 'asc' }]); s.setGroup(false); goTab('lib'); setCameFrom('series') }} />
          : <WorkView />}
      </div>
      {selecting && s.sel.length > 0 && photo == null && !devices && (
        // 4 Dec: the actions take the bottom bar's place while selecting (as Android's gallery apps), full-height buttons
        // in equal columns; the count is in the header
        <div className="mselbar" role="toolbar" aria-label={`Actions for ${s.sel.length} selected`}>
          <button className="btn primary big" onClick={() => setSheet('edit')}>Rate & tag</button>
          {(() => { const ids = selectionIds(s.items.map(x => x.id), s.sel)  // only the selected photos
            // fix 1: the same device picker as the photo page (devices by name, the last one used preselected)
            return <EditOnDevice ids={ids} start={ids[0]} series={list.series} title={list.title} place={list.place} label="darktable" className="btn big" /> })()}
          {s.sel.length === 1 && (() => { const p = s.items.find(x => x.id === s.sel[0])  // the one selected photo's page
            return p ? <button className="btn big" onClick={() => openPhoto(p)}>Open</button> : null })()}
          <button className="btn big" aria-haspopup="dialog" onClick={() => setSheet('more')}>More</button>
        </div>
      )}
      {(onLib || (tab === 'folders' && !devices && board == null) || (photo != null && !devices)) && (s.libCanUndo || s.libCanRedo) && !s.toastAct && (
        // rating, labels, tags and hide in the library can be undone (also from the toast's Undo)
        <UndoBar className="mundo" canUndo={s.libCanUndo} canRedo={s.libCanRedo} onUndo={s.libUndo} onRedo={s.libRedo} />
      )}
      {lay.tabsWhere === 'strip' && <TabsStrip onOverview={() => setTabsOpen(true)} />}
      {!(selecting && s.sel.length > 0 && photo == null && !devices) && <nav className="mtabs">
        {barItems.map(([k, l, on, go]) => { const sel = on && !tabsOpen
          return <button key={k} className={sel ? 'on' : ''} aria-current={sel ? 'page' : undefined} onClick={() => { setTabsOpen(false); go() }}><i />{l}</button> })}
        {lay.tabsWhere === 'bar' && (
          <button className={'mtabs-tabs' + (tabsOpen ? ' on' : '')} aria-current={tabsOpen ? 'page' : undefined} aria-label={`Tabs: ${s.tabs.length} open`}
            onClick={() => setTabsOpen(!tabsOpen)}><i /><span className="mtabs-l">Tabs<span className="mtabs-n" aria-hidden="true">{s.tabs.length}</span></span></button>
        )}
      </nav>}
      {askNode}
      {menu && <MenuSheet items={menuItems} onClose={() => setMenu(false)} footer={<VersionLine />} />}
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
      {sheet === 'more' && (() => {  // 4 Dec: the selection's less used actions
        const ps = s.selPhotos, hidden = ps.length > 0 && ps.every(p => p.hidden), allSel = s.items.length > 0 && s.sel.length >= s.items.length
        const close = () => setSheet('')
        return <Sheet title={`${s.sel.length} selected`} onClose={close}>
          <button className="btn big" onClick={() => { if (allSel) s.setSel([]); else s.selectAll(); close() }}>{allSel ? 'Select none' : 'Select all'}</button>
          {!allSel && <button className="btn big" onClick={() => { s.setSel([]); close() }}>Select none</button>}
          {(() => { const ids = selectionIds(s.items.map(x => x.id), s.sel)  // 8 Dec: download to the phone
            return <>
              <button className="btn big" onClick={() => { downloadPhotos(ids, 'original'); close() }}>{downloadLabel('original', ids.length)}</button>
              <button className="btn big" onClick={() => { downloadPhotos(ids, 'jpeg'); close() }}>{downloadLabel('jpeg', ids.length)}</button>
              {!s.isLocal && fullDevices(s.agents).map(d => <button key={d.id} className="btn big" onClick={() => { downloadFull(ids, s.toast, {}, d); close() }}>{fullOnLabel(ids.length, d)}</button>)}
            </> })()}
          <button className="btn big" onClick={() => { s.hidePhotos(s.sel, !hidden); close() }}>{hidden ? 'Unhide' : 'Hide from the library'}</button>
          {(() => {  // 4 Dec (owner): show when the selected photos are already in the tray; then the button takes them out
            const inTray = new Set(tray.get()), there = s.sel.filter(id => inTray.has(id)).length, allIn = there > 0 && there === s.sel.length
            return allIn
              ? <button className="btn big" aria-pressed="true" onClick={() => { tray.remove(s.sel); s.toast(`${there} taken out of the tray`); close() }}>✓ In the tray · take out</button>
              : <button className="btn big" onClick={() => { const n = tray.add(selectionIds(s.items.map(x => x.id), s.sel)); s.toast(`${n} added to the tray · open a series as Strip to place them`); close() }}>
                  Add to the tray{there > 0 ? ` (${there} already in it)` : ''}</button>
          })()}
        </Sheet>
      })()}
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

function FoldersViewMobile({ onOpen, find }: { onOpen: () => void; find: string }) {
  const s = useStore()
  const T = useFolderTiles(s.activeTab)
  // FoldersView switches to view 'grid' when a folder is opened; follow it back to the Library tab
  useEffect(() => { if (s.view === 'grid') onOpen() }, [s.view])
  return (
    <div style={{ position: 'relative', flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <FoldersView tiles={{ perRow: T.perRow, info: T.info }} find={find} />
      <PerRowControl perRow={T.perRow} setPerRow={T.setPerRow} min={T.min} max={T.max} what="Folder tiles" />
    </div>
  )
}
