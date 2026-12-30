# Filters and sort in a series (30 Dec 2026)

The library's Filters and Sort by panels also work on an open series or folder of series. Desktop: **Filters** at the
top of the left side (next to Series and Photos). Phone: the funnel button in the series' toolbar.

- Only the view changes: the order of the series, its frames and the places on its board stay as they are.
- **Strip**: photos that don't match are left out and each lane says "3 of 12"; numbers stay the series' own. A sort
  orders each lane; while sorted, a photo can't be dropped at a place in its own lane, and goes last in another one.
- **Board**: photos that don't match are faded in place and can't be picked, so frames never lose photos you don't
  see. Sort does not apply there (the places are yours).
- Photos the filters leave out are also taken out of the selection. A photo rated under a filter stays until the
  filters or the set of photos change, as in the library.
- Chips in the header say what is on, and clear it. Each tab keeps the filters and sort per series until the page is
  reloaded; they are apart from the library's own ("Show hidden" is shared).
- Code: `web/src/seriesfilter.ts`, `components/SeriesFilter.tsx`. The matches come from `POST /api/photos/ids`.
