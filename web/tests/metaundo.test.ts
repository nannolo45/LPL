// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the library's undo of rating, labels and tags (src/metaundo.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { undoMetaCalls } from '../src/metaundo.ts'

const P = (id: number, rating: number, labels: number[] = [], tags: string[] = []) => ({ id, rating, labels, tags })

test('rating: each photo gets its old rating back, photos alike share a call', () => {
  assert.deepEqual(undoMetaCalls([P(1, 2), P(2, 2), P(3, 0), P(4, 5)], { rating: 5 }), [
    { ids: [1, 2], body: { rating: 2 } }, { ids: [3], body: { rating: 0 } }])
})

test('labels: the old set is put back whole', () => {
  assert.deepEqual(undoMetaCalls([P(1, 0, [2, 0])], { toggle_label: 1 }), [{ ids: [1], body: { add_labels: [0, 2], remove_labels: [1, 3, 4] } }])
})

test('tags: only what the change added or took away, per photo', () => {
  assert.deepEqual(undoMetaCalls([P(1, 0, [], ['a']), P(2, 0, [], [])], { attach: ['|a|'] }), [{ ids: [2], body: { detach: ['a'] } }])
  assert.deepEqual(undoMetaCalls([P(1, 0, [], ['a']), P(2, 0, [], [])], { detach: ['a'] }), [{ ids: [1], body: { attach: ['a'] } }])
  assert.deepEqual(undoMetaCalls([P(1, 0, [], ['a'])], { attach: ['a'], version: 2 }), [])
  assert.deepEqual(undoMetaCalls([P(1, 3)], { rating: 1, version: 2 }), [{ ids: [1], body: { rating: 3, version: 2 } }])
})
