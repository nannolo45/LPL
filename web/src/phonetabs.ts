// SPDX-License-Identifier: GPL-3.0-or-later
// The phone layout shows the same tabs as the desktop; this says where on the phone a tab's view is shown.
import type { View } from './store'
import { clampPerRow, clampTiles, clampZoom, type Layout } from './phonelayout.ts'

export type PhoneTab = 'lib' | 'folders' | 'series'

/** Where the phone shows a tab with this view: the bottom-bar tab, the board to open, and a note when the
 *  phone cannot show that view (it then shows the grid; the tab itself keeps its view). devices: the Devices
 *  page is opened (it is a page of its own with a back arrow, reached from the header; it used to be a
 *  fourth bottom tab). */
export function phoneSpot(view: View, boardSeries: number | null): { tab: PhoneTab; board: number | null; note?: string; devices?: boolean } {
  switch (view) {
    case 'grid': return { tab: 'lib', board: null }
    case 'folders': return { tab: 'folders', board: null }
    case 'work': return { tab: 'lib', board: null, devices: true }
    case 'board': return boardSeries != null ? { tab: 'series', board: boardSeries } : { tab: 'series', board: null }
    case 'list': return { tab: 'lib', board: null, note: 'List: shown as the grid on the phone' }
    case 'timeline': return { tab: 'lib', board: null, note: 'Timeline: shown as the grid on the phone' }
    default: return { tab: 'lib', board: null, note: 'Send to NAS: shown as the grid on the phone' }
  }
}

// ------------------------------------------------------------ what each tab keeps on the phone (docs/phone-library-ui.md)
// Beside the desktop's tab state (store.tsx, "lpl.tabs"): the layout, photos per row (upright and sideways) and the
// grid's scroll position, per tab and page (key "<tab id>/<page>"), in localStorage "lpl.phone.tabs". Values left
// out follow the page's default.

// Folders (page "folders-tiles"): tilesUp / tilesSide, the tiles per row. Board (page "board"): zoom, its photo size.
export interface PhoneTabState { layout?: Layout; perRowUp?: number; perRowSide?: number; scroll?: number; tilesUp?: number; tilesSide?: number; zoom?: number }
export type PhoneTabs = Record<string, PhoneTabState>

const LAYOUTS: Layout[] = ['grid', 'justified', 'list', 'compact']
export function cleanPhoneTab(v: any): PhoneTabState {
  const o: PhoneTabState = {}
  if (!v || typeof v !== 'object') return o
  if (LAYOUTS.includes(v.layout)) o.layout = v.layout
  if (v.perRowUp != null) o.perRowUp = clampPerRow(v.perRowUp, 'up')
  if (v.perRowSide != null) o.perRowSide = clampPerRow(v.perRowSide, 'side')
  if (v.tilesUp != null) o.tilesUp = clampTiles(v.tilesUp, 'up')
  if (v.tilesSide != null) o.tilesSide = clampTiles(v.tilesSide, 'side')
  if (v.zoom != null) o.zoom = clampZoom(v.zoom)
  if (typeof v.scroll === 'number' && v.scroll >= 0 && Number.isFinite(v.scroll)) o.scroll = Math.round(v.scroll)
  return o
}
export const phoneTabKey = (tab: string, page: string) => tab + '/' + page
/** Read the stored map; `ids` (the open tabs) drops the state of tabs that were closed. */
export function readPhoneTabs(raw: string | null, ids?: string[]): PhoneTabs {
  let o: any = {}
  try { o = JSON.parse(raw || '{}') } catch { o = {} }
  const out: PhoneTabs = {}
  if (!o || typeof o !== 'object') return out
  for (const k of Object.keys(o)) if (!ids || ids.includes(k.split('/')[0])) out[k] = cleanPhoneTab(o[k])
  return out
}
export const writePhoneTabs = (m: PhoneTabs) => JSON.stringify(m)
export const patchPhoneTab = (m: PhoneTabs, id: string, p: PhoneTabState): PhoneTabs => ({ ...m, [id]: cleanPhoneTab({ ...m[id], ...p }) })
/** A duplicated tab gets a copy of what the original keeps, for every page. */
export function copyPhoneTabs(m: PhoneTabs, from: string, to: string): PhoneTabs {
  const out = { ...m }
  for (const k of Object.keys(m)) if (k.split('/')[0] === from) out[to + k.slice(from.length)] = { ...m[k] }
  return out
}
