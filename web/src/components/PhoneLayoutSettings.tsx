// SPDX-License-Identifier: GPL-3.0-or-later
// Settings › Layout & views (phone only; docs/phone-library-ui.md §4). Kept in this browser (localStorage
// "lpl.phone.layout"), not on the server: the phone's layouts are not the desktop's.
import { useState } from 'react'
import { DEFAULT_PHONE_LAYOUT, PAGE_NAME, type GroupBy, type LayoutPage, type PageLayout, type PhoneLayoutSettings as LayoutSettings, type Shows } from '../phonelayout'
import { setPhoneLayout, usePhoneLayout } from '../phonestate'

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

export function PhoneLayoutSettings() {
  const st = usePhoneLayout()
  const [pg, setPg] = useState<LayoutPage>('lib')
  const p = st.pages[pg]
  const setP = (q: Partial<PageLayout>) => setPhoneLayout(s => ({ ...s, pages: { ...s.pages, [pg]: { ...s.pages[pg], ...q } } }))
  const set = (q: Partial<LayoutSettings>) => setPhoneLayout(s => ({ ...s, ...q }))
  return (
    <div className="col" style={{ gap: 14 }} aria-label="Layout and views">
      <b>Per page</b>
      <div className="seg" role="group" aria-label="Page">
        {(['lib', 'folders', 'series'] as LayoutPage[]).map(k => <button key={k} className={pg === k ? 'on' : ''} aria-pressed={pg === k} onClick={() => setPg(k)}>{PAGE_NAME[k]}</button>)}
      </div>
      <span className="small muted" style={{ marginTop: -8 }}>{pg === 'lib' ? 'The Library tab.' : pg === 'folders' ? 'The photos of a folder opened from the Folders tab.' : 'A series’ photos in order (“Photos in order” on the Series tab).'} The board has its own settings under Board.</span>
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
