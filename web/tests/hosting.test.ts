// SPDX-License-Identifier: GPL-3.0-or-later
// Tests for "Host from this PC" in Settings (src/hosting.ts): npm test.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { addressLabel, bindLine, qrSrc, sortedAddresses } from '../src/hosting.ts'

test('the bind address is said plainly', () => {
  assert.equal(bindLine({ hosting: false }), '')
  assert.match(bindLine({ hosting: true, bind: '0.0.0.0', port: 8080, password: true }), /all network connections of this PC, port 8080\. Password required/)
  assert.match(bindLine({ hosting: true, bind: '127.0.0.1', port: 8080, password: false }), /this PC only/)
  assert.match(bindLine({ hosting: true, bind: '192.0.2.4', port: 9000, password: true }), /192\.0\.2\.4, port 9000/)
})

test('home network first, then Tailscale; QR only as an image source', () => {
  const h = { hosting: true, addresses: [
    { kind: 'tailscale' as const, url: 'http://100.64.1.2:8080', qr: '<svg/>' },
    { kind: 'lan' as const, url: 'http://192.0.2.4:8080' }] }
  const s = sortedAddresses(h)
  assert.deepEqual(s.map(a => a.kind), ['lan', 'tailscale'])
  assert.match(addressLabel(s[1]), /Tailscale/)
  assert.equal(qrSrc(s[0]), null)
  assert.equal(qrSrc(s[1]), 'data:image/svg+xml;charset=utf-8,%3Csvg%2F%3E')
})
