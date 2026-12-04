# Strip on the phone: one toolbar row, "Edit in darktable" per strip, the nested name (branch `strip-edit-nest`)

Owner's report (phone, main d209087, Strip of the series folder "Grecia" holding the subfolder "Atene" with 01, 02, 03):
the Strip header was three crowded rows with a truncated "Board lin…" toggle and "361 photos" wrapping; frame rows
had a pencil, link and grid button each. He also wanted "Edit in darktable" in every strip/frame ⋯ menu, sending the
full nested name ("Grecia/Atene/02").

Screenshots (360 x 800, `python web/tests/phone-ui-shots.py <python> docs/shots/strip-edit-nest before|after strip`):
`docs/shots/strip-edit-nest/13-strip-folder-{before,after}.png` (header and frame rows),
`13b-strip-frame-menu-*` (the ⋯ of the strip "02"), `13c-strip-head-menu-*` (the header's ⋯).

## 1. Phone header and rows (desktop unchanged)
- One toolbar row, phone UI scale (44 controls, 13 px caption): Board | Strip as icons (names kept for screen
  readers), the photo count as a caption, find, Add as a 44 "+" (accent), ⋯.
- Moved into the header's ⋯, first: "Unlink the board (now linked to …)" / "Link the board again…" (same action as the
  old switch; a series inside a folder shows "Order follows <folder>'s board", disabled) and "Show N hidden photos" /
  "Hide the N hidden photos". The "numbers are the order in each series" caption is gone on the phone.
- Frame rows: drag handle, colour, name, count, one ⋯. Rename is in ⋯ (a tap on the name still renames); "Show on
  the board" and "Show as a grid" / "Back to the strips" moved into ⋯. Subfolder and frame-group headings lose the
  pencil on the phone the same way. "+ N here" (tray) stays inline.

## 2. "Edit in darktable" in every strip / subfolder / frame ⋯
First item of the ⋯ of a strip (series lane), a frame lane of a single series, a subfolder heading ("Atene": every
strip in it, in strip order) and a frame holding frames. It sends exactly those photos as shown (hidden ones only when
shown), in strip order. On the phone it opens the same device picker (`DeviceSheet` + `useEditTarget`): job ids = link
ids = those photos, start = the first; `series` = the series id for a whole series, none for a folder or a frame. On
the desktop (also new there) it is `editInDarktable(ids)` as the selection bar's button. Plain logic in
`web/src/stripedit.ts`, tested in `web/tests/stripedit.test.ts`.

## 3. The nested name
- Built by `nestedName` / `seriesParts` (`web/src/stripedit.ts`) from the folder tree: "Grecia/Atene/02",
  "Grecia/Atene", a frame of a single series "Series/Outer frame/Frame".
- Sent as `title` in the phone hand-off link and in the edit job's payload (`{ids, version?, title}`), from: the
  strip/frame menus, the Strip selection bar, the library selection bar and the photo page when the list is a series
  (`useListTitle`, which now also names a series folder filter).
- darktable side, as found:
  - Android app (lpl flavor, `app/lpl/.../HandOff.kt` → `LplVm`): `title` becomes the collection name
    (`Series(title, items)`), shown in the darkroom as "Grecia/Atene/02 · 2 of 6" and in the filmstrip's description.
    `/` passes the link encoding unchanged; 200 characters max. No app change needed.
  - PC agent (`agent/lpl_agent.py`): it used neither `series` nor `title`; it now logs the title with the job. The
    photos open from their working copies as before.
  - Both: the XMP each device downloads already carries the hierarchical series tag `series|Grecia|Atene|02`
    (`server/lpl/series.py` `tag_of`, with `WRITE_SERIES_TAGS`, default on), so darktable's collections module →
    tag shows the tree series › Grecia › Atene › 02 and can collect any level. No second tag scheme was added.
