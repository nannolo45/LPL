# Phone: library header, views, tabs and layout settings (brief, 30 Nov 2026)

Owner's request: on the phone the Library header is crowded ("Libra…" truncated, a round device icon, a "3" for the open
tabs that isn't obvious, "Select", "Sort · 1" wrapping onto two lines). Move the tabs indicator to the bottom, add
photos-per-row control and a list view, refine the phone UI, and add settings to manage layouts. The owner chose
mockup direction **A**. **Phone layout only**; desktop unchanged except where shared code needs it.
Branch `phone-library-ui` from `main`. One PR (or a few small ones, in this order).

## 1. Header (Library, and the same pattern on Folders and Series)
- Left: the page title in full ("Library") with a one-line subtitle under it: photo count and the active scope
  (e.g. "2 366 photos · all folders", or the folder/series name when opened from Folders/Series). Never truncated by
  the buttons; long folder names may ellipsize in the subtitle only.
- Right, icon buttons 44 × 44 px with `aria-label`: **search** (expands the search field under the header; the field is
  no longer always visible; open automatically if a search is active), **devices** (today's devices indicator, as an
  icon with a small status dot: green all synced, amber working, red error; tap opens Devices as today), **⋮ menu**:
  Select…, Open in new tab, Devices, Settings › Layout & views.
- **Select** leaves the header: long press on a photo starts selection (as the desktop's selection model allows), or
  "Select…" in the menu. Selection keeps today's actions bar.

## 2. View toolbar (one row under the header, never wraps; owner 30 Nov: grid/list switch on the left, Sort and Filters on the right)
- **Sort** pill showing the active sort in short words ("⇅ date ↓", "⇅ date ↑ › name" for multi-level), opens today's
  Sort sheet. **Filters** pill: "⚲ Filters" when none, otherwise a short summary ("⚲ ★4+", "⚲ 3 filters"), accent
  outline when any filter is active, opens today's Filter sheet. If both don't fit, the sort label ellipsizes first.
- Right: a two-button **grid / list** switch.
- Grid: a small floating **"− n / row +"** control at the bottom right above the bottom bar (1–6 per row upright;
  sideways uses its own value, see settings), plus **pinch** on the grid to change it. Overlays (stars etc.) shrink at
  5 and hide at 6 per row.
- List: rows with thumbnail (64 px), file name, a line with date · camera · lens · aperture, a line with folder (and
  series if any), stars and colour labels at the right. Tap opens the photo as today.
- Settings may choose two more layouts as a page's default: **justified** (rows keep the photos' aspect ratios, "per row"
  is approximate) and **compact list** (40 px thumbnail, one line). The toolbar switch then toggles between the page's
  chosen grid-type layout and its chosen list-type layout.

## 3. Bottom bar and tabs
- Bottom bar: Library · Folders · Series · **tabs** (a square with the number of open tabs, label "tabs") as the fourth
  item. The "3" button leaves the header.
- Tapping it opens a **tabs overview** (full-screen layer, Back closes it): 2-column cards, each with a 3×3 mosaic of
  the tab's first photos, the tab's name and a line on what it holds (page, filters, layout); the current tab outlined;
  × on each card; "Close others"; "Done"; a "New tab" card (opens Library). Long press a card: rename, duplicate.
- Each tab keeps its page, filters, sort, layout, per-row and scroll position (extend today's `phonetabs`).

## 4. Settings › Layout & views (new section of the existing settings)
- **Per page** (Library, Folders, Series, Board): default layout (grid / justified / list / compact), per row upright
  (1–6) and sideways (1–10), group by (none, day, month, folder, series where it applies), what shows on photos (stars,
  colour labels, file name, edited mark, B&W tag). Folders: tile size instead of layouts if that fits Folders better;
  Board: only what applies.
- **Everywhere:** where open tabs show (tabs button in the bottom bar (default) / a strip of tab names above the bottom
  bar / the old header number); header compact or large title; "each tab remembers its layout" (default on); bottom bar
  items (Library, Folders, Series always; Board and Devices optional).
- Changing per-row or layout from the toolbar changes the current tab only; the ⋮ menu gets "Make this the default
  for <page>".
- Stored with the existing settings (browser storage as today for phone UI settings; say where in the PR).

## Look
Today's LPL dark theme and accent; 44 px touch targets; no new dependencies.

## Acceptance
- `cd web && npm test` green with new tests for: sort/filter summary labels, per-row clamping and per-orientation
  values, tab state round-trip (layout, per-row, scroll), settings defaults and "make default", justified row building.
- `npm run build` passes; server tests unchanged and green; Docker workflow green.
- Phone screenshots (Playwright or the existing shots setup, 390 × 844) committed under `docs/shots/` for: Library grid
  3 and 6 per row, list, compact, justified, search open, filter active, menu open, tabs overview, settings page, Folders
  and Series headers. Desktop screenshot showing no change.
- Back gesture: tabs overview and settings are layers in `back.ts`.

## As built (branch `phone-library-ui`)
- Code: `web/src/phonelayout.ts` (labels, per-row clamping, justified rows, settings defaults, "make default"; pure),
  `web/src/phonetabs.ts` (each tab's layout, per-row and scroll), `web/src/phonestate.ts` (browser storage),
  `components/PhoneLibrary.tsx` (header, toolbar, layouts, per-row control, pinch, long press),
  `components/PhoneTabs.tsx` (tabs overview, tab strip), `components/PhoneLayoutSettings.tsx` (Settings › Layout & views).
- Storage: this browser only, `localStorage["lpl.phone.layout"]` (settings) and `localStorage["lpl.phone.tabs"]`
  (per tab and page, key `<tab id>/<page>`); the desktop's tabs (`lpl.tabs`) are unchanged.
- Pages with layout settings: Library, Folders (a folder's photos opened from Folders), Series ("Photos in order").
  The board keeps its own settings under Board (not duplicated here).
- Devices dot: green idle, amber sending / stopping / waiting, red a transfer stopped, none when all devices are offline.
- Tests: `web/tests/phonelayout.test.ts`; rendered check with screenshots: `web/tests/phone-library-check.py`
  (`docs/shots/phone-library/`).

## Follow-up (owner, 30 Nov 2026): answers to the open questions
Branch `phone-layout-followup` from `main`.
1. **Devices dot when every device is offline: show it, grey** (offline is not an error). Keep green / amber / red as
   they are; grey only when no device is online and nothing is failing.
2. **Board gets layout settings** in Settings › Layout & views (phone): photo size on the board (small / medium / large
   or a slider), show file names on photos, show stars and labels, snap to grid on/off if the board has it. Each tab
   remembers its value like the other pages. Its existing Board settings move into this page (one place), with a link
   left where they were if that place is still used on the desktop.
3. **Folders gets a tile size**: tiles per row upright (1–4) and sideways (2–8) and whether the cover shows the folder's
   photo count and date range. The toolbar's − n/row + control works on the Folders page too (it changes tiles per
   row there).
Tests for each; screenshots added to `docs/shots/phone-library/`; Docker and Windows agent runs green.

## As built (branch `phone-layout-followup`)
- **Devices dot:** `devicesDot()` in `web/src/phonelayout.ts`: red a transfer stopped, amber sending / stopping /
  waiting, grey when no device is online (also with no device yet, and a transfer paused because its device went
  offline), green otherwise. Grey is `var(--muted)`.
- **Board:** Settings › Layout & views › Board (phone): photo size Small / Medium / Large (30 / 50 / 80 %) or a slider
  (20–200 %); it is the zoom a board opens at on the phone (the existing `boardZoomPhone`, saved in the library). Each
  tab keeps the zoom you choose on its board (pinch, − / +) under `lpl.phone.tabs["<tab>/board"].zoom`; until then the
  photo size applies. On the phone the zoom is no longer taken from the per-board view memory (`lpl.boardview.*`, still
  used for the position and on the desktop). File name, stars and colour labels on photos (phone only,
  `lpl.phone.layout.board`, default off; they keep their size on screen at any zoom), reading-order numbers and snap
  to grid (library settings shared with the desktop). The phone's Settings no longer has a Board section: its other
  board settings are under "More board settings" on this page. The desktop's Settings › Board is unchanged (it still
  has the opening zoom and snap), so no link was needed there.
- **Folders:** Settings › Layout & views › Folders starts with "Folder tiles": tiles per row upright 1–4 (default 2),
  sideways 2–8 (default 4), photo count and dates on the tiles (default on), in `lpl.phone.layout.folderTiles`. The
  Folders tab has the floating − n / row + control; with "each tab remembers its layout" it changes this tab only
  (`lpl.phone.tabs["<tab>/folders-tiles"]`), else the default. ⋮ › Settings on Folders opens this page.
- Tests: `web/tests/phonelayout.test.ts` (dot, tile and zoom ranges, stored settings old and new);
  `web/tests/phone-library-check.py` (rendered: grey dot, Folders 2 → 4 per row, info off, Board settings, board at
  80 % with marks, the tab's own zoom, desktop Settings › Board unchanged). Screenshots: `phone-folders-4`,
  `phone-folders-no-info`, `phone-settings-folders`, `phone-settings-board`, `phone-board-marks`,
  `desktop-settings-board` in `docs/shots/phone-library/`.
