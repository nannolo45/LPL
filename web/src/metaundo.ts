// SPDX-License-Identifier: GPL-3.0-or-later
// Undo of rating, colour labels and tags in the library: what each photo had before, put back with the same
// /api/meta call (photos that had the same values share one call). Tests: tests/metaundo.test.ts.

export interface MetaBefore { id: number; rating: number; labels: number[]; tags: string[] }
export interface MetaCall { ids: number[]; body: Record<string, unknown> }

const LABEL_IDS = [0, 1, 2, 3, 4]
const cleanTag = (t: string) => t.trim().replace(/^\|+|\|+$/g, '')  // as the server stores it

/** The calls that put `before` back after `body` was applied to those photos; [] when nothing it touched changes. */
export function undoMetaCalls(before: MetaBefore[], body: Record<string, unknown>): MetaCall[] {
  const rating = 'rating' in body
  const labels = 'toggle_label' in body || 'add_labels' in body || 'remove_labels' in body
  const attach = ((body.attach as string[]) || []).map(cleanTag).filter(Boolean), detach = (body.detach as string[]) || []
  const out = new Map<string, MetaCall>()
  for (const p of before) {
    const b: Record<string, unknown> = {}
    if (rating && p.rating !== body.rating) b.rating = p.rating
    if (labels) { b.add_labels = [...p.labels].sort(); b.remove_labels = LABEL_IDS.filter(l => !p.labels.includes(l)) }
    const det = attach.filter(t => !p.tags.includes(t)), att = detach.filter(t => p.tags.includes(t))
    if (det.length) b.detach = det
    if (att.length) b.attach = att
    if (!Object.keys(b).length) continue
    if (body.version != null) b.version = body.version
    const k = JSON.stringify(b)
    const c = out.get(k)
    if (c) c.ids.push(p.id); else out.set(k, { ids: [p.id], body: b })
  }
  return [...out.values()]
}

/** A short word for the toast: what a meta call changed. */
export function metaWhat(body: Record<string, unknown>): string {
  if ('rating' in body) return body.rating === -1 ? 'Rejected' : 'Rating changed'
  if ('toggle_label' in body || 'add_labels' in body || 'remove_labels' in body) return 'Colour label changed'
  if ('attach' in body) return 'Tag added'
  if ('detach' in body) return 'Tag removed'
  return 'Changed'
}
