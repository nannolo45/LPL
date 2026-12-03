// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the board's geometry (src/boardgeom.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fitFrame, MIN_ZOOM, resizeRect, stepZoom } from '../src/boardgeom.ts'

test('zoom steps: 10% between 20% and 200%, multiplicative below and above, never under 5%', () => {
  assert.equal(stepZoom(1, -1), .9)
  assert.equal(stepZoom(.3, -1), .2)
  assert.equal(stepZoom(.2, -1), .16)
  assert.equal(stepZoom(.16, -1), .128)
  let z = 1
  for (let k = 0; k < 40; k++) z = stepZoom(z, -1)
  assert.equal(z, MIN_ZOOM)
  assert.equal(stepZoom(.05, 1), .063)
  assert.equal(stepZoom(.18, 1), .2)     // back on the 10% grid
  assert.equal(stepZoom(.2, 1), .3)
  assert.equal(stepZoom(2, 1), 2.5)
})

test('resizing a frame from any side keeps the opposite side still', () => {
  const f = { x: 100, y: 100, w: 400, h: 300 }
  assert.deepEqual(resizeRect(f, 'se', 50, 20), { x: 100, y: 100, w: 450, h: 320 })
  assert.deepEqual(resizeRect(f, 'nw', 50, 20), { x: 150, y: 120, w: 350, h: 280 })
  assert.deepEqual(resizeRect(f, 'w', -40, 99), { x: 60, y: 100, w: 440, h: 300 })
  assert.deepEqual(resizeRect(f, 'n', 0, -10), { x: 100, y: 90, w: 400, h: 310 })
  // never smaller than the minimum, and the far side stays put
  assert.deepEqual(resizeRect(f, 'w', 1000, 0), { x: 340, y: 100, w: 160, h: 300 })
  assert.deepEqual(resizeRect(f, 'e', -1000, 0), { x: 100, y: 100, w: 160, h: 300 })
})

test('fit to photos: what is inside plus padding, room for the name bar', () => {
  assert.equal(fitFrame([]), null)
  assert.deepEqual(fitFrame([{ x: 100, y: 200, w: 150, h: 100 }, { x: 300, y: 250, w: 150, h: 100 }]), { x: 70, y: 156, w: 410, h: 224 })
  assert.deepEqual(fitFrame([{ x: 0, y: 0, w: 10, h: 10 }]), { x: -30, y: -44, w: 160, h: 120 })
})
