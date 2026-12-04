# Gestures (3 Dec 2026)

Branch `phone-gestures-9`.

- **14a. Board on the phone: a double tap on the empty board selects by rectangle.** Tap twice and keep the finger
  down: dragging draws the rectangle (photos and notes in it are picked). Tap twice and lift: the next drag draws
  it (a toast says so). A note comes from the toolbar's note tool (or set the double tap back to "New note"). A
  double-click on a computer still makes a note.
- **14b. Settings › Gestures** (phone and desktop): per view, what a tap, a double tap and a long press do, with only
  the choices that make sense there; "Reset to defaults". One map, `src/gestures.ts` (`GESTURES`, `gesture(key)`), read
  by the board, the strip, the library and the folders; kept per device (`lpl.gestures`). The defaults are what they
  did before, but for 14a.
  - Board: empty board tap (deselect / nothing / fit) and double tap (rectangle / note / fit / nothing); a photo's double
    tap (open as Settings › Board says / full screen / darktable / add to the selection / nothing); a tap inside a
    frame (select it / zoom to it / deselect / nothing); a double tap on a frame's name (rename / zoom / nothing).
  - Strip (phone): a photo's tap (select / full screen / nothing) and double tap (full screen / darktable / nothing).
  - Library (phone): a photo's tap (open the photo page / select / full screen) and long press (select / open / full
    screen / nothing). Since 4 Dec also "Select (drag to select more)", the new phone default: docs/phone-drag-select.md.
  - Folders (phone): a folder's tap (open / select).
  - Not configurable (yet): long presses that pick things up to drag (board, strip), a lane header's taps.

Tests: `npm test` (`tests/gestures.test.ts`), `npm run build`; scratch run (double tap and drag picks 4 photos).
