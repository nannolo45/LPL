// SPDX-License-Identifier: GPL-3.0-or-later
// Updating LPL from the app (docs/self-update.md): what the server says (GET /api/update) turned into the line at
// the bottom of Settings. No imports at run time, so the tests run it directly.

export interface UpdateInfo {
  available: boolean
  reason: null | 'off' | 'not_docker' | 'no_socket' | 'no_permission'
  socket?: string; gid?: number | null
  phase: 'idle' | 'checking' | 'pulling' | 'restarting' | 'failed'
  checked: number | null
  update: boolean | null
  downloaded?: boolean
  error: string | null
  progress: { done: number; total: number } | null
  stopped?: number | null
  current: { sha: string; date: string }
  to?: { sha: string; date: string }
  last: { ok: boolean; ts?: number; error?: string; log?: string; to?: { sha: string }; reported?: boolean } | null
}

const mb = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.round(b / 1e6)} MB`)
const hm = (ts: number) => { const d = new Date(ts * 1000); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }

/** The download as a fraction (null: not known yet) and its words. */
export function pullProgress(p: UpdateInfo['progress']): { frac: number | null; text: string } {
  if (!p || !p.total) return { frac: null, text: 'Downloading the new version…' }
  const frac = Math.max(0, Math.min(1, p.done / p.total))
  return { frac, text: `Downloading the new version: ${mb(p.done)} of ${mb(p.total)} (${Math.round(frac * 100)} %)` }
}

/** The lines the NAS's compose file needs, once, so LPL can update itself (reason no_socket / no_permission). */
export const SOCKET_LINE = '- /var/run/docker.sock:/var/run/docker.sock'
export function groupLines(gid: number | null | undefined): string {
  return `group_add:\n  - "${gid ?? 'GROUP ID'}"`
}

/** What the line says when nothing is running. */
export function idleText(u: UpdateInfo, now = Date.now() / 1000): string {
  if (u.error) return u.error
  if (u.update) return u.downloaded ? 'A new version is downloaded and ready to install.' : 'A new version of LPL is ready to install.'
  if (u.update === false) return `Up to date${u.checked ? ` (checked at ${hm(u.checked)})` : ''}.`
  return u.checked && now - u.checked < 60 ? 'Could not tell whether there is a new version.' : 'Not checked for a new version yet.'
}

/** The last update's outcome, while it is fresh (a day): only a failure needs saying, the version line shows success. */
export function lastFailure(u: UpdateInfo, now = Date.now() / 1000): string | null {
  const l = u.last
  if (!l || l.ok || !l.ts || now - l.ts > 86400) return null
  return `The last update did not work, so the old version was started again: ${l.error || 'no reason given'}.`
}
