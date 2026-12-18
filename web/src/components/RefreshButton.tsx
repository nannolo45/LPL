// SPDX-License-Identifier: GPL-3.0-or-later
// Desktop top bar: Refresh. Looks on disk for ratings, labels, tags and edits changed outside LPL, in the open
// folder only when one is open (seconds), else in the whole library (src/refresh.ts).
import { useState } from 'react'
import { useStore } from '../store'
import { refreshFromDisk } from '../refresh'

export const REFRESH_ICON = (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M20 11a8 8 0 10-2.3 5.7" /><path d="M20 4v7h-7" />
  </svg>
)

export function RefreshButton() {
  const s = useStore()
  const [busy, setBusy] = useState(false)
  const folder = s.filters.folder || ''
  const where = folder ? `the folder ${folder.split('/').pop()}` : 'the whole library'
  const go = () => {
    if (busy) return
    setBusy(true)
    refreshFromDisk(folder, s.toast, s.reload).catch(e => s.toast(String(e.message || e))).finally(() => setBusy(false))
  }
  return (
    <button className={'btn ghost refresh-btn' + (busy ? ' spinning' : '')} onClick={go} disabled={busy} aria-busy={busy}
      title={`Refresh: read new ratings, labels and edits from disk in ${where}`} aria-label="Refresh from disk">
      {REFRESH_ICON}
    </button>
  )
}
