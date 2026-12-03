# Gestures 10: rectangles inside frames; the server's version (3 Dec 2026)

Branch `phone-gestures-10`.

- **15a. Rectangle select inside a frame.** The first tap of a double tap picked the frame, so the second one landed
  on the picked frame's body and started moving the frame. Now the second tap of a double tap on a picked frame is the
  board's, and the empty space inside a frame has its own gestures (Settings › Gestures):
  - Inside a frame · Double tap (phone default: rectangle select; tap twice and drag, or tap twice and lift, then
    drag; also select the frame / zoom to it / new note / nothing; a computer's default stays: new note).
  - Inside a frame · Long press (phone; default: rectangle select: hold still, then drag; also select the frame /
    zoom / nothing). A moving finger still scrolls the board.
  A rectangle picks the photos and notes it touches, not the frame. Unchanged: a long press on a photo then drag moves
  it (with the other picked photos); dragging a picked frame moves it.
- **15b. Server version.** The image now has `/app/VERSION.json` (written from the `GIT_SHA` / `BUILD_DATE` build
  args) and `/api/status` reads it first (`build_info`). The environment variables are only the fallback: a NAS
  app recreating the container from a newer image can keep the first container's environment, so the old
  `LPL_GIT_SHA` stayed. (Containers still carrying that old variable now show the file's value.)

Tests: `npm test` (`tests/gestures.test.ts`), server `tests/test_build_info.py`; scratch run: a double tap + drag and a
long press + drag inside a frame each picked its photos.
