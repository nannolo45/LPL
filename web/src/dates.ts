// SPDX-License-Identifier: GPL-3.0-or-later
// The Date filter (docs/date-filter.md): capture dates picked as years, months or days. A picked date is the start
// of the capture time: '2026', '2026-12' or '2026-12-30'; NO_DATE stands for photos without one. Any of them matches.
// Going down a level narrows (picking December replaces 2026), dropping the last one goes back up.
import { fmtMonth } from './fields.ts'

export const NO_DATE = 'none'
export type DateCount = { v: string; n: number }
const SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const inside = (d: string, v: string) => d.startsWith(v + '-')
const parentOf = (v: string) => (v !== NO_DATE && v.length > 4 ? v.slice(0, v.lastIndexOf('-')) : '')

/** on: all of it is picked; part: only something inside it. */
export function dateState(dates: string[], v: string): 'on' | 'part' | 'off' {
  return dates.includes(v) ? 'on' : dates.some(d => inside(d, v)) ? 'part' : 'off'
}

export function toggleDate(dates: string[], v: string): string[] {
  const up = parentOf(v)
  if (dateState(dates, v) === 'off') {
    // the month and year above no longer count whole
    return [...dates.filter(d => !inside(v, d)), v].sort()
  }
  const left = dates.filter(d => d !== v && !inside(d, v))
  // the last month of a year (or day of a month) dropped: the whole year (month) again
  if (up && dateState(left, up) === 'off') left.push(up)
  return left.sort()
}

/** The chips of one level: years ('' as parent, newest first), the months of a year, the days of a month. */
export function dateLevel(days: DateCount[], parent: string): DateCount[] {
  const len = parent ? parent.length + 3 : 4
  const m = new Map<string, number>()
  for (const d of days) {
    if (d.v === NO_DATE || (parent && !inside(d.v, parent))) continue
    const k = d.v.slice(0, len)
    m.set(k, (m.get(k) || 0) + d.n)
  }
  const out = [...m].map(([v, n]) => ({ v, n })).sort((a, b) => (a.v < b.v ? -1 : 1))
  return parent ? out : out.reverse()
}

/** "2026", "December 2026", "30 Dec 2026", "no date". */
export function dateLabel(v: string): string {
  if (v === NO_DATE) return 'no date'
  if (v.length === 4) return v
  if (v.length === 7) return fmtMonth(v + '-01')
  return `${parseInt(v.slice(8, 10), 10)} ${SHORT[parseInt(v.slice(5, 7), 10) - 1]} ${v.slice(0, 4)}`
}
/** What a chip says inside its row: the year, the month's short name, or the day's number. */
export function chipLabel(v: string): string {
  return v.length === 7 ? SHORT[parseInt(v.slice(5, 7), 10) - 1] || v : v.length === 10 ? String(parseInt(v.slice(8, 10), 10)) : dateLabel(v)
}
export const datesText = (dates: string[]) => (dates.length === 1 ? dateLabel(dates[0]) : `${dates.length} dates`)
