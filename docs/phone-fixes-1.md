# Phone fixes after the first real use (brief, 30 Nov 2026)

Owner's report from his phone (photo page, device picker, tabs overview). Branch `phone-fixes-1` from `main`.
Phone layout only unless a fix is shared code.

1. **"This phone" listed twice in the device picker.** The darktable app on this phone is also an LPL agent (named
   e.g. "Phone"), so it appeared again as "Phone · app not open · offline". *Changed by the owner (30 Nov):* no
   synthetic "This phone" row and no detection of which agent is this phone (no "Is “Phone” this phone?" question).
   The picker simply lists the devices LPL knows (agents connected now or in the past) by their names, with
   online / offline, nothing else; the phone's darktable app is one of them. PCs first, then phones.
   - Choosing a phone-kind agent queues the job for that agent, like any device. On a browser on Android the status
     under the button also offers "Open the darktable app" (the existing hand-off link), which the user taps if that
     phone is this one; LPL does not guess the phone's identity.
   - Default choice: the last one used (picked in the picker, else the device used last on this browser).
2. **Photos shown sideways.** Portrait JPEGs (e.g. a Nikon COOLPIX file with an EXIF orientation tag) appear rotated on
   the photo page and in the tabs overview mosaic (and probably thumbnails). Respect EXIF orientation everywhere a
   preview is made or shown (server-side preview generation: apply the orientation when creating previews/thumbnails
   and regenerate affected ones; and/or CSS `image-orientation: from-image` where the browser draws the original).
   Check RAW previews too (embedded preview + camera orientation). Add a test with a rotated test JPEG.
3. **Rating/labels row overflows** on a narrow phone (the 5th colour dot is cut off at ~360 px wide). Make the row fit
   from 320 px: shrink spacing/sizes, never clip; at very narrow widths the dots may move to a second line.
4. **Bottom bar "tabs" item sticks out** (only item with an icon/box). Make it consistent with the others: text
   "Tabs" with a small count badge next to it (accent pill like an unread count), same type size and colour as
   Library / Folders / Series; selected state when the tabs overview is open.
5. **"Close others" too easy to hit.** In the tabs overview: remove the big header button. Put "Close other tabs" in a
   ⋮ menu of the overview, with a confirm ("Close 2 other tabs?"). Closing any tab (× or close others) shows an
   **Undo** snackbar for ~6 s that restores the tab(s) with their state. Done stays as the primary button.

Acceptance: `cd web && npm test && npm run build`; rendered check extended (picker lists the agents by name only, no extra "This phone" row, tabs bar,
overview menu + undo, narrow 320/360 px rating row, rotated JPEG upright); screenshots in `docs/shots/phone-fixes-1/`;
server tests green if the server changed (`cd server && python -m pytest -q`); Docker and Windows agent runs green.

## As built (branch `phone-fixes-1`)
- Fix 1: `web/src/phonephoto.ts` `editChoices` / `defaultEditTarget`; `PhonePhoto.tsx` `DeviceSheet`, `EditButton`. The old
  stored value `phone` in `lpl.phone.editTarget` is ignored. The selection bar's "This phone" button and "Edit this
  version on this phone" (Versions) are unchanged hand-off links.
- Fix 2: `server/lpl/media.py` (`upright`, `_rotate` for all 8 orientations, exiftool's value when Pillow reads no tag
  in a JPEG), `api.py` `put_preview`: an upload's own EXIF tag is applied (darktable's exports carry 1, see
  `src/common/exif.cc` `dt_exif_read_blob`: no change); `?oriented=0` from an uploader whose render did not apply the
  camera's orientation makes LPL turn it by the photo's orientation; no guessing from the shape (a crop or a deliberate
  flip stays as rendered). `scanner.py` `fix_sideways_previews` (once per library, setting `previews_upright_v2`):
  only previews that are exactly the unturned original (`media.unturned_render`: orientation 5 to 8, the original's
  own ratio within 1 % in the original's direction) are deleted and made again from the original; nothing is rotated
  in place; anything else is left and replaced by the next render. CSS `img { image-orientation: from-image }`.
  Tests: `server/tests/test_orientation.py`.
- Fix 1, follow-up: the selection bar's "darktable" button and Versions' "Edit this version in darktable" on the phone
  open the same picker (`components/DeviceSheet.tsx`: `DeviceSheet`, `useEditTarget`, `EditOnDevice`); the selection
  bar's "This phone" and Versions' "Edit this version on this phone" are gone. Board and Strip keep their hand-off
  buttons.
- Fix 3: `.pp-rate` sizes with `clamp()`; one line from 320 px, wraps rather than clips below that.
- Fix 4: `Mobile.tsx` bar item "Tabs" + `.mtabs-n` pill; the overview leaves the bar visible (`--mtabs-h`), "Tabs" selected
  while it is open; tapping another bar item closes it.
- Fix 5: `PhoneTabs.tsx` ⋮ menu (Close other tabs, New tab), confirm via `useAsk`, Undo snackbar 6 s; `store.tsx`
  `closeTabs` / `reopenTabs` (also fixes "Close others" closing only one tab: each `closeTab` call saw the same list);
  pure parts `closeTabsIn` / `reopenTabsIn` / `pickPhoneTabs` in `phonetabs.ts`, tested in `tests/phone.test.ts`.
- Rendered check: `python web/tests/phone-fixes-1-check.py <python> docs/shots/phone-fixes-1`.
