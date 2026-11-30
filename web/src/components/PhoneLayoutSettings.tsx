// SPDX-License-Identifier: GPL-3.0-or-later
// Settings › Layout & views (phone only; docs/phone-library-ui.md §4 and its follow-up: Board, Folders tiles). Kept in this browser (localStorage
// "lpl.phone.layout"), not on the server: the phone's layouts are not the desktop's.
import { useState } from 'react'
import { BOARD_SIZES, BOARD_ZOOM, boardSize, DEFAULT_PHONE_LAYOUT, PAGE_NAME, type BoardShows, type GroupBy, type LayoutPage, type PageLayout, type PhoneLayoutSettings as LayoutSettings, type Shows } from '../phonelayout'
import { setPhoneLayout, usePhoneLayout } from '../phonestate'
import { setSetting, useSettings } from '../settings'

function Seg<T extends string | number | boolean>({ label, value, opts, set }: { label: string; value: T; opts: [T, string][]; set: (v: T) => void }) {
  return (
    <div className="col" style={{ gap: 4 }}>
      <span className="small muted">{label}</span>
      <div className="seg" role="group" aria-label={label}>
        {opts.map(([v, l]) => <button key={String(v)} className={value === v ? 'on' : ''} aria-pressed={value === v} onClick={() => set(v)}>{l}</button>)}
      </div>
    </div>
  )
}

const GROUPS: Record<LayoutPage, [GroupBy, string][]> = {
  lib: [['sort', 'as sorted'], ['none', 'none'], ['day', 'day'], ['month', 'month'], ['folder', 'folder']],
  folders: [['sort', 'as sorted'], ['none', 'none'], ['day', 'day'], ['month', 'month'], ['folder', 'folder']],
  series: [['sort', 'as sorted'], ['none', 'none'], ['day', 'day'], ['month', 'month'], ['series', 'series']],
}
const SHOWS: [keyof Shows, string][] = [['stars', 'Stars'], ['labels', 'Colour labels'], ['name', 'File name'], ['edited', 'Edited mark'], ['bw', 'B&W tag']]
const n = (lo: number, hi: number) => Array.from({ length: hi - lo + 1 }, (_, i) => [lo + i, String(lo + i)] as [number, string])

const Check = ({ on, set, children }: { on: boolean; set: (v: boolean) => void; children: React.ReactNode }) => (
  <label className="row" style={{ minHeight: 40, gap: 10 }}>
    <input type="checkbox" checked={on} onChange={e => set(e.target.checked)} style={{ width: 20, height: 20 }} />{children}
  </label>
)

/** Folders: the Folders tab's tiles (per row upright and sideways, photo count and dates on them). */
function FolderTilesSettings() {
  const st = usePhoneLayout()
  const ft = st.folderTiles
  const set = (q: Partial<typeof ft>) => setPhoneLayout(s => ({ ...s, folderTiles: { ...s.folderTiles, ...q } }))
  return (
    <div className="col" style={{ gap: 14 }} aria-label="Folder tiles">
      <span className="small muted" style={{ marginTop: -4 }}>The tiles of the Folders tab. The − n / row + button on Folders changes them too{st.tabRemembers ? ' (for that tab)' : ''}.</span>
      <Seg label="Tiles per row, upright" value={ft.perRowUp} opts={n(1, 4)} set={v => set({ perRowUp: v })} />
      <Seg label="Tiles per row, sideways" value={ft.perRowSide} opts={n(2, 8)} set={v => set({ perRowSide: v })} />
      <Check on={ft.info} set={v => set({ info: v })}>Photo count and dates on the tiles</Check>
    </div>
  )
}

/** Board: photo size (the zoom a board opens at on the phone), marks on photos, snap to grid; then the board's other
 *  settings (shared with the desktop's Settings › Board, saved in the library). */
function BoardLayoutSettings({ more }: { more?: React.ReactNode }) {
  const st = usePhoneLayout()
  const opt = useSettings()
  const b = st.board
  const set = (q: Partial<BoardShows>) => setPhoneLayout(s => ({ ...s, board: { ...s.board, ...q } }))
  const z = opt.boardZoomPhone
  return (
    <div className="col" style={{ gap: 14 }} aria-label="Board layout">
      <span className="small muted" style={{ marginTop: -4 }}>A series’ or folder’s board on this phone.</span>
      <div className="col" style={{ gap: 4 }}>
        <Seg label="Photo size" value={boardSize(z)} opts={BOARD_SIZES.map(([l]) => [l, l] as [string, string])} set={v => setSetting('boardZoomPhone', BOARD_SIZES.find(x => x[0] === v)![1])} />
        <div className="row" style={{ gap: 8 }}>
          <input type="range" className="grow" min={BOARD_ZOOM[0]} max={BOARD_ZOOM[1]} step={5} value={z} aria-label="Photo size on the board" onChange={e => setSetting('boardZoomPhone', +e.target.value)} />
          <span className="small" style={{ minWidth: 44, textAlign: 'right' }}>{z}%</span>
        </div>
        <span className="small muted">The zoom a board opens at.{st.tabRemembers ? ' Each tab remembers its own (pinch to change it).' : ''}</span>
      </div>
      <div className="col" style={{ gap: 4 }}>
        <span className="small muted">Shown on photos</span>
        <Check on={b.name} set={v => set({ name: v })}>File name</Check>
        <Check on={b.stars} set={v => set({ stars: v })}>Stars</Check>
        <Check on={b.labels} set={v => set({ labels: v })}>Colour labels</Check>
        <Check on={opt.boardNumbers} set={v => setSetting('boardNumbers', v)}>Reading-order numbers</Check>
      </div>
      <Check on={opt.boardSnap} set={v => setSetting('boardSnap', v)}>Snap to a grid</Check>
      <span className="small muted" style={{ marginTop: -10 }}>Photos, notes and frames land on a 20 px grid when you let go. Shared with the desktop.</span>
      {more && <><div className="hr" /><b>More board settings</b>{more}</>}
    </div>
  )
}

type SettingsPage = LayoutPage | 'board'

export function PhoneLayoutSettings({ start, boardSettings }: { start?: SettingsPage; boardSettings?: React.ReactNode } = {}) {
  const st = usePhoneLayout()
  const [sp, setPg] = useState<SettingsPage>(start ?? 'lib')
  const pg: LayoutPage = sp === 'board' ? 'lib' : sp
  const p = st.pages[pg]
  const setP = (q: Partial<PageLayout>) => setPhoneLayout(s => ({ ...s, pages: { ...s.pages, [pg]: { ...s.pages[pg], ...q } } }))
  const set = (q: Partial<LayoutSettings>) => setPhoneLayout(s => ({ ...s, ...q }))
  return (
    <div className="col" style={{ gap: 14 }} aria-label="Layout and views">
      <b>Per page</b>
      <div className="seg" role="group" aria-label="Page">
        {(['lib', 'folders', 'series', 'board'] as SettingsPage[]).map(k => <button key={k} className={sp === k ? 'on' : ''} aria-pressed={sp === k} onClick={() => setPg(k)}>{k === 'board' ? 'Board' : PAGE_NAME[k]}</button>)}
      </div>
      {sp === 'board' ? <BoardLayoutSettings more={boardSettings} /> : <>
      {sp === 'folders' && <><b style={{ marginTop: -4 }}>Folder tiles</b><FolderTilesSettings /><b>A folder’s photos</b></>}
      <span className="small muted" style={{ marginTop: -8 }}>{pg === 'lib' ? 'The Library tab.' : pg === 'folders' ? 'The photos of a folder opened from the Folders tab.' : 'A series’ photos in order (“Photos in order” on the Series tab).'}</span>
      <Seg label="Opens as" value={p.start} opts={[['grid', 'Grid type'], ['list', 'List type']]} set={v => setP({ start: v })} />
      <Seg label="Grid type" value={p.gridKind} opts={[['grid', 'Squares'], ['justified', 'Justified']]} set={v => setP({ gridKind: v })} />
      <Seg label="List type" value={p.listKind} opts={[['list', 'List'], ['compact', 'Compact list']]} set={v => setP({ listKind: v })} />
      <Seg label="Photos per row, upright" value={p.perRowUp} opts={n(1, 6)} set={v => setP({ perRowUp: v })} />
      <Seg label="Photos per row, sideways" value={p.perRowSide} opts={n(1, 10)} set={v => setP({ perRowSide: v })} />
      <Seg label="Group by" value={p.groupBy} opts={GROUPS[pg]} set={v => setP({ groupBy: v })} />
      <div className="col" style={{ gap: 4 }}>
        <span className="small muted">Shown on photos</span>
        {SHOWS.map(([k, l]) => (
          <label key={k} className="row" style={{ minHeight: 40, gap: 10 }}>
            <input type="checkbox" checked={p.show[k]} onChange={e => setP({ show: { ...p.show, [k]: e.target.checked } })} style={{ width: 20, height: 20 }} />{l}
          </label>
        ))}
        <span className="small muted">At 5 photos per row the marks get smaller; at 6 and more they are hidden.</span>
      </div>
      </>}
      <div className="hr" />
      <b>Everywhere</b>
      <Seg label="Open tabs show as" value={st.tabsWhere} opts={[['bar', 'Tabs button'], ['strip', 'Strip of names'], ['header', 'Number in header']]} set={v => set({ tabsWhere: v })} />
      <Seg label="Header" value={st.header} opts={[['compact', 'Compact'], ['large', 'Large title']]} set={v => set({ header: v })} />
      <label className="row" style={{ minHeight: 40, gap: 10 }}>
        <input type="checkbox" checked={st.tabRemembers} onChange={e => set({ tabRemembers: e.target.checked })} style={{ width: 20, height: 20 }} />
        Each tab remembers its layout
      </label>
      <span className="small muted" style={{ marginTop: -10 }}>Off: the grid / list switch and photos per row change the page’s default.</span>
      <div className="col" style={{ gap: 4 }}>
        <span className="small muted">Bottom bar (Library, Folders and Series are always there)</span>
        <label className="row" style={{ minHeight: 40, gap: 10 }}><input type="checkbox" checked={st.barBoard} onChange={e => set({ barBoard: e.target.checked })} style={{ width: 20, height: 20 }} />Board</label>
        <label className="row" style={{ minHeight: 40, gap: 10 }}><input type="checkbox" checked={st.barDevices} onChange={e => set({ barDevices: e.target.checked })} style={{ width: 20, height: 20 }} />Devices</label>
      </div>
      <button className="btn big" onClick={() => setPhoneLayout(() => DEFAULT_PHONE_LAYOUT)}>Reset layouts and views</button>
      <span className="small muted">Stored in this browser on this phone.</span>
    </div>
  )
}
