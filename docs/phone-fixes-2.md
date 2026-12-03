# Phone fixes 2 (3 Dec 2026)

Branch `phone-fixes-2`. Owner's requests after more use on the phone; agreed decisions, no open questions.

1. **Undo / Redo on the phone.** Board: an Undo / Redo pair by the zoom pill (`components/UndoBar.tsx`, `.bundo`), the
   board's own history; the desktop keeps them in the tool bar. Strip: Undo / Redo of reorder, moves between lanes,
   taking out and lane moves. The server keeps a snapshot before each edit (`POST …/snapshot`, the same snapshot as
   the undo of "Take the order from the board"; a series in a folder is kept with its top-level folder) and
   `POST /api/snapshots/restore` puts one back and answers a snapshot for Redo; series made in between are kept.
   Ctrl+Z / Ctrl+Y in the strip too. Library and Folders: rating, colour labels, tags and hide can be undone
   (`src/metaundo.ts` works out the calls that put the old values back); the toast has Undo, the phone shows the
   Undo / Redo pair while there is history, and Ctrl+Z / Ctrl+Y work in the grid and list on the desktop.
2. **Frames: big handles.** A picked frame gets handles on its 4 corners and 4 sides, 40 px on screen at any zoom
   (`--bz` = 1 / zoom is now always set); any of them resizes (`resizeRect` in `src/boardgeom.ts`). On the phone the
   picked frame also moves by dragging its body. "Fit to photos" in the frame bar puts the frame round its photos,
   notes and inner frames (one undo step).
3. **Zoom out to 5%** (buttons, pinch, wheel, Fit everything). Below 20% the steps are × 1.25. The phone's remembered
   board zoom per tab accepts 5% (`BOARD_ZOOM`).
4. **Folders search**: a search button in the phone's Folders header; folders by name (any case), in this folder and
   all below it (a hit deeper down says where it is). The desktop Folders bar has a "Find a folder" box.
5. **The open tab's name** first on the line under the page title (Library, Folders, Series, Devices):
   `TAB All photos · 42 photos · all folders`, the tab's name at most half the line, one line always.
6. **Folder mosaic**: the tabs overview's 3-column `.mosaic` rule also hit the folder tiles (3 + 1 covers). Each is
   its own now; a folder tile fills its preview with 4 (2 × 2), 3 (1 big + 2), 2 or 1 cover.
7. **Strip selection on the phone**: a series' strip opens with nothing picked; the selection is one slim row (× and
   count, then buttons that scroll sideways, 48 px); × clears it, as does a tap on empty space or on the picked photo;
   a drop clears it; one "Edit in darktable" with the device picker (no separate "Edit on this phone").

Checks: `npm test` (`tests/boardgeom.test.ts`, `tests/metaundo.test.ts`), server `tests/test_series_folders.py`
(strip snapshots), rendered `web/tests/phone-fixes-2-check.py`.
