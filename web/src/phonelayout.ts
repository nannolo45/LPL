// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's library layouts (docs/phone-library-ui.md): grid, justified, list and compact list, photos per
// row (upright and sideways), group by, what shows on photos, and the "Layout & views" settings. Pure parts
// (labels, clamping, justified rows, settings defaults) are tested in tests/phonelayout.test.ts.
// Stored in this browser only (localStorage "lpl.phone.layout"), like the rest of the phone's own UI state.
import type { Filters, Photo, SortLevel } from './api'
import { fmtMonth, leaf } from './fields.ts'
import { datesText } from './dates.ts'

export type Layout = 'grid' | 'justified' | 'list' | 'compact'
export type LayoutPage = 'lib' | 'folders' | 'series'
export type Orient = 'up' | 'side'
export type GroupBy = 'sort' | 'none' | 'day' | 'month' | 'folder' | 'series'
export interface Shows { stars: boolean; labels: boolean; name: boolean; edited: boolean; bw: boolean }
export interface PageLayout {
  /** what the page opens as, and which grid-type and list-type layout the toolbar's switch toggles between */
  start: 'grid' | 'list'; gridKind: 'grid' | 'justified'; listKind: 'list' | 'compact'
  perRowUp: number; perRowSide: number
  groupBy: GroupBy
  show: Shows
}
export interface PhoneLayoutSettings {
  pages: Record<LayoutPage, PageLayout>
  /** where the open tabs show: a button in the bottom bar, a strip of names above it, or the old number in the header */
  tabsWhere: 'bar' | 'strip' | 'header'
  header: 'compact' | 'large'
  /** each tab keeps its own layout and photos per row; off: the toolbar changes the page's default */
  tabRemembers: boolean
  barBoard: boolean
  barDevices: boolean
  /** the Folders tab's tiles (follow-up, 30 Nov): tiles per row and whether a tile shows its photo count and dates */
  folderTiles: FolderTiles
  /** the board on the phone: what shows on its photos (its photo size is the zoom it opens at, see boardSize) */
  board: BoardShows
}
export interface FolderTiles { perRowUp: number; perRowSide: number; info: boolean }
export interface BoardShows { name: boolean; stars: boolean; labels: boolean }

export const PER_ROW = { up: [1, 6], side: [1, 10] } as const
export const clampPerRow = (n: unknown, o: Orient): number => {
  const [lo, hi] = PER_ROW[o]
  const v = Math.round(Number(n))
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : (o === 'up' ? 3 : 6)
}

/** Folder tiles per row: upright 1 to 4, sideways 2 to 8. */
export const TILES_PER_ROW = { up: [1, 4], side: [2, 8] } as const
export const clampTiles = (n: unknown, o: Orient): number => {
  const [lo, hi] = TILES_PER_ROW[o]
  const v = Math.round(Number(n))
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : (o === 'up' ? 2 : 4)
}
/** The board's photo size on the phone is the zoom it opens at (percent; 100 = the desktop's size). */
export const BOARD_ZOOM = [5, 200] as const  // the board zooms out to 5% (src/boardgeom.ts MIN_ZOOM)
export const BOARD_SIZES: [string, number][] = [['Small', 30], ['Medium', 50], ['Large', 80]]
export const clampZoom = (n: unknown): number => {
  const v = Math.round(Number(n))
  return Number.isFinite(v) ? Math.min(BOARD_ZOOM[1], Math.max(BOARD_ZOOM[0], v)) : 50
}
/** Which of small / medium / large a zoom is closest to. */
export const boardSize = (zoom: number): string => BOARD_SIZES.reduce((a, b) => (Math.abs(b[1] - zoom) < Math.abs(a[1] - zoom) ? b : a))[0]

const SHOW_ALL: Shows = { stars: true, labels: true, name: false, edited: true, bw: false }
const page = (p: Partial<PageLayout> = {}): PageLayout => ({ start: 'grid', gridKind: 'grid', listKind: 'list', perRowUp: 3, perRowSide: 6, groupBy: 'sort', show: SHOW_ALL, ...p })
export const DEFAULT_PHONE_LAYOUT: PhoneLayoutSettings = {
  pages: { lib: page(), folders: page(), series: page() },
  tabsWhere: 'bar', header: 'compact', tabRemembers: true, barBoard: false, barDevices: false,
  folderTiles: { perRowUp: 2, perRowSide: 4, info: true }, board: { name: false, stars: false, labels: false },
}
export const PAGE_NAME: Record<LayoutPage, string> = { lib: 'Library', folders: 'Folders', series: 'Series' }

const oneOf = <T extends string>(v: unknown, all: readonly T[], d: T): T => (all.includes(v as T) ? (v as T) : d)
const bool = (v: unknown, d: boolean) => (typeof v === 'boolean' ? v : d)

function cleanPage(v: any, d: PageLayout): PageLayout {
  const o = v && typeof v === 'object' ? v : {}
  const sh = o.show && typeof o.show === 'object' ? o.show : {}
  return {
    start: oneOf(o.start, ['grid', 'list'], d.start), gridKind: oneOf(o.gridKind, ['grid', 'justified'], d.gridKind),
    listKind: oneOf(o.listKind, ['list', 'compact'], d.listKind),
    perRowUp: o.perRowUp == null ? d.perRowUp : clampPerRow(o.perRowUp, 'up'),
    perRowSide: o.perRowSide == null ? d.perRowSide : clampPerRow(o.perRowSide, 'side'),
    groupBy: oneOf(o.groupBy, ['sort', 'none', 'day', 'month', 'folder', 'series'], d.groupBy),
    show: { stars: bool(sh.stars, d.show.stars), labels: bool(sh.labels, d.show.labels), name: bool(sh.name, d.show.name), edited: bool(sh.edited, d.show.edited), bw: bool(sh.bw, d.show.bw) },
  }
}

/** Settings as stored (anything missing or out of range gets its default). */
export function cleanLayoutSettings(raw: unknown): PhoneLayoutSettings {
  const o: any = raw && typeof raw === 'object' ? raw : {}
  const d = DEFAULT_PHONE_LAYOUT
  const pg = o.pages && typeof o.pages === 'object' ? o.pages : {}
  const ft = o.folderTiles && typeof o.folderTiles === 'object' ? o.folderTiles : {}
  const bd = o.board && typeof o.board === 'object' ? o.board : {}
  return {
    pages: { lib: cleanPage(pg.lib, d.pages.lib), folders: cleanPage(pg.folders, d.pages.folders), series: cleanPage(pg.series, d.pages.series) },
    tabsWhere: oneOf(o.tabsWhere, ['bar', 'strip', 'header'], d.tabsWhere), header: oneOf(o.header, ['compact', 'large'], d.header),
    tabRemembers: bool(o.tabRemembers, d.tabRemembers), barBoard: bool(o.barBoard, d.barBoard), barDevices: bool(o.barDevices, d.barDevices),
    folderTiles: {
      perRowUp: ft.perRowUp == null ? d.folderTiles.perRowUp : clampTiles(ft.perRowUp, 'up'),
      perRowSide: ft.perRowSide == null ? d.folderTiles.perRowSide : clampTiles(ft.perRowSide, 'side'), info: bool(ft.info, d.folderTiles.info),
    },
    board: { name: bool(bd.name, d.board.name), stars: bool(bd.stars, d.board.stars), labels: bool(bd.labels, d.board.labels) },
  }
}

/** A page's default layout. */
export const pageLayout = (p: PageLayout): Layout => (p.start === 'grid' ? p.gridKind : p.listKind)
export const isListType = (l: Layout) => l === 'list' || l === 'compact'
/** The toolbar's grid / list switch: the page's chosen layout of the other kind. */
export const switchTo = (want: 'grid' | 'list', p: PageLayout): Layout => (want === 'grid' ? p.gridKind : p.listKind)

/** "Make this the default for <page>": the tab's layout and per-row values become the page's defaults. */
export function makeDefault(st: PhoneLayoutSettings, pg: LayoutPage, cur: { layout: Layout; perRowUp: number; perRowSide: number }): PhoneLayoutSettings {
  const p = st.pages[pg]
  const list = isListType(cur.layout)
  const np: PageLayout = {
    ...p, start: list ? 'list' : 'grid',
    gridKind: list ? p.gridKind : (cur.layout as 'grid' | 'justified'), listKind: list ? (cur.layout as 'list' | 'compact') : p.listKind,
    perRowUp: clampPerRow(cur.perRowUp, 'up'), perRowSide: clampPerRow(cur.perRowSide, 'side'),
  }
  return { ...st, pages: { ...st.pages, [pg]: np } }
}

// ------------------------------------------------------------ labels of the view toolbar
const SHORT: Record<string, string> = {
  taken: 'date', name: 'name', import: 'imported', modified: 'modified', exported: 'exported', printed: 'printed',
  visited: 'visited', rating: 'rating', label: 'label', group: 'folder', path: 'path', custom: 'custom order',
  title: 'title', description: 'description', aspect: 'aspect', shuffle: 'shuffle', lens: 'lens', camera: 'camera',
  focal: 'focal', aperture: 'aperture', iso: 'ISO', exposure: 'shutter', tag: 'tag', edited: 'edited',
}
/** The Sort pill: "⇅ date ↓", "⇅ date ↑ › name" (the direction of the first level only). */
export function sortLabel(sort: SortLevel[]): string {
  if (!sort.length) return '⇅ Sort'
  const [a, ...rest] = sort
  const dir = a.f === 'shuffle' || a.f === 'custom' ? '' : a.d === 'desc' ? ' ↓' : ' ↑'
  return ['⇅ ' + (SHORT[a.f] || a.f) + dir, ...rest.map(l => SHORT[l.f] || l.f)].join(' › ')
}

/** The filters the Filters pill counts: not the scope (folder, series: in the header's subtitle) nor the search. */
export function activeFilters(f: Filters): string[] {
  const out: string[] = []
  const r = (f.ratings || []).slice().sort((x, y) => x - y)
  if (r.length) {
    const plus = r[r.length - 1] === 5 && r.every((v, i) => v === r[0] + i) && r[0] > 0
    out.push(r.length === 1 && r[0] === -1 ? 'rejected' : plus ? (r[0] === 5 ? '★5' : `★${r[0]}+`) : '★' + r.join(','))
  }
  const lab = f.labels || []
  if (lab.length) out.push(lab.length === 1 ? '1 label' : `${lab.length} labels`)
  if (f.tag) out.push(leaf(f.tag))
  if (f.tags?.length) out.push(f.tags.length === 1 ? leaf(f.tags[0]) : `${f.tags.length} tags`)
  if (f.month) out.push(fmtMonth(f.month + '-01'))
  if (f.dates?.length) out.push(datesText(f.dates))
  if (f.date_from || f.date_to) out.push('dates')
  if (f.edited) out.push(f.edited === 'yes' ? 'edited' : 'not edited')
  if (f.preview) out.push('stale previews')
  if (f.exports) out.push('exported')
  if (f.only_hidden) out.push('hidden only')
  const many = (xs: string[] | undefined, n: string) => { if (xs?.length) out.push(xs.length === 1 ? xs[0] : `${xs.length} ${n}`) }
  many(f.lenses, 'lenses')
  many(f.cameras, 'cameras')
  many(f.formats, 'formats')
  if (f.folders?.length) out.push(f.folders.length === 1 ? (f.folders[0].split('/').pop() || f.folders[0]) : `${f.folders.length} folders`)
  return out
}
/** The Filters pill: "⚲ Filters" with none, the filter itself with one ("⚲ ★4+"), else "⚲ 3 filters". */
export function filterLabel(f: Filters): { text: string; on: boolean } {
  const a = activeFilters(f)
  return { text: '⚲ ' + (a.length === 0 ? 'Filters' : a.length === 1 ? a[0] : `${a.length} filters`), on: a.length > 0 }
}

/** "2 366" (a thin space between thousands, never broken). */
export const fmtCount = (n: number) => String(Math.max(0, Math.round(n))).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')

// ------------------------------------------------------------ justified rows
/** A photo's width / height as shown (EXIF orientations 5 to 8 turn it); unknown: 3:2. */
export function aspectOf(p: Pick<Photo, 'width' | 'height' | 'orientation'>): number {
  if (!p.width || !p.height) return 1.5
  const a = p.orientation >= 5 && p.orientation <= 8 ? p.height / p.width : p.width / p.height
  return Math.min(4, Math.max(0.25, a))
}
export interface JRow { start: number; count: number; height: number }
/** Rows that keep the photos' aspect ratios and fill the width: aimed at about `perRow` photos of a 1:1 shape
 *  per row (so the row height is about width / perRow); the last row keeps that height and is not stretched. */
export function justifiedRows(aspects: number[], width: number, perRow: number, gap = 2): JRow[] {
  const rows: JRow[] = []
  if (width <= 0) return rows
  const target = Math.max(24, (width - gap * (perRow - 1)) / Math.max(1, perRow))
  let start = 0, sum = 0
  for (let i = 0; i < aspects.length; i++) {
    sum += aspects[i]
    const n = i - start + 1
    const w = sum * target + gap * (n - 1)
    if (w >= width) {
      rows.push({ start, count: n, height: (width - gap * (n - 1)) / sum })
      start = i + 1; sum = 0
    }
  }
  if (start < aspects.length) rows.push({ start, count: aspects.length - start, height: target })
  return rows
}

// ------------------------------------------------------------ grouping and marks on photos
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
/** The group a photo falls in for the phone's own group-by choices ('sort' and 'none' are not handled here). */
export function groupKey(p: Photo, by: GroupBy, seriesName?: (id: number) => string | undefined): string {
  if (by === 'day') return p.taken ? `${parseInt(p.taken.slice(8, 10), 10)} ${MONTHS[parseInt(p.taken.slice(5, 7), 10) - 1]} ${p.taken.slice(0, 4)}` : 'No date'
  if (by === 'month') return p.taken ? fmtMonth(p.taken) : 'No date'
  if (by === 'folder') return p.folder ? (p.folder.split('/').pop() || p.folder) : 'Library'
  if (by === 'series') { const id = (p as any).series as number | undefined; return id != null ? (seriesName?.(id) || 'Series') : 'Not in a series' }
  return ''
}
export function groupPhotos(items: Photo[], by: GroupBy, seriesName?: (id: number) => string | undefined): { label: string; items: Photo[] }[] {
  const out: { label: string; items: Photo[] }[] = []
  for (const p of items) {
    const k = groupKey(p, by, seriesName)
    const last = out[out.length - 1]
    if (!last || last.label !== k) out.push({ label: k, items: [p] })
    else last.items.push(p)
  }
  return out
}
/** Tagged black and white (auto-tagging's default tag "auto|look|bnw", or a tag named so by hand). */
export const isBW = (p: Pick<Photo, 'tags'>) => (p.tags || []).some(t => /^(bnw|b&w|b ?& ?w|black and white|monochrome)$/i.test(leaf(t)))

// ------------------------------------------------------------ the header's devices dot
/** The phone header's devices dot: green when all is sent, amber while photos are on their way or wait, red when
 *  a transfer was stopped, grey when no device is online and nothing is failing (offline is not an error). */
export function devicesDot(kind: string, online: number): 'ok' | 'busy' | 'err' | 'off' {
  if (kind === 'stopped') return 'err'
  if (kind === 'running' || kind === 'stopping' || kind === 'waiting') return 'busy'
  if (kind === 'offline' || online === 0) return 'off'
  return 'ok'
}

/** At 5 per row the marks on photos shrink, at 6 and more they hide. */
export const overlayClass = (perRow: number) => (perRow >= 6 ? 'ov-none' : perRow === 5 ? 'ov-small' : '')
