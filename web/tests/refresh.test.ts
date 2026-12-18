// SPDX-License-Identifier: GPL-3.0-or-later
// The toast after Refresh (src/refreshtext.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { refreshSummary } from '../src/refreshtext.ts'

const base = { folder: '', ended: 1, seconds: 0.4, photos: 30, new_or_changed: 0, xmp_changed: 0, versions: 0, missing: 0 }

test('nothing found', () => {
  assert.equal(refreshSummary(base, '2024/2024-05-01 Walk'), 'Nothing new in 2024-05-01 Walk')
  assert.equal(refreshSummary(base, ''), 'Nothing new in the library')
})

test('what was found', () => {
  assert.equal(refreshSummary({ ...base, xmp_changed: 3, missing: 1 }, 'Lake'), 'Refreshed in Lake: 3 with new ratings or edits, 1 gone')
  assert.equal(refreshSummary(null, ''), 'Refreshed in the library')
})

test('previews being rendered', () => {
  assert.equal(refreshSummary({ ...base, xmp_changed: 1, render: { count: 1, where: 'NAS' } }, 'Lake'),
    'Refreshed in Lake: 1 with new ratings or edits, updating 1 preview on NAS')
  assert.equal(refreshSummary({ ...base, render: { count: 0, where: null, stale: 2 } }, ''),
    "Refreshed in the library: 2 previews can't be updated: no PC or NAS can render now")
})
