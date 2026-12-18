// SPDX-License-Identifier: GPL-3.0-or-later
// The bell (src/notices.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { onBar, progressText, unseen, type Notice } from '../src/notices.ts'

const n = (o: Partial<Notice>): Notice => ({ id: 'x', kind: 'scan', active: false, ts: 10, level: 'info', text: '', ...o })

test('the number counts what ended since the bell was opened, not what is still going', () => {
  assert.equal(unseen([n({ ts: 5 }), n({ ts: 20 }), n({ ts: 30, active: true })], 10), 1)
})

test('the bar: put away or never', () => {
  assert.equal(onBar(3, [], false), true)
  assert.equal(onBar(3, [3], false), false)
  assert.equal(onBar(4, [3], false), true)  // a new job shows the bar again
  assert.equal(onBar(4, [], true), false)
})

test('progress', () => {
  assert.equal(progressText(n({ total: 12, done: 3 })), '3 of 12')
  assert.equal(progressText(n({})), '')
})
