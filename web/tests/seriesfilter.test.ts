// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for filters and sort in the Series view (src/seriesfilter.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { arrange, cleanFilters, EMPTY_SCOPE, isFiltered, isSorted, matches, SERIES_SORT } from '../src/seriesfilter.ts'

const ps = [1, 2, 3, 1000000001].map(id => ({ id }))
const ids = (x: { id: number }[]) => x.map(p => p.id)

test('no answer: everything, in its own order', () => {
  assert.deepEqual(ids(arrange(ps, null, true, false)), ids(ps))
  assert.equal(matches(null, 7), true)
})
test('a filter keeps the series order, a sort follows the answer; a copy goes with its photo', () => {
  const m = new Map([[3, 0], [1, 1]])
  assert.deepEqual(ids(arrange(ps, m, true, false)), [1, 3, 1000000001])
  assert.deepEqual(ids(arrange(ps, m, true, true)), [3, 1, 1000000001])
  assert.deepEqual(ids(arrange(ps, m, false, true)), [3, 1, 1000000001, 2])
  assert.deepEqual(ids(ps), [1, 2, 3, 1000000001])   // the lane itself is not touched
  assert.equal(matches(m, 1000000001), true)
  assert.equal(matches(m, 2), false)
})
test('what counts as filtered and sorted', () => {
  assert.equal(isFiltered(EMPTY_SCOPE.filters), false)
  assert.equal(isFiltered({ show_hidden: true, label_mode: 'and' }), false)
  assert.equal(isFiltered({ dates: ['2026'] }), true)
  assert.deepEqual(cleanFilters({ ratings: [0], labels: [1], label_mode: 'and', edited: '' }), { ratings: [0], labels: [1], label_mode: 'and' })
  assert.equal(isSorted(SERIES_SORT), false)
  assert.equal(isSorted([{ f: 'custom', d: 'desc' }]), true)
  assert.equal(isSorted([{ f: 'rating', d: 'desc' }, { f: 'custom', d: 'asc' }]), true)
})
