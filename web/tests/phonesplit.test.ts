// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the phone's photo + panel split (src/phonesplit.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { clampSplit, dragSplit, keySplit, readSplit, SPLIT_MAX, SPLIT_MIN } from '../src/phonesplit.ts'

test('split: kept between 15 % and 75 % of the height', () => {
  assert.equal(clampSplit(0.5), 0.5)
  assert.equal(clampSplit(0.01), SPLIT_MIN)
  assert.equal(clampSplit(0.99), SPLIT_MAX)
  assert.equal(clampSplit(NaN), SPLIT_MIN)
})

test('split: the stored share, else the default', () => {
  assert.equal(readSplit('0.6', 0.4), 0.6)
  assert.equal(readSplit(null, 0.4), 0.4)
  assert.equal(readSplit('', 0.4), 0.4)
  assert.equal(readSplit('junk', 0.4), 0.4)
  assert.equal(readSplit('2', 0.4), SPLIT_MAX)
})

test('split: dragging down gives the photo more room, up gives the panel more', () => {
  assert.equal(dragSplit(0.4, 100, 1000), 0.5)
  assert.ok(Math.abs(dragSplit(0.4, -100, 1000) - 0.3) < 1e-9)
  assert.equal(dragSplit(0.4, 5000, 1000), SPLIT_MAX)
  assert.equal(dragSplit(0.4, -5000, 1000), SPLIT_MIN)
  assert.equal(dragSplit(0.4, 100, 0), 0.4)
})

test('split: keyboard steps on the handle', () => {
  assert.ok(Math.abs((keySplit(0.4, 'ArrowDown') ?? 0) - 0.45) < 1e-9)
  assert.ok(Math.abs((keySplit(0.4, 'ArrowUp') ?? 0) - 0.35) < 1e-9)
  assert.equal(keySplit(0.4, 'Home'), SPLIT_MIN)
  assert.equal(keySplit(0.4, 'End'), SPLIT_MAX)
  assert.equal(keySplit(0.4, 'a'), null)
})
