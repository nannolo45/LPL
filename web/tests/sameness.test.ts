// SPDX-License-Identifier: GPL-3.0-or-later
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { copyable, diffText, fileDiffText, summary } from '../src/sameness.ts'

const row = (field: string, same: boolean | null, files?: any) => ({ field, label: field === 'icc_in' ? 'input colour profiles (ICC)' : field, text: '', same, files })
const dev = (id: string, rows: any[], nas = false) => ({ id, name: id === 'nas' ? 'NAS' : 'Desktop', online: true, nas, at: 1, rows, same: rows.every(r => r.same !== false), opencl: null })

test('summary says what differs where', () => {
  assert.equal(summary(null).text, 'no device has reported yet')
  const o = { reference: 'nas', devices: [dev('nas', [row('darktable', null)], true), dev('pc', [row('darktable', true), row('icc_in', false)])] }
  assert.deepEqual(summary(o), { text: 'Desktop: input colour profiles differ', warn: true })
})

test('a PC can send the profiles the NAS lacks', () => {
  const d = dev('pc', [row('icc_in', false, { missing: [], extra: ['cam.icc'], different: [] }), row('watermarks', false, { missing: ['x.svg'], extra: [], different: [] })])
  assert.deepEqual(copyable({ reference: 'nas', devices: [] }, d), ['icc_in'])
  assert.deepEqual(copyable({ reference: 'pc2', devices: [] }, d), [])
  assert.equal(fileDiffText({ missing: ['a'], extra: ['b'], different: [] }, 'Desktop'), 'missing on Desktop: a · only on Desktop: b')
})

test('a result in words', () => {
  const base = { id: 'pc', name: 'Desktop', state: 'done', error: null }
  assert.equal(diffText({ ...base, reference: true }, 'NAS'), 'the reference')
  assert.equal(diffText({ ...base, diff: { same_size: true, mean: 0, over: 0, max: 0, verdict: 'identical' } }, 'NAS'), 'identical to NAS')
  assert.match(diffText({ ...base, diff: { same_size: true, mean: 3.2, over: 12.5, max: 80, verdict: 'different' } }, 'NAS'), /different from NAS: mean difference 3.20 of 255, 12.5%/)
  assert.match(diffText({ ...base, diff: { same_size: false, size_a: [10, 5], size_b: [9, 5], verdict: 'different' } }, 'NAS'), /different size: 9×5 here, 10×5 on NAS/)
  assert.match(diffText({ ...base, state: 'failed', error: 'boom' }, 'NAS'), /not rendered: boom/)
})
