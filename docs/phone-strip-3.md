# Strip on the phone, round 3 (3 Dec 2026)

Branch `phone-strip-3`. Owner's report from a series folder ("Grecia") in Strip mode.

- **9a. "Add photos" closes from its header**: a × in the header (on the phone the header stays on top while the
  dialog scrolls), Back and Esc close it too. The "Update previews" sheet now also closes with Back. Other phone
  sheets and dialogs already had Back (`useBackLayer`) or a Cancel/Done.
- **9b. New strip near the top**: on the phone, in a folder, "+ Add" is a small menu: Photos… / New strip / New
  folder. "New strip" names one in place at the end of the strip (scrolled into view); on the Board it asks for the name.
  The row still fits at 360 px.
- **9c. A strip dropped on another strip** (its header's middle; the header's top quarter and the rest of the strip
  still reorder) goes into a folder with it, like apps on a phone's home screen: an empty strip turns into a folder
  of the same name and colour holding the dragged one (the empty series goes); a strip with photos goes into a new
  folder named after it, with the dragged one. A folder row can be dragged onto a strip too. Folder names are unique,
  so when the name is taken (e.g. the open folder's own) the new one is "<name> 2". Server:
  `POST /api/series-folders/{fid}/strip/nest {drag: "s<id>"|"f<id>", onto: <series id>}`, which keeps a snapshot first
  and answers its token: one step of the strip's Undo (the folder made goes, a deleted empty series comes back).

Tests: `npm test`, server `tests/test_series_folders.py::test_strip_nest`; scratch rendered run at 360 px with touch drags.
