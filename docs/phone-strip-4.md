# Strip on the phone, round 4: a series' own frames; build version (3 Dec 2026)

Branch `phone-strip-4`. The owner's "Grecia" is a single series with a linked board whose frames are its lanes
("Luoghi" and "Bianco e Nero" are frames holding frames). Round 3 only covered series folders; this does the same
for frames.

- **+ New frame** at the end of the strip and at the end of each open frame of frames ("+ New frame in Luoghi"), and
  in the phone's "+ Add" menu (Photos… / New frame); named in place. While photos are lifted, "Drop here for a new
  frame": the new frame gets them (taken out of their frames). On the board it goes below everything, or inside the
  frame of frames it was named in (which grows round it).
- **A frame dropped on another frame's header** (its middle; the top quarter still reorders), or on a heading of
  frames, goes inside that frame on the board with its photos, notes and inner frames; the target grows to hold it
  and what lies below moves down. Lanes light up ("Into this frame").
- **Open as board** in a frame lane's ⋯: the board, zoomed to that frame (and the frame picked).
- Server: `POST /api/series/{sid}/strip/frames` (`op` "new": label, into, ids; "nest": frame, into, null = out,
  below everything). It keeps a snapshot first (now with the series' notes) and answers its token: one step of the
  strip's Undo.
- **Tip** on the phone: one short line ("Hold to drag · double-tap: full screen") with ×, remembered on the device.
- **Version**: the Docker workflow passes `GIT_SHA` and `BUILD_DATE` as build args; the web bundle bakes them in
  (`vite.config.ts`, `src/version.ts`) and `/api/status` answers `build: {sha, date}`. Shown at the bottom of
  Settings and of the phone's ⋮ menu: "LPL 8f8aab3 · 3 Dec 15:15"; page and server both when they differ; "dev" when
  built by hand.

Tests: `npm test` (`tests/version.test.ts`), server `test_strip_frames_new_and_nest`; scratch rendered run at 360 px.
