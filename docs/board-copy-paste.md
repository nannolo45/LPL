# Copy, cut and paste a frame (board)

Tom wanted to copy a whole frame with all its photos and paste it somewhere else, and to cut one too, on the
desktop and on the phone (20 Dec 2026).

- Pick a frame (its name bar): the frame bar has **Copy** and **Cut** (desktop keys Ctrl+C / Ctrl+X, changeable in
  Shortcuts). The clipboard is kept in the browser (localStorage `lpl.boardclip`, `web/src/boardclip.ts`), so it
  survives switching boards, tabs and reloads.
- While something is on the clipboard the board toolbar shows a paste button (and × to empty it); Ctrl+V on desktop.
  The frame lands in the middle of the view; if that spot is taken it goes below everything. The view then goes to it.
- The paste is one server call, `POST /api/board/paste` (`server/lpl/series.py`, `board_paste`): the frame, the frames
  inside it and the photos whose centre lies in it, laid out the same way, with their colours, borders and pinned versions.
  The usual board rules apply on the target: on a linked folder board each new frame becomes a series (a frame holding
  frames a subfolder); series names are unique, so a copy of a series gets “Name 2”.
- Cut: once pasted it leaves the board it came from: off a series' board the photos leave that series; on a linked folder
  board the series that frame was is deleted (and a group frame's subfolder dissolved), and the new series takes back its name.
  Cutting and pasting on the same board moves the frame there.
- A photo can be on a board only once, so a copy can't be pasted on the board it came from (refused with a message).
- Board undo can't take a paste back (it reaches another board): the undo history of that board is cleared after a paste.
- Notes and arrows inside the frame are not copied.
