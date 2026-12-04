// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the phone's photo page (src/phonephoto.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { defaultEditTarget, detailsSummary, editChoices, editJobIds, editStatus, editTargetLine, lookWord, metaLine, positionLabel, readSections, rejectTap, seriesSummary, starTap, swipeStep, tagsSummary } from '../src/phonephoto.ts'

const pc = (id: string, name: string, online: boolean, last_seen = 0) => ({ id, name, os: 'windows', online, last_seen })
const app = (id: string, name: string, online: boolean) => ({ id, name, os: 'android', online, last_seen: 0 })
const agents = [pc('d', 'Desktop', false, 5), pc('l', 'Laptop', true, 3), app('p', 'Pixel', true)]

test('device choices: every agent by name (no row of its own for this phone), PCs online first, then phones', () => {
  assert.deepEqual(editChoices(agents).map(c => c.key), ['l', 'd', 'p'])
  assert.deepEqual(editChoices(agents).map(c => c.label), ['Laptop', 'Desktop', 'Pixel'])
  assert.equal(editChoices(agents).find(c => c.key === 'p')?.phone, true)
  assert.equal(editChoices([]).length, 0)
})

test('device default: the last one used (picker, then elsewhere on this browser), else the first online PC', () => {
  assert.equal(defaultEditTarget(agents, 'p', 'd'), 'p')            // chosen in the picker
  assert.equal(defaultEditTarget(agents, 'gone', 'd'), 'd')         // chosen device no longer there: last used
  assert.equal(defaultEditTarget(agents, 'phone', null), 'l')       // the old "this phone" value is ignored
  assert.equal(defaultEditTarget(agents, null, null), 'l')          // first online PC
  assert.equal(defaultEditTarget([pc('d', 'Desktop', false)], null, null), 'd')  // any PC
  assert.equal(defaultEditTarget([app('p', 'Pixel', false)], null, null), 'p')
  assert.equal(defaultEditTarget([], null, null), null)
})

test('button line and status after a tap', () => {
  assert.equal(editTargetLine('p', agents), 'on Pixel')
  assert.equal(editTargetLine('l', agents), 'on Laptop')
  assert.equal(editTargetLine('d', agents), 'on Desktop (offline)')
  assert.equal(editTargetLine(null, agents), 'opens when a device connects')
  assert.equal(editStatus('p', agents), 'Sent to Pixel')
  assert.equal(editStatus('l', agents), 'Sent to Laptop')
  assert.equal(editStatus('d', agents), 'Queued for Desktop')
})

test('stars: tapping the current star again gives 0 stars; reject toggles', () => {
  assert.equal(starTap(3, 3), 0)
  assert.equal(starTap(3, 4), 4)
  assert.equal(starTap(0, 1), 1)
  assert.equal(starTap(-1, 2), 2)
  assert.equal(starTap(null, 2), 2)
  assert.equal(rejectTap(-1), 0)
  assert.equal(rejectTap(4), -1)
})

test('section summaries', () => {
  assert.equal(seriesSummary([]), 'none')
  assert.equal(seriesSummary(['Grecia']), 'Grecia')
  assert.equal(seriesSummary(['Grecia', 'Naxos', 'Blue']), 'Grecia · 2 more')
  assert.equal(tagsSummary([]), 'none')
  assert.equal(tagsSummary(['places|Greece|Naxos', 'sea']), 'Naxos, sea')
  assert.equal(tagsSummary(['alpha', 'beta', 'gamma', 'delta', 'epsilon', 'zeta'], 20), 'alpha, beta, gamma +3')
  assert.equal(tagsSummary(['a-very-long-tag-name-indeed-yes', 'b'], 10), 'a-very-long-tag-name-indeed-yes +1')
  assert.equal(detailsSummary({ look: 'colour', versions: 2 }), 'look: colour · 2 versions')
  assert.equal(detailsSummary({ look: null, versions: 1 }), 'preview, versions, edits')
  assert.equal(lookWord({ verdict: 'bnw', toned: 1 }), 'B&W, toned')
  assert.equal(lookWord({ verdict: 'bnw', toned: 0, override: { verdict: 'colour', toned: 0 } }), 'colour')
  assert.equal(lookWord({ verdict: null }), null)
})

test('sections remembered: closed by default, bad storage ignored', () => {
  assert.deepEqual(readSections(null), { series: false, tags: false, details: false })
  assert.deepEqual(readSections('{"tags":true,"x":1}'), { series: false, tags: true, details: false })
  assert.deepEqual(readSections('nonsense'), { series: false, tags: false, details: false })
})

test('swipe, position and meta line', () => {
  assert.equal(swipeStep(-80, 10, 200), 1)
  assert.equal(swipeStep(80, 10, 200), -1)
  assert.equal(swipeStep(30, 0, 200), 0)     // too short
  assert.equal(swipeStep(80, 70, 200), 0)    // more up/down than sideways
  assert.equal(swipeStep(-80, 0, 1500), 0)   // a slow drag
  assert.equal(positionLabel(11, 2366), '12 of 2366')
  assert.equal(positionLabel(-1, 10), '')
  assert.equal(metaLine({ taken: '2026-06-14T10:22:00', camera: 'X-T5', focal: 23, aperture: 2, exposure: 1 / 250, iso: 200 }),
    'Sun 14 Jun 2026 10:22 · X-T5 · 23 mm · f/2 · 1/250 · ISO 200')
  assert.equal(metaLine({ taken: null, camera: null, focal: null, aperture: null, exposure: null, iso: null }), '')
})

test('edit job from the photo page checks out only that photo, not the list (4 Dec bug: 300 photos sent)', () => {
  const list = Array.from({ length: 300 }, (_, i) => i + 1)
  assert.deepEqual(editJobIds({ ids: list, jobIds: [42] }), [42])
  assert.deepEqual(editJobIds({ ids: [3, 5] }), [3, 5])  // a selection: all selected photos
})
