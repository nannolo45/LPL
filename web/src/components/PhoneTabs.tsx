// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's open tabs (docs/phone-library-ui.md §3): the tabs overview (a full-screen layer, Back closes it)
// and the strip of tab names above the bottom bar (Settings › Layout & views › where open tabs show).
import { useEffect, useRef, useState } from 'react'
import { api, Photo } from '../api'
import { useStore, WTab } from '../store'
import { useBackLayer } from '../back'
import { phoneSpot, phoneTabKey } from '../phonetabs'
import { activeFilters, isListType, Layout, LayoutPage, pageLayout } from '../phonelayout'
import { copyPhoneTab, getPhoneTab, prunePhoneTabs, usePhoneLayout } from '../phonestate'
import { tabTitle } from './Tabs'
import { Thumb } from './Library'
import { IC } from './PhoneLibrary'

const LNAME: Record<Layout, string> = { grid: 'grid', justified: 'justified', list: 'list', compact: 'compact list' }

/** What a tab holds, in one line: "Library · ★4+ · grid 3 / row". */
function useTabLine() {
  const st = usePhoneLayout()
  return (t: WTab) => {
    const sp = phoneSpot(t.st.view, t.st.boardSeries)
    if (sp.devices) return 'Devices'
    if (sp.tab === 'series') return sp.board != null ? 'Series board' : 'Series'
    if (sp.tab === 'folders') return 'Folders'
    const f = t.st.filters || {}
    const pg: LayoutPage = f.series || f.series_folder ? 'series' : f.folder ? 'folders' : 'lib'
    const own = st.tabRemembers ? getPhoneTab(phoneTabKey(t.id, pg)) : {}
    const pl = st.pages[pg]
    const lay = own.layout || pageLayout(pl)
    const n = own.perRowUp || pl.perRowUp
    const a = activeFilters(f)
    return ['Library', a.length ? (a.length === 1 ? a[0] : `${a.length} filters`) : '', isListType(lay) ? LNAME[lay] : `${LNAME[lay]} ${n} / row`, sp.note ? sp.note.split(':')[0] + ' on the desktop' : ''].filter(Boolean).join(' · ')
  }
}

/** The first nine photos of each tab, for its card (fetched once per opening of the overview). */
function useMosaics(tabs: WTab[]) {
  const s = useStore()
  const [m, setM] = useState<Record<string, Photo[]>>({})
  useEffect(() => {
    let live = true
    tabs.forEach(t => {
      if (t.id === s.activeTab && s.items.length) { setM(x => ({ ...x, [t.id]: s.items.slice(0, 9) })); return }
      api.query(t.st.sort, t.st.filters || {}, 0, 9, s.seed).then(r => { if (live) setM(x => ({ ...x, [t.id]: r.items })) }).catch(() => {})
    })
    return () => { live = false }
  }, [tabs.map(t => t.id).join()])
  return m
}

export function TabsOverview({ onClose }: { onClose: () => void }) {
  const s = useStore()
  useBackLayer(true, onClose)
  const tabs = s.tabs.map(t => (t.id === s.activeTab ? { ...t, st: s.liveTab() } : t))
  const mos = useMosaics(tabs)
  const line = useTabLine()
  const [menu, setMenu] = useState<string | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const timer = useRef(0), longed = useRef(false)
  useEffect(() => { prunePhoneTabs(s.tabs.map(t => t.id)) }, [s.tabs.length])
  const press = (id: string) => ({
    onPointerDown: () => { longed.current = false; window.clearTimeout(timer.current); timer.current = window.setTimeout(() => { longed.current = true; setMenu(id) }, 480) },
    onPointerUp: () => window.clearTimeout(timer.current), onPointerCancel: () => window.clearTimeout(timer.current),
    onPointerLeave: () => window.clearTimeout(timer.current),
    onContextMenu: (e: React.MouseEvent) => { e.preventDefault(); setMenu(id) },
  })
  const duplicate = (t: WTab) => { copyPhoneTab(t.id, s.newTab(t.st, (t.title || tabTitle(t, s.series, s.seriesFolders)) + ' (copy)')) }
  return (
    <div className="mfull" role="dialog" aria-label="Open tabs">
      <div className="mhead">
        <div className="mhead-t"><span className="display">{tabs.length} tab{tabs.length > 1 ? 's' : ''}</span></div>
        <div className="mhead-r">
          {tabs.length > 1 && <button className="btn big" onClick={() => tabs.filter(t => t.id !== s.activeTab).forEach(t => s.closeTab(t.id))}>Close others</button>}
          <button className="btn primary big" onClick={onClose}>Done</button>
        </div>
      </div>
      <div className="scroll">
        <div className="mtabgrid" role="tablist" aria-label="Tabs">
          {tabs.map(t => {
            const title = tabTitle(t, s.series, s.seriesFolders)
            const on = t.id === s.activeTab
            return (
              <div key={t.id} className={'mtabcard' + (on ? ' on' : '')} role="tab" aria-selected={on}>
                <button className="mtabcard-b" aria-label={`${title}${on ? ', open now' : ''}`} {...press(t.id)}
                  onClick={() => { if (longed.current) { longed.current = false; return } if (editing !== t.id) { s.switchTab(t.id); onClose() } }}>
                  <span className="mosaic">{Array.from({ length: 9 }, (_, i) => { const p = mos[t.id]?.[i]; return <span key={i}>{p && <Thumb p={p} />}</span> })}</span>
                </button>
                {editing === t.id
                  ? <input autoFocus className="input" style={{ height: 36, fontSize: 14 }} defaultValue={t.title || title} aria-label="Tab name"
                      onBlur={e => { s.renameTab(t.id, e.target.value === title && !t.title ? '' : e.target.value); setEditing(null) }}
                      onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); if (e.key === 'Escape') setEditing(null) }} />
                  : <span className="mtabcard-n ellipsis">{title}</span>}
                <span className="mtabcard-l ellipsis">{line(t)}</span>
                {tabs.length > 1 && <button className="mtabcard-x" aria-label={`Close ${title}`} onClick={() => s.closeTab(t.id)}>{IC.close}</button>}
                {menu === t.id && (
                  <div className="mtabcard-menu" role="menu">
                    <button role="menuitem" onClick={() => { setMenu(null); setEditing(t.id) }}>Rename</button>
                    <button role="menuitem" onClick={() => { setMenu(null); duplicate(t) }}>Duplicate</button>
                    <button role="menuitem" onClick={() => setMenu(null)}>Cancel</button>
                  </div>
                )}
              </div>
            )
          })}
          <button className="mtabcard new" onClick={() => { s.newTab(); onClose() }} aria-label="New tab, showing all photos">
            <span className="mosaic empty">{IC.plus}</span>
            <span className="mtabcard-n">New tab</span>
            <span className="mtabcard-l">Library, all photos</span>
          </button>
        </div>
        <p className="small muted" style={{ padding: '4px 16px 16px' }}>Press and hold a tab to rename or duplicate it. The same tabs as on the desktop in this browser.</p>
      </div>
    </div>
  )
}

/** Tab names in a row above the bottom bar: tap switches, + adds one, press and hold opens the overview. */
export function TabsStrip({ onOverview }: { onOverview: () => void }) {
  const s = useStore()
  const timer = useRef(0)
  return (
    <div className="mtabstrip" role="tablist" aria-label="Tabs">
      {s.tabs.map(t => {
        const on = t.id === s.activeTab
        const title = tabTitle(on ? { ...t, st: s.liveTab() } : t, s.series, s.seriesFolders)
        return <button key={t.id} role="tab" aria-selected={on} className={'chip' + (on ? ' on' : '')} onClick={() => s.switchTab(t.id)}
          onPointerDown={() => { window.clearTimeout(timer.current); timer.current = window.setTimeout(onOverview, 520) }}
          onPointerUp={() => window.clearTimeout(timer.current)} onPointerCancel={() => window.clearTimeout(timer.current)}>{title}</button>
      })}
      <button className="chip" aria-label="New tab" onClick={() => s.newTab()}>+</button>
      <button className="chip" aria-label="All tabs" onClick={onOverview}>⋯</button>
    </div>
  )
}
