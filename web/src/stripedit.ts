// SPDX-License-Identifier: GPL-3.0-or-later
// "Edit in darktable" from a strip, a subfolder or a frame of the Strip (docs/strip-edit-nest.md): which photos, in strip
// order, and the full nested name that goes with them to darktable ("Grecia/Atene/02"): the hand-off link's `title`
// (the phone app's collection and filmstrip title) and the edit job's payload `title` (the PC agent's message). The same
// path, with "|" for "/", is the series tag LPL writes in the XMP (`series|Grecia|Atene|02`, server/lpl/series.py tag_of),
// which darktable's collections module shows as a tag tree.
import type { SeriesFolder, SeriesInfo, Target } from './api'
import { folderPath } from './seriesnav.ts'

/** The parts joined by "/", empty parts left out ("Grecia/Atene/02"). */
export function nestJoin(parts: (string | null | undefined)[]): string {
  return parts.map(p => (p || '').trim()).filter(Boolean).join('/')
}

/** A series' parts: its folders from the top level down, then its own name. [] if unknown. */
export function seriesParts(series: SeriesInfo[], folders: SeriesFolder[], id: number | null | undefined): string[] {
  const x = series.find(y => y.id === id)
  return x ? [...folderPath(folders, x.folder_id), x.name] : []
}

/** A series' or a folder's full nested name ("Grecia/Atene/02", "Grecia/Atene"); "" if unknown. */
export function nestedName(t: Target | null | undefined, series: SeriesInfo[], folders: SeriesFolder[]): string {
  if (!t) return ''
  return nestJoin(t.kind === 'folder' ? folderPath(folders, t.id) : seriesParts(series, folders, t.id))
}

/** Where photos sent from the open series or folder are filed: the folder of the series they are in. sids: the series each
 *  photo is in, on a folder's board or strip; photos of several series: the names those share. */
export function placeOfPhotos(sids: (number | null | undefined)[], target: Target | null, series: SeriesInfo[], folders: SeriesFolder[]): string {
  const here = nestedName(target, series, folders)
  if (target?.kind !== 'folder') return here
  const places = [...new Set(sids)].map(id => seriesParts(series, folders, id)).filter(p => p.length)
  const common: string[] = []
  for (let i = 0; places.length && i < places[0].length && places.every(p => p[i] === places[0][i]); i++) common.push(places[0][i])
  return nestJoin(common) || here
}

/** Does this place lie in LPL's series (and not in the library's folders)? Told to the PC agent as `in_series`: a photo
 *  sent from a series always gets its place in the series' folder, also when it is on the PC already. */
export function inSeries(place: unknown, series: SeriesInfo[], folders: SeriesFolder[]): boolean {
  const top = Array.isArray(place) ? place[0] : undefined
  const same = (name: string) => placeNames(name)[0] === top
  return top != null && (series.some(x => x.folder_id == null && same(x.name)) || folders.some(f => f.parent_id == null && same(f.name)))
}

/** The open board or strip says where photos sent from it are filed, for the buttons outside it (the inspector, the E key). */
type PlaceOf = (ids: number[]) => string
let openPlace: PlaceOf | null = null
export function setOpenPlace(f: PlaceOf): () => void { openPlace = f; return () => { if (openPlace === f) openPlace = null } }
export const openPlaceOf = (ids: number[]): string | null => openPlace?.(ids) || null

/** One row of a strip's tree, top to bottom (StripData.tree for a folder, .ftree for a series with nested frames). */
export type TreeRow = { depth: number; folder?: number; series?: number; frame?: number; lane?: string }
const isHeading = (r: TreeRow) => r.folder != null || r.frame != null

/** The rows inside the heading at index i (everything deeper, up to the next row at its depth or above). */
export function underHeading(rows: TreeRow[], i: number): TreeRow[] {
  const d = rows[i]?.depth ?? 0
  const out: TreeRow[] = []
  for (let k = i + 1; k < rows.length && rows[k].depth > d; k++) out.push(rows[k])
  return out
}

/** The headings that hold row i, outermost first (frames that hold frames). */
export function headingsAbove(rows: TreeRow[], i: number): TreeRow[] {
  const out: TreeRow[] = []
  let d = rows[i]?.depth ?? 0
  for (let k = i - 1; k >= 0 && d > 0; k--) if (isHeading(rows[k]) && rows[k].depth < d) { out.unshift(rows[k]); d = rows[k].depth }
  return out
}

/** The photo ids of these lanes, one after the other, each in its order; a photo only once. */
export function idsOfLanes(keys: string[], shownOf: Map<string, { id: number }[]>): number[] {
  const seen = new Set<number>()
  const out: number[] = []
  for (const k of keys) for (const p of shownOf.get(k) || []) if (!seen.has(p.id)) { seen.add(p.id); out.push(p.id) }
  return out
}

/** What the device picker sends: job ids = link ids = the photos, the first one opened first; `series` only for a
 *  whole series (the app may fetch its order), the nested name as `title`. null when there is nothing to send. */
export function stripHandoff(ids: number[], title: string, series: number | null = null):
  { ids: number[]; start: number; series: number | null; title: string | null } | null {
  return ids.length ? { ids, start: ids[0], series, title: title || null } : null
}

/** An edit job's payload: the photos, the version to open first, and the nested name ("Grecia/Atene/02"; an older
 *  agent ignores it). */
export function editPayload(ids: number[], version?: number | null, title?: string | null, place?: string | null): Record<string, unknown> {
  const p: Record<string, unknown> = { ids }
  if (version != null) p.version = version
  if (title) p.title = title
  // R21: where the photos were sent from, as a list of names (the app files them under it; an older server or app ignores it).
  // `place` (a nested name) wins over the title: a tag list has a title but no place (P9e)
  const names = placeNames(place === undefined ? title : place)
  if (names.length) p.place = names
  return p
}

/** R21: the names of a nested place ("Grecia/Atene/Bnw/02" -> [Grecia, Atene, Bnw, 02]); [] for none. */
export function placeNames(nested: string | null | undefined): string[] {
  return (nested || '').split('/').map(x => x.trim()).filter(Boolean)
}
