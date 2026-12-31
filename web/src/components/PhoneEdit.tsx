// SPDX-License-Identifier: GPL-3.0-or-later
import { useEffect, useRef, useState } from 'react'
import { nestedName, openPlaceOf } from '../stripedit'
import { useStore } from '../store'
import { inShell, isAndroidBrowser, phoneEditLink } from '../devices'

/** The current list's name for the phone app: the series, the folder or the tag it shows. */
export function useListTitle(ids: number[] = []): { series: number | null; title: string | null; place: string | null } {
  return listTitleOf(useStore(), ids)
}
export function listTitleOf(s: ReturnType<typeof useStore>, ids: number[] = []): { series: number | null; title: string | null; place: string | null } {
  if (s.view === 'board') { const t = openPlaceOf(ids); if (t) return { series: null, title: t, place: t } }  // the Series view: not the Library's filters
  const sid = s.filters.series ?? null
  // the full nested name ("Grecia/Atene/02"), as everywhere a series is sent to darktable (docs/strip-edit-nest.md)
  // `place` (R21): where the photos are sent from: the series, series folder or library folder; a tag is a list, not a place
  if (sid != null) { const t = nestedName({ kind: 'series', id: sid }, s.series, s.seriesFolders) || null; return { series: sid, title: t, place: t } }
  if (s.filters.series_folder != null) { const t = nestedName({ kind: 'folder', id: s.filters.series_folder }, s.series, s.seriesFolders) || null; return { series: null, title: t, place: t } }
  if (s.filters.folder) { const t = s.filters.folder.split('/').filter(Boolean).join('/') || null; return { series: null, title: t, place: t } }
  return { series: null, title: s.filters.tag ?? null, place: null }
}

/** "Edit on this phone": only in a browser on Android and not in local mode. A plain link the user taps (Android
 *  opens apps only on a tap), so no job is made. Chrome goes to android-app.html by itself when the app is
 *  missing; Firefox doesn't reliably, so if the page is still showing a moment after the tap, a note says so.
 *  The LPL shell app handles the link itself and says so natively when the app is missing: no note there. */
/** What "Edit on this phone" needs: whether the darktable app can be opened from here (a browser on Android, not in
 *  local mode), the link for some photos, what to do on the tap and the note shown when the app didn't open. */
export function usePhoneEdit() {
  const s = useStore()
  const [missing, setMissing] = useState(false)
  const timer = useRef<number>()
  useEffect(() => {
    const h = () => { if (document.hidden) { window.clearTimeout(timer.current); setMissing(false) } }
    document.addEventListener('visibilitychange', h)
    return () => { document.removeEventListener('visibilitychange', h); window.clearTimeout(timer.current) }
  }, [])
  const available = isAndroidBrowser() && !!s.status && !s.isLocal
  const link = (o: { ids: number[]; start: number; series?: number | null; title?: string | null; version?: number | null; place?: string | null }) =>
    // a button that names nothing sends from where this list is (series, folder; R21)
    phoneEditLink({ origin: location.origin, ...(o.title == null && o.place === undefined ? { ...o, ...(({ title, place }) => ({ title, place }))(listTitleOf(s)) } : o) })
  const tapped = () => {
    setMissing(false)
    window.clearTimeout(timer.current)
    if (inShell()) return
    timer.current = window.setTimeout(() => { if (!document.hidden) setMissing(true) }, 1800)
  }
  const note = missing && (
    <div className="toast row" role="status" style={{ gap: 10, top: 'calc(70px + env(safe-area-inset-top))', bottom: 'auto' }}>
      <span className="grow">The darktable app didn't open. Not on this phone yet? <a href="/android-app.html" style={{ color: 'inherit', fontWeight: 600 }}>How to get it</a></span>
      <button className="btn ghost tiny" style={{ color: 'inherit' }} aria-label="Close" onClick={() => setMissing(false)}>×</button>
    </div>
  )
  return { available, link, tapped, note }
}

export function EditOnPhone({ ids, start, series, title, version, place, className = 'btn big', label = 'Edit on this phone' }: {
  ids: number[]; start: number; series?: number | null; title?: string | null; version?: number | null; place?: string | null; className?: string; label?: string
}) {
  const ph = usePhoneEdit()
  if (!ph.available) return null
  return (
    <>
      <a className={className} href={ph.link({ ids, start, series, title, version, place })} onClick={ph.tapped}
        style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', textDecoration: 'none' }}>{label}</a>
      {ph.note}
    </>
  )
}
