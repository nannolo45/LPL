# Strip and board on the phone, round 5: frames of frames (3 Dec 2026)

Branch `phone-strip-5`. A linked single series whose frames hold frames ("Grecia" with "Luoghi").

- **Board, tap on the empty board** (one finger, no move): nothing stays picked (frame, photos, notes).
- **Frame bar**: Delete, Rename, Fit to photos, Go to first, the colours and borders after (the bar scrolls sideways on
  the phone).
- **Strip, Delete frame** in a frame lane's ⋯ and in a heading of frames' ⋯ (asks; the photos stay in the series and on
  the board, the frames inside a deleted holder stay). One Undo step.
- **Headings of frames can be dragged** (⋮⋮ handle, like lanes) and have a ⋯: Open as board, New frame here, Rename,
  Delete frame.
- **In and out of frames in the strip**: in a series with frames of frames, a lane or heading dropped between rows goes
  in front of that row, at its level: the orange line starts where that row starts (indented: inside its holder; full
  width: the top level). On the board the frame (with its photos, notes, inner frames) goes to that row's frame's
  place; its holder grows and what follows moves down; at the top level loose photos and notes below move down too.
  On a header's middle: inside that frame (as before). Server: `POST /api/series/{sid}/strip/frames` ops "move"
  (frame, before) and "delete" (frame).
- **Board drag into a frame**: a frame dropped with its middle inside a bigger frame makes that frame grow round it, so
  the strip shows it inside; dragged outside a frame's rectangle it is outside it.
- **No empty lane under a holder** without photos of its own (the "Grecia 0" inside the group "Grecia" after nesting
  into an empty frame): the holder is the heading, nothing more.

Tests: `npm test`, server `test_strip_frames_move_and_delete`; scratch rendered run at 360 px with touch drags.
