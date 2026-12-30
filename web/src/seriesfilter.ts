// SPDX-License-Identifier: GPL-3.0-or-later
// Filters and sort in the Series view (docs/series-filter-sort.md). They only change what is shown: the order of
// the series and the places on its board stay as they are. Each tab keeps them per series, until the page is reloaded.
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type Filters, type SortLevel, type Target } from './api.ts'

const COPY = 1000000000   // a photo in a series more than once: id + k * COPY (server/lpl/db.py)
export const photoId = (id: number) => id % COPY

export const SERIES_SORT: SortLevel[] = [{ f: 'custom', d: 'asc' }]
export interface SeriesScope { filters: Filters; sort: SortLevel[]; seed: number }
export const EMPTY_SCOPE: SeriesScope = { filters: { ratings: [], labels: [], label_mode: 'or', lenses: [], cameras: [], formats: [], dates: [], look: [] }, sort: SERIES_SORT, seed: 1 }

/** Not the series' own order: photos can't be put in a place by dragging. */
export const isSorted = (sort: SortLevel[]) => !!sort.length && !(sort[0].f === 'custom' && sort[0].d === 'asc')
/** Only what picks photos: modes and empty choices left out. */
export function cleanFilters(f: Filters): Filters {
  const out: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(f)) {
    if (!v || (Array.isArray(v) && !v.length) || ['label_mode', 'tag_mode', 'subfolders', 'show_hidden'].includes(k)) continue
    out[k] = v
  }
  if (out.labels && f.label_mode === 'and') out.label_mode = 'and'
  return out as Filters
}
export const isFiltered = (f: Filters) => Object.keys(cleanFilters(f)).length > 0

/** The photos that match, and their place in the asked sort. */
export type Match = Map<number, number>
export const matches = (m: Match | null, id: number) => !m || m.has(photoId(id))
/** What a lane shows: the matching photos (`filtered`), in the asked sort (`sorted`) or in their own order. */
export function arrange<T extends { id: number }>(photos: T[], m: Match | null, filtered: boolean, sorted: boolean): T[] {
  if (!m) return photos
  const out = filtered ? photos.filter(p => m.has(photoId(p.id))) : photos.slice()
  const at = (p: T) => m.get(photoId(p.id)) ?? Infinity   // only sorted: photos the server doesn't list (missing files) go last
  return sorted ? out.sort((a, b) => (at(a) === at(b) ? 0 : at(a) - at(b))) : out
}

const kept = new Map<string, SeriesScope>()
/** The filters and sort of what is open (`key`: the tab and the series or folder). */
export function useSeriesScope(key: string): [SeriesScope, (p: Partial<SeriesScope>) => void] {
  const [, draw] = useState(0)
  const set = (p: Partial<SeriesScope>) => { kept.set(key, { ...(kept.get(key) || EMPTY_SCOPE), ...p }); draw(n => n + 1) }
  return [kept.get(key) || EMPTY_SCOPE, set]
}

/** Asks the server which of `ids` match and in what order; null: no filter and no sort, everything as it is.
 *  Asked again when the filters, the sort or the set of photos change (not when a photo is rated, as in the library). */
export function useMatch(scope: SeriesScope | undefined, target: Target, ids: number[], sorting: boolean, onError: (m: string) => void): Match | null {
  const f = scope ? cleanFilters(scope.filters) : {}
  const sorted = sorting && !!scope && isSorted(scope.sort)
  const on = isFiltered(f) || sorted
  const idKey = useMemo(() => (on ? Array.from(new Set(ids.map(photoId))).sort((a, b) => a - b).join(',') : ''), [on, ids])
  const key = on && idKey ? JSON.stringify([f, sorted ? scope!.sort : [], sorted ? scope!.seed : 1, target.kind, target.id]) : ''
  const [got, setGot] = useState<Match | null>(null)
  const req = useRef(0)
  useEffect(() => {
    const id = ++req.current
    if (!key) { setGot(null); return }
    // the series is given for its own order (a level of the sort); a board can also hold photos of no series: by id
    const scopeF: Filters = sorted ? (target.kind === 'folder' ? { series_folder: target.id } : { series: target.id }) : { ids: idKey.split(',').map(Number) }
    api.ids(sorted ? scope!.sort : [], { ...f, ...scopeF, show_hidden: true }, scope!.seed)
      .then(r => { if (id === req.current) setGot(new Map(r.ids.map((x, i) => [x, i]))) })
      .catch(e => { if (id === req.current) onError(e.message) })
  }, [key, idKey])
  return key ? got : null
}
