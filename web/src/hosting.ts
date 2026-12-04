// SPDX-License-Identifier: GPL-3.0-or-later
// "Host from this PC" (docs/host-from-pc.md): what Settings › Devices & library shows about how the phone and the
// other PCs reach a PC that hosts its own library. Pure functions, tested in tests/hosting.test.ts.

export interface HostAddress { kind: 'lan' | 'tailscale'; url: string; qr?: string | null }
export interface HostInfo {
  hosting: boolean; bind?: string; port?: number; addresses?: HostAddress[]; password?: boolean; on_this_pc?: boolean; host_agent?: string
}

const LOOPBACK = new Set(['127.0.0.1', '::1', 'localhost'])

/** One line that says plainly where the library listens. */
export function bindLine(h: HostInfo): string {
  if (!h.hosting) return ''
  const port = h.port ?? 8080
  if (LOOPBACK.has(h.bind || '')) return `Listening on this PC only (${h.bind}:${port}): other devices cannot reach it.`
  const where = !h.bind || h.bind === '0.0.0.0' || h.bind === '::' ? 'all network connections of this PC' : h.bind
  return `Listening on ${where}, port ${port}. ${h.password ? 'Password required.' : 'NO PASSWORD: not reachable.'}`
}

/** Home Wi-Fi first (works only at home), then Tailscale (works anywhere the phone has Tailscale on). */
export function addressLabel(a: HostAddress): string {
  return a.kind === 'tailscale' ? 'Tailscale (at home and away)' : 'Home network (Wi-Fi at home)'
}

export function sortedAddresses(h: HostInfo): HostAddress[] {
  const order = (a: HostAddress) => (a.kind === 'lan' ? 0 : 1)
  return [...(h.addresses || [])].sort((a, b) => order(a) - order(b) || a.url.localeCompare(b.url))
}

/** The QR picture as an image source (never inserted as markup). */
export function qrSrc(a: HostAddress): string | null {
  return a.qr ? 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(a.qr) : null
}
