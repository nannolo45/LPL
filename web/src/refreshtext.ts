// SPDX-License-Identifier: GPL-3.0-or-later
// What a Refresh found, in words (src/refresh.ts). Plain functions, tested with Node (tests/refresh.test.ts).

export interface ScanResult { folder: string; ended: number; seconds: number; photos: number; new_or_changed: number; xmp_changed: number; versions: number; missing: number
  /** previews queued for rendering after the scan: count, and on which device (or why none) */
  render?: { count: number; where: string | null; stale?: number; why?: string; waiting?: boolean } }

/** The text for the toast once the scan has ended. */
export function refreshSummary(r: ScanResult | null | undefined, folder: string): string {
  const where = folder ? `in ${folder.split('/').pop()}` : 'in the library'
  if (!r) return `Refreshed ${where}`
  const bits: string[] = []
  if (r.xmp_changed) bits.push(`${r.xmp_changed} with new ratings or edits`)
  if (r.new_or_changed) bits.push(`${r.new_or_changed} new or changed`)
  if (r.versions) bits.push(`${r.versions} versions updated`)
  if (r.missing) bits.push(`${r.missing} gone`)
  const rn = r.render
  if (rn?.count) bits.push(`updating ${rn.count} preview${rn.count === 1 ? '' : 's'} on ${rn.where}`)
  else if (rn?.stale) bits.push(`${rn.stale} preview${rn.stale === 1 ? '' : 's'} can't be updated: no PC or NAS can render now`)
  return bits.length ? `Refreshed ${where}: ${bits.join(', ')}` : `Nothing new ${where}`
}

