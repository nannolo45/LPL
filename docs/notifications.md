# Notification center and quicker pickup of darktable edits (18 Dec 2026)

## The bell

Desktop: top bar, beside the devices pill. Phone: in each page's header, before the devices icon.

- **Going on now**: render jobs waiting or running on a PC or the NAS, with how far they are (the device's own report)
  and why they were made ("for new edits" = the chosen device setting, "for a refresh"). An orange dot on the bell
  while anything runs.
- **Last 24 hours**: jobs that ended ("Rendered 12 previews on Desktop", or "Render ended on Desktop: 3 of 5 previews
  arrived" in red), scans that found changes ("Found 2 photos with new ratings or edits in 2024/Trip"), and edits that
  cannot get a preview because no PC or NAS can render (with why). A red number counts what is new since the bell was
  last opened (remembered per browser). **Clear** hides everything up to now on every device.
- **The bar** under the top bar has **⌄ Hide**: its jobs then stay in the bell only; a job that starts later shows
  the bar again, and the bell has "Show the progress bar again". A tick in the bell turns the bar off for good.
- Server: `GET /api/notices`, `POST /api/notices/clear`, `lpl/notices.py` (table `notices`, kept 24 h; jobs read
  from `jobs`). Web: `components/NoticeBell.tsx`, `notices.ts`.

## Edits picked up within a minute where you are working

The scan of the whole library runs every 15 minutes (`SCAN_INTERVAL`), so a rotation made in darktable reached LPL
(and so a render) only then. Now a folder is scanned on its own every minute (`scanner.hot_folders`):
- while it is open in the web app (for 10 minutes after the last look at it);
- for 30 minutes after an XMP in it changed (darktable is working there).
A folder scan takes seconds. With "Render previews of new edits on" set, the preview is then sent for rendering
2 minutes after darktable last wrote the XMP.
