// SPDX-License-Identifier: GPL-3.0-or-later
// The zip's preparing line (2 Jan 2027: Tom saw no progress while a series zip was made on his phone).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { gb, prepText } from '../src/downloadtext.ts'

test('sizes read as KB, MB or GB', () => {
  assert.equal(gb(1500), '2 KB')
  assert.equal(gb(45_000_000), '45 MB')
  assert.equal(gb(1_234_000_000), '1.2 GB')
})

test('the preparing line says files, bytes and percent', () => {
  assert.equal(prepText('Grecia (originals)', { state: 'preparing', files: 40, files_done: 12, bytes: 1_200_000_000, bytes_done: 400_000_000 }),
    'Preparing the zip of “Grecia (originals)”: 12 of 40 files, 400 MB of 1.2 GB (33 %)')
  assert.equal(prepText('X', { state: 'preparing' }), 'Preparing the zip of “X”: 0 of … files')
})
