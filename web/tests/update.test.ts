// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the update line in Settings (src/updateline.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { groupLines, idleText, lastFailure, pullProgress, type UpdateInfo } from '../src/updateline.ts'

const base: UpdateInfo = { available: true, reason: null, phase: 'idle', checked: null, update: null, error: null, progress: null,
  current: { sha: 'aaaaaaa', date: '' }, last: null }

test('download progress in MB and per cent, unknown until Docker reports sizes', () => {
  assert.deepEqual(pullProgress(null), { frac: null, text: 'Downloading the new version…' })
  const p = pullProgress({ done: 50e6, total: 200e6 })
  assert.equal(p.frac, 0.25)
  assert.equal(p.text, 'Downloading the new version: 50 MB of 200 MB (25 %)')
})

test('idle line: new version, up to date, error', () => {
  assert.equal(idleText({ ...base, update: true }), 'A new version of LPL is ready to install.')
  assert.equal(idleText({ ...base, update: true, downloaded: true }), 'A new version is downloaded and ready to install.')
  assert.match(idleText({ ...base, update: false, checked: 1000 }), /^Up to date \(checked at \d\d:\d\d\)\.$/)
  assert.equal(idleText({ ...base, error: 'Could not check for updates: boom' }), 'Could not check for updates: boom')
  assert.equal(idleText(base), 'Not checked for a new version yet.')
})

test('a failed update is said for a day; a good one is not', () => {
  const now = 2e9
  assert.equal(lastFailure({ ...base, last: { ok: true, ts: now - 10 } }, now), null)
  assert.match(lastFailure({ ...base, last: { ok: false, ts: now - 10, error: 'the new container stopped (exit code 3)' } }, now)!, /old version was started again: the new container stopped/)
  assert.equal(lastFailure({ ...base, last: { ok: false, ts: now - 90000, error: 'x' } }, now), null)
})

test('the group line names the socket group when the server knows it', () => {
  assert.equal(groupLines(999), 'group_add:\n  - "999"')
  assert.equal(groupLines(null), 'group_add:\n  - "GROUP ID"')
})
