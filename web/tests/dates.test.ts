// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the Date filter's picking rules (src/dates.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { chipLabel, dateLabel, dateLevel, dateState, datesText, toggleDate } from '../src/dates.ts'
import { filterLabel } from '../src/phonelayout.ts'

test('picking a month narrows its year, dropping it widens again', () => {
  let d = toggleDate([], '2026')
  assert.deepEqual(d, ['2026'])
  d = toggleDate(d, '2026-12')
  assert.deepEqual(d, ['2026-12'])
  assert.equal(dateState(d, '2026'), 'part')
  d = toggleDate(d, '2026-12-30')
  assert.deepEqual(d, ['2026-12-30'])
  d = toggleDate(d, '2026-12-28')
  assert.deepEqual(d, ['2026-12-28', '2026-12-30'])
  d = toggleDate(toggleDate(d, '2026-12-28'), '2026-12-30')
  assert.deepEqual(d, ['2026-12'])
  assert.deepEqual(toggleDate(d, '2026-12'), ['2026'])
})

test('several months and years side by side; a year chip drops everything in it', () => {
  const d = ['2024', '2026-03', '2026-12-30']
  assert.deepEqual(toggleDate(d, '2026-05'), ['2024', '2026-03', '2026-05', '2026-12-30'])
  assert.deepEqual(toggleDate(d, '2026'), ['2024'])
  assert.deepEqual(toggleDate(d, '2026-12'), ['2024', '2026-03'])
  assert.deepEqual(toggleDate(['2024', 'none'], 'none'), ['2024'])
})

test('levels add up their days', () => {
  const days = [{ v: '2025-01-02', n: 1 }, { v: '2026-03-01', n: 2 }, { v: '2026-12-01', n: 3 }, { v: '2026-12-30', n: 4 }, { v: 'none', n: 9 }]
  assert.deepEqual(dateLevel(days, ''), [{ v: '2026', n: 9 }, { v: '2025', n: 1 }])
  assert.deepEqual(dateLevel(days, '2026'), [{ v: '2026-03', n: 2 }, { v: '2026-12', n: 7 }])
  assert.deepEqual(dateLevel(days, '2026-12'), [{ v: '2026-12-01', n: 3 }, { v: '2026-12-30', n: 4 }])
})

test('labels', () => {
  assert.deepEqual(['2026', '2026-12', '2026-12-03', 'none'].map(dateLabel), ['2026', 'December 2026', '3 Dec 2026', 'no date'])
  assert.deepEqual(['2026', '2026-12', '2026-12-03', 'none'].map(chipLabel), ['2026', 'Dec', '3', 'no date'])
  assert.equal(datesText(['2025', '2026-12']), '2 dates')
  assert.equal(filterLabel({ dates: ['2026-12'] }).text, '⚲ December 2026')
})
