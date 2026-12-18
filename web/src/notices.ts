// SPDX-License-Identifier: GPL-3.0-or-later
// The notification center (docs/notifications.md): what LPL does in the background (previews rendered on a PC or
// the NAS, scans that found new ratings or edits), behind the bell. Plain functions without React, so they can be
// tested with Node (tests/notices.test.ts).

export interface Notice {
  id: string; kind: string; active: boolean; ts: number | null; level: 'info' | 'warn' | 'error'; text: string
  why?: string | null; device?: string; online?: boolean; total?: number; done?: number; job?: number
}

const SEEN = 'lpl.notices.seen'
const AWAY = 'lpl.renderbar.away'    // the jobs whose bar was put away (into the bell)
const NEVER = 'lpl.renderbar.never'  // keep every new job in the bell: no bar under the top bar
export const NOTICES_CHANGED = 'lpl-notices-changed'

const read = <T>(k: string, d: T): T => { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v) } catch { return d } }
const write = (k: string, v: unknown) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* ignore */ }; try { window.dispatchEvent(new Event(NOTICES_CHANGED)) } catch { /* Node */ } }

export const seenAt = (): number => read(SEEN, 0)
export const markSeen = (t: number) => write(SEEN, t)
export const awayJobs = (): number[] => read(AWAY, [])
export const barNever = (): boolean => read(NEVER, false)
export const setBarNever = (v: boolean) => write(NEVER, v)
/** Put the bar away: these jobs stay in the bell only. A job that starts later shows the bar again. */
export const putAway = (jobs: number[]) => write(AWAY, [...new Set([...awayJobs(), ...jobs])].slice(-200))
export const bringBack = () => write(AWAY, [])

/** Is this job's line shown under the top bar? */
export const onBar = (job: number, away: number[], never: boolean) => !never && !away.includes(job)

/** The number on the bell: things that ended or happened since the bell was last opened. */
export function unseen(items: Notice[], seen: number): number {
  return items.filter(i => !i.active && (i.ts || 0) > seen).length
}

/** "3 of 12" for a job still going. */
export function progressText(i: Notice): string {
  return i.total ? `${i.done || 0} of ${i.total}` : ''
}
