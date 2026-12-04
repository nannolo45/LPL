// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the gesture map (src/gestures.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cleanGestures, GESTURES, gestureIn } from '../src/gestures.ts'

test('defaults: the phone double-taps the empty board for a rectangle, a computer still makes a note', () => {
  assert.equal(gestureIn({}, 'board.empty.double', true), 'rect')
  assert.equal(gestureIn({}, 'board.empty.double', false), 'note')
  assert.equal(gestureIn({}, 'library.photo.tap', true), 'open')
  assert.equal(gestureIn({}, 'board.inside.double', true), 'rect')   // inside a frame too: a rectangle picks its photos
  assert.equal(gestureIn({}, 'board.inside.long', true), 'rect')
  assert.equal(gestureIn({}, 'unknown.key', true), 'nothing')
  assert.equal(gestureIn({}, 'library.photo.long', true), 'dragselect')   // drag to select (docs/phone-drag-select.md)
  assert.equal(gestureIn({ 'library.photo.long': 'select' }, 'library.photo.long', true), 'select')  // the old choice stays
})

test('stored choices: only known gestures with one of their own options', () => {
  assert.deepEqual(cleanGestures({ 'board.empty.double': 'fit', 'board.photo.double': 'rect', 'x.y': 'open', 'library.photo.long': 3 }), { 'board.empty.double': 'fit' })
  assert.deepEqual(cleanGestures(null), {})
  assert.equal(gestureIn({ 'board.empty.double': 'note' }, 'board.empty.double', true), 'note')
})

test('every default is one of its options', () => {
  for (const g of GESTURES) for (const d of [g.def.phone, g.def.desktop]) assert.ok(g.options.some(o => o[0] === d), g.key + ' ' + d)
})
