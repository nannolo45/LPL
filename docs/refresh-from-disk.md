# Refresh from disk (18 Dec 2026)

Ratings, labels, tags and edits written to an XMP outside LPL (darktable on a PC, another app) used to show only
after the next automatic scan (`SCAN_INTERVAL`, 15 minutes by default). Refresh reads them now.

- Desktop: the round-arrow button at the right of the search box (grid, list, folders, timeline). Phone: Library ›
  ⋯ › "Refresh from disk" ("Refresh this folder from disk" when a folder is open).
- With a folder open only that folder and its subfolders are looked at (seconds, also on a big NAS library);
  otherwise the whole library, with the same quick scan as before (only changed XMP files are read).
- The grid reloads when the scan ends, and a toast says what was found ("3 with new ratings or edits").
- Server: `POST /api/scan {"folder": "2024/Trip"}`; answers `busy: true` when a scan is already running (that
  scan's end is then waited for). `status.scan.last_result` = folder, ended, seconds, photos, new_or_changed,
  xmp_changed, versions, missing. A folder scan marks missing only photos inside that folder, and does not change
  `last_scan` / `last_seconds` (those stay the whole library's).
- Code: `server/lpl/scanner.py` `scan(folder=)`, `web/src/refresh.ts`, `refreshtext.ts`,
  `components/RefreshButton.tsx`. Tests: `server/tests/test_folder_rescan.py`, `web/tests/refresh.test.ts`.
