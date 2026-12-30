// SPDX-License-Identifier: GPL-3.0-or-later
import type { Filters } from '../api'
import { StoreScope, useStore } from '../store'
import { EMPTY_SCOPE, SeriesScope } from '../seriesfilter'
import { FilterPanel, SortPanel } from './Left'

export const FilterIcon = () => <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 5h16l-6.5 8v6l-3-1.5V13z" /></svg>

/** The library's Sort and Filters panels, working on the open series or folder of series (docs/series-filter-sort.md). */
export function SeriesFilterPanel({ scope, onScope, strip }: { scope: SeriesScope; onScope: (p: Partial<SeriesScope>) => void; strip: boolean }) {
  const s = useStore()
  // "Show hidden" is one switch for the library and the series, as before
  const patchFilters = ({ show_hidden, ...p }: Partial<Filters>) => {
    if (show_hidden !== undefined) s.patchFilters({ show_hidden, only_hidden: false })
    onScope({ filters: { ...scope.filters, ...p } })
  }
  return (
    <StoreScope over={{
      filters: { ...scope.filters, show_hidden: s.filters.show_hidden }, patchFilters, clearFilters: () => onScope({ filters: EMPTY_SCOPE.filters }),
      sort: scope.sort, setSort: sort => onScope({ sort }), reshuffle: () => onScope({ seed: scope.seed + 1 }),
    }}>
      {strip ? <SortPanel series /> : <span className="small muted">On the board the photos stay where you put them. To sort them, switch to Strip.</span>}
      <div className="hr" />
      <FilterPanel series />
    </StoreScope>
  )
}
