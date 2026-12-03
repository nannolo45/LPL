// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the phone's library layouts (src/phonelayout.ts) and what each tab keeps (src/phonetabs.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { aspectOf, boardSize, clampPerRow, clampTiles, clampZoom, cleanLayoutSettings, devicesDot, DEFAULT_PHONE_LAYOUT, filterLabel, fmtCount, groupPhotos, isBW, justifiedRows, makeDefault, overlayClass, pageLayout, sortLabel, switchTo } from '../src/phonelayout.ts'
import { cleanPhoneTab, copyPhoneTabs, patchPhoneTab, phoneTabKey, readPhoneTabs, writePhoneTabs } from '../src/phonetabs.ts'

test('sort pill: short words, direction of the first level', () => {
  assert.equal(sortLabel([{ f: 'taken', d: 'desc' }]), '⇅ date ↓')
  assert.equal(sortLabel([{ f: 'taken', d: 'asc' }, { f: 'name', d: 'asc' }]), '⇅ date ↑ › name')
  assert.equal(sortLabel([{ f: 'rating', d: 'desc' }, { f: 'taken', d: 'desc' }]), '⇅ rating ↓ › date')
  assert.equal(sortLabel([{ f: 'custom', d: 'asc' }]), '⇅ custom order')   // no direction for custom and shuffle
  assert.equal(sortLabel([{ f: 'shuffle', d: 'asc' }]), '⇅ shuffle')
  assert.equal(sortLabel([]), '⇅ Sort')
})

test('filters pill: none, one (said), several (counted); scope and search are not filters', () => {
  assert.deepEqual(filterLabel({}), { text: '⚲ Filters', on: false })
  assert.deepEqual(filterLabel({ ratings: [], labels: [], lenses: [] }), { text: '⚲ Filters', on: false })
  assert.deepEqual(filterLabel({ folder: '2026/x', series: 3, q: 'lake', subfolders: true }), { text: '⚲ Filters', on: false })
  assert.equal(filterLabel({ ratings: [4, 5] }).text, '⚲ ★4+')
  assert.equal(filterLabel({ ratings: [5] }).text, '⚲ ★5')
  assert.equal(filterLabel({ ratings: [1, 3] }).text, '⚲ ★1,3')
  assert.equal(filterLabel({ ratings: [-1] }).text, '⚲ rejected')
  assert.equal(filterLabel({ tag: 'places|Lake' }).text, '⚲ Lake')
  assert.equal(filterLabel({ lenses: ['XF 23mm'] }).text, '⚲ XF 23mm')
  assert.equal(filterLabel({ lenses: ['a', 'b'] }).text, '⚲ 2 lenses')
  assert.equal(filterLabel({ month: '2026-11' }).text, '⚲ November 2026')
  assert.deepEqual(filterLabel({ ratings: [4, 5], labels: [1], edited: 'yes' }), { text: '⚲ 3 filters', on: true })
})

test('photos per row: clamped per orientation', () => {
  assert.equal(clampPerRow(0, 'up'), 1)
  assert.equal(clampPerRow(9, 'up'), 6)
  assert.equal(clampPerRow(9, 'side'), 9)
  assert.equal(clampPerRow(14, 'side'), 10)
  assert.equal(clampPerRow(3.4, 'up'), 3)
  assert.equal(clampPerRow('x', 'up'), 3)
  assert.equal(clampPerRow(undefined, 'side'), 6)
  assert.equal(overlayClass(4), '')
  assert.equal(overlayClass(5), 'ov-small')
  assert.equal(overlayClass(6), 'ov-none')
  assert.equal(overlayClass(9), 'ov-none')
})

test('settings: defaults, cleaning, and the switch', () => {
  const d = cleanLayoutSettings(null)
  assert.deepEqual(d, DEFAULT_PHONE_LAYOUT)
  assert.equal(d.tabsWhere, 'bar')
  assert.equal(d.tabRemembers, true)
  assert.equal(d.barBoard, false)
  assert.equal(pageLayout(d.pages.lib), 'grid')
  assert.equal(d.pages.lib.perRowUp, 3)
  const c = cleanLayoutSettings({ tabsWhere: 'nowhere', header: 'large', pages: { lib: { perRowUp: 40, perRowSide: 0, start: 'list', listKind: 'compact', groupBy: 'month', show: { name: true } } } })
  assert.equal(c.tabsWhere, 'bar')
  assert.equal(c.header, 'large')
  assert.equal(c.pages.lib.perRowUp, 6)
  assert.equal(c.pages.lib.perRowSide, 1)
  assert.equal(pageLayout(c.pages.lib), 'compact')
  assert.equal(c.pages.lib.groupBy, 'month')
  assert.equal(c.pages.lib.show.name, true)
  assert.equal(c.pages.lib.show.stars, true)        // missing: default
  assert.deepEqual(c.pages.series, DEFAULT_PHONE_LAYOUT.pages.series)
  assert.equal(switchTo('list', c.pages.lib), 'compact')
  assert.equal(switchTo('grid', { ...c.pages.lib, gridKind: 'justified' }), 'justified')
})

test('settings: make this the default for a page', () => {
  const d = DEFAULT_PHONE_LAYOUT
  const a = makeDefault(d, 'lib', { layout: 'justified', perRowUp: 4, perRowSide: 8 })
  assert.equal(pageLayout(a.pages.lib), 'justified')
  assert.equal(a.pages.lib.perRowUp, 4)
  assert.equal(a.pages.lib.perRowSide, 8)
  assert.equal(a.pages.lib.listKind, 'list')              // the other kind is kept
  assert.deepEqual(a.pages.folders, d.pages.folders)      // other pages unchanged
  const b = makeDefault(a, 'lib', { layout: 'compact', perRowUp: 9, perRowSide: 8 })
  assert.equal(pageLayout(b.pages.lib), 'compact')
  assert.equal(b.pages.lib.gridKind, 'justified')
  assert.equal(b.pages.lib.perRowUp, 6)                   // clamped
  assert.deepEqual(cleanLayoutSettings(JSON.parse(JSON.stringify(b))), b)  // round trip through storage
})

test('tab state: round trip of layout, per row and scroll; closed tabs dropped; copy on duplicate', () => {
  let m = readPhoneTabs(null)
  assert.deepEqual(m, {})
  const k = phoneTabKey('t1', 'lib')
  m = patchPhoneTab(m, k, { layout: 'list' })
  m = patchPhoneTab(m, k, { perRowUp: 5, perRowSide: 12, scroll: 1234.6 })
  m = patchPhoneTab(m, phoneTabKey('t2', 'folders'), { layout: 'justified', perRowUp: 2 })
  const back = readPhoneTabs(writePhoneTabs(m))
  assert.deepEqual(back[k], { layout: 'list', perRowUp: 5, perRowSide: 10, scroll: 1235 })
  assert.deepEqual(back, m)
  assert.deepEqual(Object.keys(readPhoneTabs(writePhoneTabs(m), ['t2'])), ['t2/folders'])
  assert.deepEqual(readPhoneTabs('not json'), {})
  assert.deepEqual(cleanPhoneTab({ layout: 'mosaic', scroll: -5, perRowUp: 0 }), { perRowUp: 1 })
  const c = copyPhoneTabs(m, 't1', 't9')
  assert.deepEqual(c['t9/lib'], m[k])
  assert.equal(c['t1/lib'], m[k])
})

test('justified rows: fill the width, keep aspect ratios, last row not stretched', () => {
  const W = 390, gap = 2
  const rows = justifiedRows([1.5, 1.5, 0.67, 1, 1.5, 1.5, 1.5, 1.5, 1.5, 1], W, 3, gap)
  const a = [1.5, 1.5, 0.67, 1, 1.5, 1.5, 1.5, 1.5, 1.5, 1]
  assert.equal(rows.reduce((n, r) => n + r.count, 0), a.length)
  assert.equal(rows[0].start, 0)
  for (let i = 1; i < rows.length; i++) assert.equal(rows[i].start, rows[i - 1].start + rows[i - 1].count)
  for (const r of rows.slice(0, -1)) {
    const w = a.slice(r.start, r.start + r.count).reduce((x, y) => x + y, 0) * r.height + gap * (r.count - 1)
    assert.ok(Math.abs(w - W) < 0.01, 'a full row fills the width')
    assert.ok(r.height <= (W - 2 * gap) / 3 + 0.01, 'never taller than the target')
  }
  const last = rows[rows.length - 1]
  assert.ok(Math.abs(last.height - (W - 2 * gap) / 3) < 0.01)
  const six = justifiedRows(Array(12).fill(1), W, 6, gap)
  assert.equal(six[0].count, 6)                          // squares: exactly perRow per row
  assert.deepEqual(justifiedRows([1, 1], 0, 3), [])
  assert.equal(aspectOf({ width: 6000, height: 4000, orientation: 1 }), 1.5)
  assert.equal(aspectOf({ width: 6000, height: 4000, orientation: 6 }), 4000 / 6000)  // turned
  assert.equal(aspectOf({ width: null, height: null, orientation: 1 }), 1.5)
})

test('group by, B&W mark, counts', () => {
  const ph = (id: number, taken: string | null, folder: string) => ({ id, taken, folder, tags: [] } as any)
  const items = [ph(1, '2026-11-02T10:00:00', 'a/x'), ph(2, '2026-11-02T12:00:00', 'a/x'), ph(3, '2026-11-20T09:00:00', 'a/y'), ph(4, null, 'a/y')]
  assert.deepEqual(groupPhotos(items, 'day').map(g => [g.label, g.items.length]), [['2 Nov 2026', 2], ['20 Nov 2026', 1], ['No date', 1]])
  assert.deepEqual(groupPhotos(items, 'month').map(g => g.label), ['November 2026', 'No date'])
  assert.deepEqual(groupPhotos(items, 'folder').map(g => [g.label, g.items.length]), [['x', 2], ['y', 2]])
  assert.equal(isBW({ tags: ['auto|look|bnw'] }), true)
  assert.equal(isBW({ tags: ['places|Lake'] }), false)
  assert.equal(fmtCount(2366), '2 366')
  assert.equal(fmtCount(12), '12')
})

// ------------------------------------------------------------ follow-up (owner, 30 Nov 2026)
test('devices dot: grey when no device is online and nothing fails; green, amber and red as before', () => {
  assert.equal(devicesDot('idle', 0), 'off')        // every device offline (or none yet)
  assert.equal(devicesDot('offline', 0), 'off')     // a transfer waits for a device that went offline: not an error
  assert.equal(devicesDot('offline', 1), 'off')
  assert.equal(devicesDot('idle', 1), 'ok')
  assert.equal(devicesDot('idle', 3), 'ok')
  for (const k of ['running', 'stopping', 'waiting']) { assert.equal(devicesDot(k, 1), 'busy'); assert.equal(devicesDot(k, 0), 'busy') }
  assert.equal(devicesDot('stopped', 0), 'err')     // a stop is still red, online or not
  assert.equal(devicesDot('stopped', 2), 'err')
})

test('folder tiles: 1-4 per row upright, 2-8 sideways, defaults 2 / 4 with count and dates shown', () => {
  assert.deepEqual(DEFAULT_PHONE_LAYOUT.folderTiles, { perRowUp: 2, perRowSide: 4, info: true })
  assert.equal(clampTiles(0, 'up'), 1); assert.equal(clampTiles(9, 'up'), 4); assert.equal(clampTiles(3, 'up'), 3)
  assert.equal(clampTiles(1, 'side'), 2); assert.equal(clampTiles(12, 'side'), 8); assert.equal(clampTiles('x', 'side'), 4)
  const c = cleanLayoutSettings({ folderTiles: { perRowUp: 7, perRowSide: 1, info: false } })
  assert.deepEqual(c.folderTiles, { perRowUp: 4, perRowSide: 2, info: false })
  assert.deepEqual(cleanLayoutSettings({ folderTiles: 'junk' }).folderTiles, DEFAULT_PHONE_LAYOUT.folderTiles)
  // each tab keeps its own tiles per row, clamped to the tiles' ranges (not the photos')
  assert.deepEqual(cleanPhoneTab({ tilesUp: 6, tilesSide: 1 }), { tilesUp: 4, tilesSide: 2 })
  const m = patchPhoneTab({}, phoneTabKey('t1', 'folders-tiles'), { tilesUp: 3 })
  assert.deepEqual(readPhoneTabs(writePhoneTabs(m))['t1/folders-tiles'], { tilesUp: 3 })
  assert.deepEqual(copyPhoneTabs(m, 't1', 't2')['t2/folders-tiles'], { tilesUp: 3 })
})

test('board on the phone: photo size is the opening zoom, kept per tab; marks on photos off by default', () => {
  assert.deepEqual(DEFAULT_PHONE_LAYOUT.board, { name: false, stars: false, labels: false })
  assert.deepEqual(cleanLayoutSettings({ board: { name: true, stars: 'yes' } }).board, { name: true, stars: false, labels: false })
  assert.equal(boardSize(30), 'Small'); assert.equal(boardSize(50), 'Medium'); assert.equal(boardSize(80), 'Large')
  assert.equal(boardSize(20), 'Small'); assert.equal(boardSize(60), 'Medium'); assert.equal(boardSize(200), 'Large')
  assert.equal(clampZoom(2), 5); assert.equal(clampZoom(5), 5); assert.equal(clampZoom(500), 200); assert.equal(clampZoom(NaN), 50)
  assert.deepEqual(cleanPhoneTab({ zoom: 999 }), { zoom: 200 })
  const m = patchPhoneTab({}, phoneTabKey('t1', 'board'), { zoom: 65 })
  assert.deepEqual(readPhoneTabs(writePhoneTabs(m), ['t2']), {})   // closed tabs forget it
  assert.deepEqual(readPhoneTabs(writePhoneTabs(m), ['t1'])['t1/board'], { zoom: 65 })
})

test('old stored settings (before the follow-up) still load, with the new parts at their defaults', () => {
  const old = { pages: { lib: { perRowUp: 4 } }, tabsWhere: 'strip', header: 'large', tabRemembers: false, barBoard: true, barDevices: false }
  const c = cleanLayoutSettings(old)
  assert.equal(c.pages.lib.perRowUp, 4); assert.equal(c.tabsWhere, 'strip')
  assert.deepEqual(c.folderTiles, DEFAULT_PHONE_LAYOUT.folderTiles)
  assert.deepEqual(c.board, DEFAULT_PHONE_LAYOUT.board)
})
