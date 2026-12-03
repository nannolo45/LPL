# Phone fixes 7: hidden photos and photos with no number (3 Dec 2026)

Branch `phone-fixes-7`. Owner's report: DSCF4604.RAF "disappeared" from the Grecia strip; its photo page said
"Grecia — not in the order".

- **12a. Why a photo shows "not in the order".** That text was shown whenever the photo had no number, and a photo has
  none in two cases: it is hidden (numbers count the photos shown; the Strip leaves hidden photos out unless "show
  hidden" is on), or it lies in a "maybe" frame (no place in the order). The frame moves, nesting and frame deletes of
  rounds 4–6 re-read the order from the board (`sync_series`): photos outside every frame are placed at the end (the
  "Outside the frames" lane), so they do not drop a photo out of the order; the server tests of those rounds check that
  every lane keeps its photos. Most likely the photo was hidden (the Strip showed "show N hidden"). The photo page now
  says which: "hidden: not numbered" with **Unhide**, or "not in the order" with **Place in Grecia** (`POST
  /api/series/{sid}/place`: at the end, outside every frame on a linked board; in a folder at the end of its lane).
  `GET /api/photos/{id}` series entries carry `in_order` and `hidden`.
- **12b. Hide / Unhide on the phone**: in the selection bar (Rate & tag · Hide · Tray · darktable, one row that
  scrolls sideways) and in the photo page's ⋮ (Unhide for a hidden photo). Undo as for the library (toast).
- **12c. Hidden photos say so**: a "hidden" badge on phone tiles, list rows and the photo page's name (the desktop grid
  already had one).
