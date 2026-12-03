# Strip and board on the phone, round 6: fixes (3 Dec 2026)

Branch `phone-strip-6`.

- **11a. Tapping a frame selects it again.** A tap (or a click) where there is no photo or note picks the innermost
  frame under it; only a tap on the empty board leaves nothing picked (`tapAt` in `Board.tsx`; phone and desktop).
  The name bar still picks it as before.
- **11b. Photos "appearing" in a frame moved to the top of the strip.** In a series with frames of frames, the move
  made room by shifting the loose photos below down, and some landed where the moved frame still was (a new frame sits
  at the bottom), so they went along with it. Now the moved frame is first taken out of the way with exactly its own
  photos, then room is made, then it is put in place (`_move_before`). Server tests: a new frame moved to the top
  (flat and nested series) keeps every lane's photos and no frames overlap; same for a new frame made first.
- **11c. New frame at the top.** No more "+ New frame" buttons at the bottom of the strip or of a heading of frames.
  "+ Add › New frame" names it at the top of the strip and it goes first on the board (top-left, the rest moving
  down); a heading's ⋯ › "New frame here" names it under the heading and it goes first in that frame. "Drop here for
  a new frame" still shows while photos are lifted (that frame goes below the others).
