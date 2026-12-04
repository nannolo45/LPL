// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for drag to select (src/dragselect.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { dragModeFor, dragRange, edgeSpeed } from '../src/dragselect.ts'

const order = [10, 11, 12, 13, 14, 15]

test('a long press alone selects the photo', () => {
  assert.deepEqual(dragRange(order, [], 12, 12, 'add'), [12])
})

test('dragging forward and backward selects the range from the first photo; dragging back shrinks it', () => {
  assert.deepEqual(dragRange(order, [], 12, 14, 'add'), [12, 13, 14])
  assert.deepEqual(dragRange(order, [], 12, 13, 'add'), [12, 13])
  assert.deepEqual(dragRange(order, [], 12, 10, 'add'), [10, 11, 12])
})

test('photos selected before the drag stay selected when the range moves away from them', () => {
  assert.deepEqual(dragRange(order, [15], 11, 13, 'add'), [15, 11, 12, 13])
  assert.deepEqual(dragRange(order, [15, 12], 11, 13, 'add'), [15, 12, 11, 13])
  assert.deepEqual(dragRange(order, [15, 12], 11, 11, 'add'), [15, 12, 11])  // back to the start: 12 stays (it was in base)
})

test('a drag that starts on a selected photo deselects the range', () => {
  assert.equal(dragModeFor(true, [11, 12, 13], 12), 'remove')
  assert.equal(dragModeFor(true, [11, 13], 12), 'add')
  assert.equal(dragModeFor(false, [12], 12), 'add')        // not selecting yet: a long press always selects
  assert.deepEqual(dragRange(order, [10, 11, 12, 13, 14], 12, 14, 'remove'), [10, 11])
  assert.deepEqual(dragRange(order, [10, 11, 12, 13, 14], 12, 12, 'remove'), [10, 11, 13, 14])
})

test('unknown ids: the start photo alone', () => {
  assert.deepEqual(dragRange(order, [], 12, 99, 'add'), [12])
  assert.deepEqual(dragRange(order, [1], 99, 12, 'add'), [1, 99])
})

test('auto-scroll speed near the edges', () => {
  assert.equal(edgeSpeed(300, 0, 600), 0)
  assert.ok(edgeSpeed(5, 0, 600) < 0)
  assert.ok(edgeSpeed(595, 0, 600) > 0)
  assert.ok(edgeSpeed(595, 0, 600) > edgeSpeed(560, 0, 600))
  assert.equal(edgeSpeed(-50, 0, 600), -22)   // past the edge: full speed, no more
  assert.equal(edgeSpeed(700, 0, 600), 22)
})
