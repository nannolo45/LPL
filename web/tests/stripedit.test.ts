// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for "Edit in darktable" from the Strip (src/stripedit.ts, docs/strip-edit-nest.md): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { editPayload, headingsAbove, idsOfLanes, nestedName, inSeries, nestJoin, openPlaceOf, placeOfPhotos, seriesParts, setOpenPlace, stripHandoff, underHeading } from '../src/stripedit.ts'

const S = (id: number, name: string, folder_id: number | null = null) => ({ id, name, count: 0, covers: [], folder_id, pos: null }) as any
const F = (id: number, name: string, parent_id: number | null = null) => ({ id, name, pos: null, linked: true, count: 0, series_count: 0, parent_id }) as any
// Grecia (1) holds Mykonos and the subfolder Atene (2) with 01, 02, 03
const folders = [F(1, 'Grecia'), F(2, 'Atene', 1)]
const series = [S(10, 'Mykonos', 1), S(11, '01', 2), S(12, '02', 2), S(13, '03', 2), S(14, 'Alone')]

test('the nested name: folder / subfolder / series, at any depth', () => {
  assert.equal(nestedName({ kind: 'series', id: 12 }, series, folders), 'Grecia/Atene/02')
  assert.equal(nestedName({ kind: 'series', id: 10 }, series, folders), 'Grecia/Mykonos')
  assert.equal(nestedName({ kind: 'folder', id: 2 }, series, folders), 'Grecia/Atene')
  assert.equal(nestedName({ kind: 'folder', id: 1 }, series, folders), 'Grecia')
  assert.equal(nestedName({ kind: 'series', id: 14 }, series, folders), 'Alone')
  assert.equal(nestedName({ kind: 'series', id: 99 }, series, folders), '')
  assert.equal(nestedName(null, series, folders), '')
  assert.deepEqual(seriesParts(series, folders, 13), ['Grecia', 'Atene', '03'])
  assert.equal(nestJoin(['Grecia', '', null, ' Atene ', '02']), 'Grecia/Atene/02')
})

// the strip of Grecia: Mykonos, then the heading Atene with 01, 02, 03 (StripData.tree)
const tree = [{ series: 10, depth: 0 }, { folder: 2, depth: 0 }, { series: 11, depth: 1 }, { series: 12, depth: 1 }, { series: 13, depth: 1 }]
const shownOf = new Map([['s10', [{ id: 1 }, { id: 2 }]], ['s11', [{ id: 5 }, { id: 3 }]], ['s12', [{ id: 9 }, { id: 7 }, { id: 8 }]], ['s13', [{ id: 4 }]]])

test('a subfolder heading sends every strip inside it, in strip order', () => {
  const under = underHeading(tree, 1).filter(r => r.series != null).map(r => 's' + r.series)
  assert.deepEqual(under, ['s11', 's12', 's13'])
  assert.deepEqual(idsOfLanes(under, shownOf), [5, 3, 9, 7, 8, 4])
  assert.deepEqual(underHeading(tree, 0), [])  // a lane has nothing under it
})

test('a frame sends exactly its photos: job ids = link ids, the first one opened first', () => {
  const ids = idsOfLanes(['s12'], shownOf)
  const h = stripHandoff(ids, nestedName({ kind: 'series', id: 12 }, series, folders), 12)!
  assert.deepEqual(h, { ids: [9, 7, 8], start: 9, series: 12, title: 'Grecia/Atene/02' })
  assert.equal(stripHandoff([], 'x'), null)
  assert.deepEqual(idsOfLanes(['s12', 's12', 'nope'], shownOf), [9, 7, 8])  // a photo only once
})

test('frames inside frames: the path goes through the frames that hold it', () => {
  // a single series' ftree: frame 1 "Day 1" holds frame 2 "Morning" holding the lane f5; lane f6 at the top level
  const ft = [{ frame: 1, depth: 0 }, { frame: 2, depth: 1 }, { lane: 'f5', depth: 2 }, { lane: 'f7', depth: 1 }, { lane: 'f6', depth: 0 }]
  assert.deepEqual(headingsAbove(ft, 2).map(r => r.frame), [1, 2])
  assert.deepEqual(headingsAbove(ft, 3).map(r => r.frame), [1])
  assert.deepEqual(headingsAbove(ft, 4), [])
  assert.deepEqual(underHeading(ft, 0).filter(r => r.lane).map(r => r.lane), ['f5', 'f7'])
})

test("the edit job's payload carries the nested name", () => {
  assert.deepEqual(editPayload([9, 7], undefined, 'Grecia/Atene/02'), { ids: [9, 7], title: 'Grecia/Atene/02', place: ['Grecia', 'Atene', '02'] })
  assert.deepEqual(editPayload([9], 2, null), { ids: [9], version: 2 })
})

test('R21: the job carries where the photos were sent from as a list of names', () => {
  assert.deepEqual(editPayload([1, 2], undefined, 'Grecia/Atene/Bnw/02'), { ids: [1, 2], title: 'Grecia/Atene/Bnw/02', place: ['Grecia', 'Atene', 'Bnw', '02'] })
  assert.deepEqual(editPayload([1], undefined, '2026/2026-11-28_Safelight').place, ['2026', '2026-11-28_Safelight'])
  assert.equal('place' in editPayload([1], 3, null), false)
  assert.equal('place' in editPayload([1], undefined, ' / '), false)
})

// P9e: the place a send carries (docs/send-place-r21.md)
test('P9e: a place given beside the title wins; null = none (a tag list has a title but no place)', () => {
  assert.deepEqual(editPayload([1], undefined, 'places|Portugal', null), { ids: [1], title: 'places|Portugal' })
  assert.deepEqual(editPayload([1], undefined, 'places|Portugal', undefined).place, ['places|Portugal'])  // old callers: derived from the title
  assert.deepEqual(editPayload([1], undefined, null, 'Grecia/Athens').place, ['Grecia', 'Athens'])
})

test('P9e: series Grecia > frame Athens > nested Bnw > strip 02 sends exactly Grecia/Athens/Bnw/02', () => {
  const folders2 = [] as any[]
  const series2 = [S(20, 'Grecia')]
  const rows = [{ depth: 0, frame: 1 }, { depth: 1, frame: 2 }, { depth: 2, lane: 'f3' }] as any
  const labels: Record<number, string> = { 1: 'Athens', 2: 'Bnw' }
  const above = headingsAbove(rows, 2).map(r => labels[r.frame!])
  const title = nestJoin([...seriesParts(series2, folders2, 20), ...above, '02'])
  assert.equal(title, 'Grecia/Athens/Bnw/02')
  assert.deepEqual(editPayload([1, 2], undefined, title).place, ['Grecia', 'Athens', 'Bnw', '02'])
})

test('photos sent from the series view are filed under their series', () => {
  assert.equal(placeOfPhotos([], { kind: 'series', id: 14 }, series, folders), 'Alone')
  assert.equal(placeOfPhotos([12], { kind: 'folder', id: 1 }, series, folders), 'Grecia/Atene/02')
  assert.equal(placeOfPhotos([12, 10], { kind: 'folder', id: 1 }, series, folders), 'Grecia')
  assert.equal(placeOfPhotos([null], { kind: 'folder', id: 1 }, series, folders), 'Grecia')
  assert.ok(inSeries(['Grecia', 'Atene', '02'], series, folders) && inSeries(['Alone'], series, folders))
  assert.ok(!inSeries(['2026', '2026-11-28_Trip'], series, folders) && !inSeries(undefined, series, folders))
  const off = setOpenPlace(() => 'Alone')
  assert.equal(openPlaceOf([1]), 'Alone')
  off(); assert.equal(openPlaceOf([1]), null)
})
