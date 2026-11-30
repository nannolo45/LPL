// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's photo page (docs/phone-photo-page.md): where "Edit in darktable" opens (this phone's darktable app
// or a PC agent), the star toggle, the swipe between photos and the one-line summaries of the folded sections.
// Pure parts are tested in tests/phonephoto.test.ts. Stored in this browser only, like the rest of the phone's UI:
// localStorage "lpl.phone.editTarget" (the chosen device) and "lpl.phone.photoSections" (which sections are open).
import type { Agent, Photo } from './api'
import { agentLabel, isPhoneAgent } from './devices.ts'
import { exifLine, fmtDay, leaf } from './fields.ts'

/** Where "Edit in darktable" opens: this phone's darktable app, or a device (agent) by id. */
export type EditTarget = { kind: 'phone' } | { kind: 'agent'; id: string }
export const PHONE_TARGET = 'phone'  // as stored
export type EditChoice = { key: string; label: string; online: boolean; phone: boolean; here: boolean }
type A = Pick<Agent, 'id' | 'name' | 'os' | 'online'> & { last_seen?: number }

/** The devices the picker lists: this phone first (only when its darktable app can be opened from here), then the
 *  PC agents (online ones first), then other phones running the darktable app. */
export function editChoices(agents: A[], phoneApp: boolean): EditChoice[] {
  const out: EditChoice[] = phoneApp ? [{ key: PHONE_TARGET, label: 'this phone', online: true, phone: true, here: true }] : []
  const pcs = agents.filter(a => !isPhoneAgent(a)), phones = agents.filter(a => isPhoneAgent(a))
  const byOnline = (l: A[]) => [...l.filter(a => a.online), ...l.filter(a => !a.online)]
  for (const a of [...byOnline(pcs), ...byOnline(phones)])
    out.push({ key: a.id, label: agentLabel(a, agents), online: a.online, phone: isPhoneAgent(a), here: false })
  return out
}

/** The device the button uses: the one chosen in the picker if it is still there; otherwise this phone when the
 *  app is available; otherwise the device used last on this browser (`lpl.editDevice`), the first online PC, any PC,
 *  any device. null when there is nothing to choose. */
export function defaultEditTarget(agents: A[], phoneApp: boolean, chosen: string | null, lastUsed: string | null): string | null {
  const ch = editChoices(agents, phoneApp)
  if (chosen && ch.some(c => c.key === chosen)) return chosen
  if (phoneApp) return PHONE_TARGET
  const last = ch.find(c => c.key === lastUsed)
  if (last) return last.key
  return (ch.find(c => !c.phone && c.online) || ch.find(c => !c.phone) || ch[0])?.key ?? null
}

/** The button's second line. */
export function editTargetLine(key: string | null, agents: A[]): string {
  if (key === PHONE_TARGET) return 'on this phone'
  const a = agents.find(x => x.id === key)
  if (!a) return 'opens when a device connects'
  return 'on ' + agentLabel(a, agents) + (a.online ? '' : ' (offline)')
}

/** The short status under the button after a tap. */
export function editStatus(key: string, agents: A[]): string {
  if (key === PHONE_TARGET) return 'Opening in the darktable app…'
  const a = agents.find(x => x.id === key)
  const name = a ? agentLabel(a, agents) : key
  return a && a.online ? `Sent to ${name}` : `Queued for ${name}`
}

/** A tap on star `n` when the photo has `current`: the same star again clears the rating (0 stars). */
export const starTap = (current: number | null, n: number): number => (current === n ? 0 : n)
/** The reject ✕: on, or off again (0 stars). */
export const rejectTap = (current: number | null): number => (current === -1 ? 0 : -1)

/** "12 of 2 366": the photo's place in the current list. */
export const positionLabel = (idx: number, total: number, fmt: (n: number) => string = String) =>
  idx < 0 ? '' : `${fmt(idx + 1)} of ${fmt(Math.max(total, idx + 1))}`

/** One line under the file name: date · camera · focal length · aperture · shutter · ISO. */
export function metaLine(p: Pick<Photo, 'taken' | 'camera' | 'focal' | 'aperture' | 'exposure' | 'iso'>): string {
  const day = p.taken ? fmtDay(p.taken) + (p.taken.length > 15 ? ' ' + p.taken.slice(11, 16) : '') : ''
  return [day, p.camera || '', exifLine(p as Photo)].filter(Boolean).join(' · ')
}

/** Swipe between photos: -1 previous, 1 next, 0 none. A horizontal move of at least 50 px that is clearly more
 *  sideways than up or down, and not too slow (a slow drag is not a swipe). */
export function swipeStep(dx: number, dy: number, ms: number): -1 | 0 | 1 {
  if (Math.abs(dx) < 50 || Math.abs(dx) < 1.5 * Math.abs(dy) || ms > 800) return 0
  return dx < 0 ? 1 : -1
}

// ------------------------------------------------------------ folded sections
export type PhotoSection = 'series' | 'tags' | 'details'
export type SectionsOpen = Record<PhotoSection, boolean>
export const SECTIONS_CLOSED: SectionsOpen = { series: false, tags: false, details: false }

export function readSections(raw: string | null): SectionsOpen {
  try {
    const o = JSON.parse(raw || '{}')
    return { series: o?.series === true, tags: o?.tags === true, details: o?.details === true }
  } catch { return { ...SECTIONS_CLOSED } }
}

/** "Grecia · 2 more", "Grecia", or "none". */
export function seriesSummary(names: string[]): string {
  if (!names.length) return 'none'
  return names.length === 1 ? names[0] : `${names[0]} · ${names.length - 1} more`
}

/** The first tags (their last part), as many as fit in about `max` characters, then "+n". "none" without tags. */
export function tagsSummary(tags: string[], max = 28): string {
  const names = [...new Set(tags.map(leaf))]
  if (!names.length) return 'none'
  let out = ''
  let k = 0
  for (; k < names.length; k++) {
    const next = out ? out + ', ' + names[k] : names[k]
    if (out && next.length > max) break
    out = next
  }
  return k < names.length ? `${out} +${names.length - k}` : out
}

/** "look: colour · 2 versions": the auto look (when checked) and the versions (when more than one). */
export function detailsSummary(o: { look?: string | null; versions?: number | null; edited?: boolean }): string {
  const parts: string[] = []
  if (o.look) parts.push('look: ' + o.look)
  if ((o.versions ?? 1) > 1) parts.push(`${o.versions} versions`)
  if (o.edited) parts.push('edited')
  return parts.join(' · ') || 'preview, versions, edits'
}

/** The auto look in words, as the Look (auto) card says it. */
export function lookWord(info: { verdict?: string | null; toned?: number | boolean | null; override?: { verdict: string; toned?: number | boolean | null } | null } | null | undefined): string | null {
  if (!info) return null
  const v = info.override ? info.override.verdict : info.verdict
  const toned = info.override ? info.override.toned : info.toned
  return v === 'bnw' ? (toned ? 'B&W, toned' : 'B&W') : v === 'colour' ? 'colour' : v === 'unsure' ? 'unsure' : null
}
