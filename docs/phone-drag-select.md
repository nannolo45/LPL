# Drag to select on the phone (4 Dec 2026)

Branch `phone-drag-select`. Asked after testing: select several photos the way Android's gallery apps do.

- **Library grid on the phone** (also a folder's photos, which open in the Library; grid, justified rows, list and
  compact list): a long press on a photo selects it and multi-select starts. Without lifting the finger, dragging over
  other photos selects every photo from the first one to the one under the finger, in the order shown; dragging back
  shrinks the range (photos selected before the drag stay selected). A drag that starts on a photo that is already
  selected takes the range out of the selection instead. Near the top or bottom edge the grid scrolls by itself
  (faster closer to the edge). Lifting the finger ends the drag; multi-select stays on and a tap toggles a photo.
  A swipe without the long press still scrolls, and a second finger (pinch) ends the drag.
- **Settings › Gestures**: Library · A photo · Long press has a new choice, "Select (drag to select more)", the
  phone's default. The earlier choices stay ("Select" selects just that photo, open, full screen, nothing); a choice
  stored before is kept.
- **Not changed**: in the Strip a long press on a photo picks it up to move it (and on the board a long press then
  drag moves photos); drag-to-select there would take that gesture away, so it is left as it is. The Strip's photo
  panel and the Library on a computer keep the mouse ways (Shift-click picks a range, Ctrl-click adds).

Code: `web/src/dragselect.ts` (pure: the range, add or take out, the edge speed), used by `usePress` in
`web/src/components/PhoneLibrary.tsx`; while a drag is on, `touchmove` is cancelled so the finger does not scroll.

Tests: `cd web && npm ci && npm test` (`tests/dragselect.test.ts`, `tests/gestures.test.ts`), `npx tsc --noEmit -p .`.
