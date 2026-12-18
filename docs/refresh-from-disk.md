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

## Rotations and frames made in darktable (18 Dec 2026, later)

A rotation or a frame changes the picture, so the preview has to be rendered again with darktable. That happened
only for edits a PC synced itself (bridge on leaving darkroom, working set), or on the NAS when no PC was online.
An edit darktable wrote straight to the NAS share (a rotation in lighttable, a style or pasted history with a
frame) stayed on the old preview while a PC was online.

- Refresh now also queues a render for the edits whose preview is out of date (`POST /api/scan {"previews": true}`):
  in the open folder or the whole library, edits of the last 7 days, at most 200, none already waiting in a render
  job; on the NAS when its worker can render, else on the first PC that can. The toast says "updating N previews on
  NAS" (or that nobody can render now). `last_result.render = {count, where, stale?, why?, waiting?}`.
- NAS setting "Previews after a sync: When no PC is online": with a PC online, an edit still out of date 15 minutes
  after its XMP changed (`AUTO_RENDER_PC_GRACE`) is rendered on the NAS anyway.

## A chosen device renders new edits (18 Dec 2026, later)

Settings › Devices & library › **Render previews of new edits on**: Off, the NAS (when its worker can render) or a
PC that announced rendering. Whenever that device is online, LPL (`server/lpl/autorender.py`, every 30 s) sends it
the edits whose preview is out of date, 2 minutes after their XMP last changed, 200 per job, one job at a time;
edits made while it was offline are sent when it is back. Only edits from when the device was chosen (`since`), not
the old backlog (Refresh or "preview not updated" › Update previews handle that). `GET/PUT /api/previews/auto
{device}`. Photos already in a waiting render job are never queued twice (also by the NAS's own auto render).
