# R21: where a photo was sent from (brief P9d of darktable-android)

The darktable app lists the photos it gets from LightPhotoLibrary under the place they were sent from, not under the
NAS folder or a number:

- sent from a library folder: the folder's path (`2026/2026-11-28_Safelight`): folder tree 2026 > 2026-11-28_Safelight,
  film roll `2026-11-28_Safelight`;
- sent from a series: the series path down to the frame or strip sent (`Grecia / Athens / Bnw / 02`): folder tree
  Grecia > Athens > Bnw > 02, film roll `02`.

## Contract (opt-in by caps, like R17/R18)
- Web UI: every "Edit in darktable" / "Edit on this phone" (folder, series, strip or frame, board selection, phone tray,
  photo page) sends the place: `POST /api/jobs` payload `"place": ["Grecia","Athens","Bnw","02"]` (next to the existing
  `title`, the same names joined by `/`), and the R1 link gets `place=<names joined by "/">`. When a button names no place
  the web UI uses the one it is opened in (series, series folder or library folder filter).
- Server: `place` is cleaned (each name a safe file name: `\ / : * ? " < > |` and control characters become `_`, empty, `.`
  and `..` dropped, 80 characters, 12 names) and stored with the job (`server/lpl/sendplace.py`). It is handed out only to
  an agent whose heartbeat `caps` contain `place`; `server_caps` lists `place`. An older app gets the job unchanged.
- App: announces `place`; a photo's latest send decides its place (a photo sent again from another place moves there).
  Without a place (older server, a send that named none) the app uses the NAS folder from `relpath` of `/checkout`.

## P9e fixes
- The server decides whether a job keeps its `place` from the caps of the heartbeat that takes it (they used to be read from the
  row stored by the heartbeat before, so a phone announcing `place` for the first time got that job without it).
- Every send path names its place: a device chosen in the sheet or picker (phone tray, photo page, Versions) and "Edit on this
  phone" fall back to where the list is (series / series folder / library folder), as the desktop button already did; a tag list
  has a title but no place (`place: null`); the Board's phone link no longer sends the bare series name.

## P9g
- End-to-end check `web/tests/place-e2e-check.py` (real server, built web UI in headless Chrome at phone and desktop size,
  a fake phone heartbeating with the app's caps): every send path hands the phone the place; log and captured jobs in
  `docs/experiments/p9g-place-e2e.*`.
- A strip's selection bar sends the place of the strip its photos are in (the names they share when they come from several
  strips), not the folder or series the Strip view was opened from.
- The place was lost in the app (darktable-android P9g): its own hand-off after a job had copied the photos noted an empty
  place, which dropped the job's place.

## Every series a photo is in (2 Jan 2027)
Owner: photos edited in darktable on the phone did not land in their own series folder. The single place of the last send was
not enough: a photo in two series moved to the last one sent, a series folder sent as a whole put all its photos in that
folder instead of their own series, and a photo sent from a library folder never showed in its series.
- Server: `GET /api/photos/{id}/checkout?agent=…` also answers `"series_places": [["Grecia","Athens","Bnw","02"], …]`, the
  series the photo is in now (names cleaned as `place`), and `POST /api/photos/series-places {"ids":[…]}` answers the same for
  photos the phone holds already: `{"places": {"12": [[…], …]}}` (at most 2000 ids).
- App: shows the photo in the folder of each of those series, and in the place it was sent from when that is somewhere else.
  One file on the phone, so an edit is the same in every folder. Asked again when the app opens, comes back to the screen or
  gets a job, so a photo added to a series, or a renamed series, follows. An older server: the last send's place, as before.
- Web: the board's "Edit on this phone" names the series the selected photos are in, not the folder whose board it is.
