# Phone: simpler photo page (brief, 30 Nov 2026)

Owner: "Edit in darktable" and "Edit on this phone" are redundant (the phone edit is darktable too); simplify the photo
page. Mockup direction **A · photo first** chosen. **Phone layout only**; the desktop Inspector/Viewer unchanged.
Branch `phone-photo-page` from `main` (after the phone library UI, `docs/phone-library-ui.md`, merged as 2eadf42).

## Layout, top to bottom
1. **Header** in the new phone style: ‹ back to the list, "n of N" (position in the current list), full-screen button,
   ⋮ menu (open in new tab, send to device…, versions, edit record, open folder). The old "Photo" title, round device
   icon and "3" leave this page (tabs are in the bottom bar now).
2. **The photo** (rendered preview when there is one, else the camera preview), full width, 3:2 box with the photo
   fitted. **Swipe left/right = next/previous** in the current list; tap = full screen (existing full-screen view).
   The ‹ › boxes beside the metadata go.
3. **Name and metadata**: file name (bold), one line "date · camera · focal length · aperture · shutter · ISO", one
   line with the folder (ellipsized). No wrapping across 4 lines.
4. **Rating and labels on one row**: reject ✕, then five stars (tap the current star again = 0 stars; the "0" button
   goes), then the five colour-label dots (smaller than today, toggle, selected = ring). Same save path as today.
5. **One edit button**: split button "Edit in darktable" with a second line "on <device>", and ▾ opening a **device
   picker** sheet: "this phone" (the darktable app, only when it is installed / running in the shell or Android: reuse
   the existing "Edit on this phone" logic and detection), then each PC agent with online/offline state (offline: "opens
   when it is back"). The explanatory sentence ("Opens on one of your devices… Ratings, labels and tags are saved to
   the XMP right away") moves into this sheet. The chosen device is remembered (browser storage); default: this phone
   when the app is available, else the last used / first online PC. After tapping, a short status line under the button
   ("Opening in the darktable app…", "Sent to Desktop", "Queued for Laptop").
6. **Folded sections** (collapsed by default, state remembered), each header showing a one-line summary:
   - **Series** · "Grecia · 2 more": the current "Add to series…" control and the series the photo is in.
   - **Tags** · first tags: attached tags with ×, the find-or-create field with attach, suggested, all tags.
   - **Details** · "look: colour · 2 versions": Look (auto) card, rendered preview state, versions, edit record and the
     other cards currently below the tags.
   Nothing that exists today is removed; it is only folded.

## Acceptance
- `cd web && npm test && npm run build` green; new tests for the device default/remembered choice, the star toggle to 0,
  and the section summaries.
- Phone screenshots (390 × 844, same setup as the library UI under `docs/shots/phone-photo/`): page top, device picker,
  each section open, rejected state; desktop screenshot unchanged.
- Back closes the device picker first (a layer in `back.ts`); swipe doesn't fire while pinching or in full screen.
- Docker and Windows agent workflows green on the branch.

## As built (branch `phone-photo-page`)
- Code: `web/src/phonephoto.ts` (pure: device choices and default, button line and status, star/reject toggle, swipe,
  "n of N", meta line, section summaries and stored state), `web/src/components/PhonePhoto.tsx` (the page: header, photo
  with swipe, rate row, split Edit button with the device picker sheet, folded sections). `Mobile.tsx` uses it in place
  of the old `PhotoPage`; `PhoneEdit.tsx` gains `usePhoneEdit()` (the existing "Edit on this phone" detection and link,
  shared with `EditOnPhone`); `SeriesLine.tsx` gains `usePhotoSeries()` and an `onOpen` (the phone opens the board).
- Storage (this browser only): `localStorage["lpl.phone.editTarget"]` (the device chosen in the picker: `phone` or an
  agent id) and `localStorage["lpl.phone.photoSections"]` (which sections are open). The last device used for an
  edit (`lpl.editDevice`, as before) is the fallback when nothing was chosen and the app isn't available.
- Device picker: this phone (only when the darktable app can be opened from here), PC agents (online first), then
  other phones with the darktable app (kept from the old picker). ⋮ "Send to device…" opens the same sheet, and
  picking a device there opens the photo on it at once; the ▾ only chooses.
- ⋮ "Versions" and "Edit record" open Details and scroll to them; "Open folder" shows the photo's folder in the
  Library (Back returns to Folders, as a folder opened from Folders); "Open in new tab" opens a new tab on this photo.
- Details also holds the preview state with "Update preview from the edit" (as on the desktop) and Hide. The old
  "Back to library" button went (the header's ‹ does it).
- Tests: `web/tests/phonephoto.test.ts`; rendered check with screenshots: `web/tests/phone-photo-check.py`
  (`docs/shots/phone-photo/`).
