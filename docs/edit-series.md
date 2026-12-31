# Edit a whole series in darktable (31 Dec 2026)

**In LPL**: "Edit series" in the Series view's header (board and strip) sends every photo of the series, in its order, to
the device this browser used last, without asking; the arrow beside it picks another one. The first time, when no device
is known yet, LPL asks. The same entry is in the "..." menu of a series or folder; on the phone it opens the device sheet.
Hidden photos are left out. Photos sent from the board now carry the series as their place too.

**On the PC** (agent 0.5.0, cap `place`, see `send-place-r21.md`): the photos are kept in `work/<place>/`, for example
`work/Lake walk/`, and darktable shows that folder in lighttable and in the filmstrip.

- Several photos sent together lie together. A photo that is on the PC already gets a copy in the new folder and stays in
  the old one, so a photo of two series is in both (agent 0.5.2). The RAW is a hard link (no extra space), or a copy where
  the disk has none. A single photo sent from a series (board, strip, inspector,
  E key; job payload `in_series`, agent 0.5.3) goes into the series' folder too; one opened again from a library folder
  gets no new copy. Photos picked in a series go to the series' folder; only a frame's own menu names the frame.
- **Edits**: the agent keeps the sidecars (and versions) of all copies the same (`Agent.mirror`): an edit in one goes to the
  others within a few seconds and darktable reads them again (bridge request `refresh`), also the one open in the darkroom.
  Only one copy talks to LPL. If two copies were edited before they could agree, the later edit wins and the earlier one
  becomes a version of the photo. Time stamps alone are no edit (`edit_signature`), so nothing goes back and forth.
- Copies need **darktable 5.8**: earlier ones hang when they read the sidecar of the photo the darkroom showed last. There
  a photo stays in the folder it was sent to first, and the Devices page says so.
- Release and discard remove all copies. A copy deleted by hand is let go; the others stay.
- A darktable that is just starting takes no requests until 3 seconds after its first photo is loaded: importing or
  changing the collection before that crashed 5.4.
- Folders that become empty are removed.

**In darktable's film roll list** (agent 0.5.5): every series folder is in lighttable's left panel, also later.

- darktable keeps film rolls per library. Opened from the start menu it uses its own library, not the one a photo was sent
  to, so folders sent earlier were missing. The agent now writes every photo file it keeps to `bridge/photos.txt`; once
  after each start of darktable the bridge imports the ones the open library lacks (five at a time) and drops entries of
  photos released since. This begins about 20 seconds after darktable opens, and needs the mouse to move over its window.
- darktable 5.8 lists only the matching film roll when a script sets the collection. `collect_folder` therefore sets the
  folder, then the collection from before, and lets darktable "jump back" to the folder: the list stays whole.

**Not covered**: a PC's own library (local and host mode) opens photos where they are, so a series stays spread over
its folders there.
