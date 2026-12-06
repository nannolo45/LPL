// SPDX-License-Identifier: GPL-3.0-or-later
// The NAS worker's lines on the bar at the top (src/nasline.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { nasLine, nasFraction, canRetry, secs } from '../src/nasline.ts'

const base = { id: 7, agent_id: 'nas', agent_name: 'NAS', online: true, total: 4, created: 0, ended: null }
const prog = (o: object) => ({ job: 7, total: 4, done: 0, failed: 0, current: null, started: 1000, ended: null, stopped: false, ...o })

test('a PC job is not the NAS\'s', () => {
  assert.equal(nasLine({ ...base, agent_id: 'pc1', kind: 'render', status: 'taken', progress: null } as any), null)
})

test('waiting, running with phase and time left, done', () => {
  assert.equal(nasLine({ ...base, kind: 'rawdenoise', status: 'queued', progress: null } as any), 'AI raw denoise on the NAS: waiting (4 photos)')
  const run = { ...base, kind: 'denoise', status: 'taken', progress: prog({ done: 1, current: 'IMG_1.CR2', phase: 'model', fraction: 0.5, estimate_s: 600 }) }
  // 100 s for half the job: 100 s left, said as about 2 min
  assert.equal(nasLine(run as any, 1100), 'AI denoise on the NAS: 1 of 4 · IMG_1.CR2 (model) · about 2 min left')
  assert.equal(nasFraction(run as any), 0.5)
  const fresh = { ...base, kind: 'upscale', status: 'taken', progress: prog({ phase: 'load', fraction: 0, estimate_s: 7200 }) }
  assert.equal(nasLine(fresh as any, 1001), 'AI upscale 2× on the NAS: 0 of 4 (loading the model) · about 2.0 h left')
  const done = { ...base, kind: 'export', status: 'done', progress: prog({ done: 3, failed: 1, ended: 1300 }) }
  assert.equal(nasLine(done as any), 'Exporting on the NAS: done, 3 of 4 in 5 min')
  assert.equal(canRetry(done as any), true)
  assert.equal(canRetry({ ...done, progress: prog({ done: 4, ended: 1300 }) } as any), false)
  assert.equal(canRetry({ ...done, status: 'stopped' } as any), true)
})

test('seconds in words', () => {
  assert.equal(secs(0.2), '1 s')
  assert.equal(secs(89), '89 s')
  assert.equal(secs(483), '8 min')
  assert.equal(secs(7200), '2.0 h')
})

test('the NAS worker is listed but never an edit target', async () => {
  const { needsDeviceChoice, defaultAgent, editTargets } = await import('../src/devices.ts')
  const pc = { id: 'pc', name: 'Desktop', os: 'windows', online: true }
  const nas = { id: 'nas', name: 'NAS', os: 'nas', online: true }
  assert.deepEqual(editTargets([pc, nas]).map(a => a.id), ['pc'])
  assert.equal(needsDeviceChoice([pc, nas]), false)  // one PC and the NAS: the PC, no question
  assert.equal(defaultAgent([nas], null), null)
})
