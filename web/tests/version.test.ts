// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for the build line (src/version.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { versionLine } from '../src/version.ts'

test('one line for the build; both when page and server differ', () => {
  assert.equal(versionLine({ sha: 'dev', date: '' }), 'LPL dev')
  assert.equal(versionLine({ sha: 'dev', date: '' }, { sha: 'dev', date: '' }), 'LPL dev')
  assert.match(versionLine({ sha: '8f8aab3', date: '2026-12-03T15:15:00' }, { sha: '8f8aab3', date: '' }), /^LPL 8f8aab3 · 3 Dec 15:15$/)
  assert.match(versionLine({ sha: 'aaaaaaa', date: '' }, { sha: 'bbbbbbb', date: '' }), /page aaaaaaa · server bbbbbbb/)
})
