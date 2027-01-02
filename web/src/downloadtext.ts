// SPDX-License-Identifier: GPL-3.0-or-later
// Words for a zip being prepared (download.ts): apart, so npm test can load them.

/** How far the server is in making a zip ready (server/lpl/download.py prep). */
export interface Prep { state: 'preparing' | 'ready' | 'failed' | 'stopped'; files?: number; files_done?: number; bytes?: number; bytes_done?: number; size?: number; error?: string }

export function gb(n: number): string {
  return n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`
}

/** "Preparing the zip of “Grecia (originals)”: 12 of 40 files, 0.4 of 1.2 GB (33 %)" */
export function prepText(title: string, st: Prep): string {
  const b = st.bytes || 0, d = st.bytes_done || 0
  const pct = b ? ` (${Math.floor((d / b) * 100)} %)` : ''
  return `Preparing the zip of “${title}”: ${st.files_done || 0} of ${st.files || '…'} files` + (b ? `, ${gb(d)} of ${gb(b)}${pct}` : '')
}
