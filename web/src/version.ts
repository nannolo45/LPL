// SPDX-License-Identifier: GPL-3.0-or-later
// Which build is running: the web bundle's commit and date (baked in by vite.config.ts from the Docker build) and
// the server's (GET /api/status "build"). Shown at the bottom of Settings and of the phone's ⋮ menu.
declare const __LPL_SHA__: string
declare const __LPL_BUILD__: string

export interface BuildInfo { sha: string; date: string }
export const WEB_BUILD: BuildInfo = { sha: typeof __LPL_SHA__ === 'string' ? __LPL_SHA__ : 'dev', date: typeof __LPL_BUILD__ === 'string' ? __LPL_BUILD__ : '' }

const fmtDate = (iso: string): string => {
  const d = new Date(iso)
  if (!iso || isNaN(d.getTime())) return ''
  return `${d.getDate()} ${d.toLocaleString('en-GB', { month: 'short' })} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
const one = (b: BuildInfo) => [b.sha || 'dev', fmtDate(b.date)].filter(Boolean).join(' · ')
/** "LPL 8f8aab3 · 3 Dec 15:15"; when the server runs another build than the page: both. */
export function versionLine(web: BuildInfo, server?: BuildInfo | null): string {
  if (!server || (server.sha || 'dev') === (web.sha || 'dev')) return 'LPL ' + one(web)
  return `LPL page ${one(web)} · server ${one(server)}`
}
