# Date filter (30 Dec 2026)

Filters › **Date taken** (desktop panel and the phone's Filters sheet) picks photos by capture date.

- Years come first. A picked year shows its months, a picked month its days; only dates that have photos are listed,
  and the tooltip gives the count.
- Going down narrows: December picked under 2026 shows December only (2026 is then dashed). Dropping the last month
  or day goes back to the whole year or month. Several years, months and days can be picked together; any matches.
- "no date" is there when some photos have no capture time. A month opened from the Timeline shows as picked too.
- Counts are for the whole library, like the other filters' counts, whatever else is filtered.
- Filter field `dates`: `["2025", "2026-12", "2026-12-30", "none"]` (`server/lpl/query.py`); `/api/facets` has
  `dates`, photos per day. The picking rules are in `web/src/dates.ts`.
- Tests: `server/tests/test_date_filter.py`, `web/tests/dates.test.ts`.
