// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the phone app behaviour (src/back.ts, src/install.ts, src/phonetabs.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { depthOf, layersToClose } from '../src/back.ts'
import { installHint } from '../src/install.ts'
import { phoneSpot } from '../src/phonetabs.ts'

test('back: which layers a history entry stands for', () => {
  assert.equal(depthOf({ lplDepth: 2 }, 3), 2)
  assert.equal(depthOf(null, 3), 0)                      // the first entry: nothing open
  assert.equal(depthOf({ other: 1 }, 3), 0)
  assert.equal(depthOf({ lplFull: 1 }, 2), 2)            // the full-screen photo's own entry closes none of ours
  assert.deepEqual(layersToClose(3, 2), [2])             // Back closes the top one
  assert.deepEqual(layersToClose(3, 0), [2, 1, 0])       // back to the first entry: everything, top first
  assert.deepEqual(layersToClose(1, 1), [])              // the app closed it already
  assert.deepEqual(layersToClose(0, 2), [])              // after a reload nothing is open
})

const base = { shell: false, standalone: false, installed: false, secure: true, canPrompt: false }
test('install: what Settings offers', () => {
  assert.equal(installHint({ ...base, canPrompt: true }), 'button')             // Chrome over https
  assert.equal(installHint(base), 'menu')                                       // Firefox over https: no prompt event
  assert.equal(installHint({ ...base, secure: false }), 'https')                // plain http
  assert.equal(installHint({ ...base, secure: false, canPrompt: true }), 'button')
  assert.equal(installHint({ ...base, standalone: true, canPrompt: true }), 'none')
  assert.equal(installHint({ ...base, installed: true }), 'none')
  assert.equal(installHint({ ...base, shell: true, canPrompt: true }), 'none')  // inside the LPL shell: nothing
  assert.equal(installHint({ ...base, shell: true, secure: false }), 'none')
})

test('tabs on the phone', () => {
  assert.deepEqual(phoneSpot('grid', null), { tab: 'lib', board: null })
  assert.deepEqual(phoneSpot('folders', 3), { tab: 'folders', board: null })
  assert.deepEqual(phoneSpot('work', null), { tab: 'lib', board: null, devices: true })   // the Devices page, over the Library
  assert.equal(phoneSpot('grid', null).devices, undefined)
  assert.deepEqual(phoneSpot('board', 4), { tab: 'series', board: 4 })
  assert.deepEqual(phoneSpot('board', null), { tab: 'series', board: null })
  assert.equal(phoneSpot('timeline', null).tab, 'lib')
  assert.match(phoneSpot('timeline', null).note!, /Timeline: shown as the grid/)
  assert.match(phoneSpot('list', null).note!, /List/)
  assert.match(phoneSpot('send', null).note!, /Send to NAS/)
  assert.equal(phoneSpot('grid', null).note, undefined)
})

// ------------------------------------------------------------ closing tabs with Undo (docs/phone-fixes-1.md fix 5)
import { closeTabsIn, reopenTabsIn, pickPhoneTabs } from '../src/phonetabs.ts'
test('close tabs: the rest, the next open tab, Undo puts them back in place', () => {
  const T = ['a', 'b', 'c', 'd'].map(id => ({ id, st: id.toUpperCase() }))
  const r = closeTabsIn(T, 'b', ['b'])!
  assert.deepEqual(r.rest.map(t => t.id), ['a', 'c', 'd'])
  assert.equal(r.active, 'c')                                       // the next one
  assert.equal(closeTabsIn(T, 'd', ['d'])!.active, 'c')            // the last: the one before
  assert.deepEqual(reopenTabsIn(r.rest, r.closed).map(t => t.id), ['a', 'b', 'c', 'd'])
  const o = closeTabsIn(T, 'c', ['a', 'b', 'd'])!                  // close others
  assert.deepEqual(o.rest.map(t => t.id), ['c']); assert.equal(o.active, 'c')
  assert.deepEqual(reopenTabsIn(o.rest, o.closed), T)               // with their state
  assert.equal(closeTabsIn(T, 'a', ['a', 'b', 'c', 'd']), null)    // the last tab stays
  assert.equal(closeTabsIn(T, 'a', ['zz']), null)
  // a tab opened meanwhile stays; reopening twice adds nothing
  const again = reopenTabsIn([...r.rest, { id: 'e', st: 'E' }], r.closed)
  assert.deepEqual(again.map(t => t.id), ['a', 'b', 'c', 'd', 'e'])
  assert.deepEqual(reopenTabsIn(again, r.closed).map(t => t.id), ['a', 'b', 'c', 'd', 'e'])
})
test('phone state of closed tabs is kept for Undo', () => {
  assert.deepEqual(pickPhoneTabs({ 'a/lib': { layout: 'list' }, 'b/lib': { scroll: 5 }, 'b/folders': { perRowUp: 3 } }, ['b']),
    { 'b/lib': { scroll: 5 }, 'b/folders': { perRowUp: 3 } })
})
