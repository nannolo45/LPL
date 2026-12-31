# Edit a whole series in darktable (31 Dec 2026)

**In LPL**: "Edit series" in the Series view's header (board and strip) sends every photo of the series, in its order, to
the device this browser used last, without asking; the arrow beside it picks another one. The first time, when no device
is known yet, LPL asks. The same entry is in the "..." menu of a series or folder; on the phone it opens the device sheet.
Hidden photos are left out. Photos sent from the board now carry the series as their place too.

**On the PC** (agent 0.5.0, cap `place`, see `send-place-r21.md`): the photos are kept in `work/<place>/`, for example
`work/Lake walk/`, and darktable shows that folder in lighttable and in the filmstrip.

- Several photos sent together end up together: those already on the PC are moved into the folder. One photo opened again
  stays where it is. A photo lies in one folder only, so a second series that shares it takes it over.
- While darktable runs, darktable moves the photo itself (bridge request `move`, Lua `move_image`), so its library, the
  versions and the XMPs stay right; the agent notes `move_to` and takes the new path once the file is there (`settle`).
  While darktable is closed the agent renames the files and has darktable drop the old entry at its next start.
- darktable running without the bridge script: photos already on the PC stay in their old folder.
- Folders that become empty are removed.

**Not covered**: a PC's own library (local and host mode) opens photos where they are, so a series stays spread over
its folders there.
