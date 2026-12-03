# Strip on the phone, round 2 (3 Dec 2026)

Branch `phone-strip-2`. Owner's report on a folder's Strip.

- **8a. Nesting by drag.** A lane dragged by its handle onto a folder heading goes into that folder, at its end
  (the heading lights up while the lane is over it; all of the heading but its top fifth counts, the top fifth is
  "in front of it"); a folded folder takes it at its end too. Dropping a lane in front of a row of the open folder,
  or under everything, takes it out of its subfolder. Same server move as before (`seriesMove`).
- **8b. New strip, easily.** "+ New strip in …" at the end of the list and at the end of each open subfolder (and
  "New strip here" in a folder heading's ⋯), named in place (an inline field, "New strip" proposed). While photos
  are lifted (from a lane, the tray or the photo panel) the end one becomes "Drop here for a new strip", kept in view
  at the bottom; dropping there names a new strip in place and makes it with those photos (taken out of their series
  in this folder). One step of the strip's Undo.
- **8c. Open as board** in a lane's ⋯ (that series) and a folder heading's ⋯ (that folder): opens it with its
  Board showing.

Rendered: drags with CDP touch events in a scratch run (lane into Luoghi, out to the top, new strip by tap and by drop,
Open as board). `web/tests/strip-touch-check.py`'s selection-bar step follows the slim bar of phone-fixes-2.
