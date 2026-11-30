# Phone fixes after the first real use (brief, 30 Nov 2026)

Owner's report from his phone (photo page, device picker, tabs overview). Branch `phone-fixes-1` from `main`.
Phone layout only unless a fix is shared code.

1. **"This phone" listed twice in the device picker.** The darktable app on this phone is also an LPL agent (named
   e.g. "Phone"), so it appears again as "Phone · app not open · offline". The picker must show this phone once:
   - Work out which agent is this phone. Use what exists: the hand-off back from the app, the LPL shell (it can know the
     darktable app's install id if the app shares it), or the agent id stored the first time a hand-off to "this phone"
     is checked out by an agent of kind phone. Store it in this browser.
   - When known: hide that agent from the list and show its name on the first row ("This phone · Phone — the darktable
     app"). When unknown and exactly one phone agent exists while on a phone: ask once in the picker, small text
     "Is “Phone” this phone? yes / no".
   - Other phones stay listed after the PCs.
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

Acceptance: `cd web && npm test && npm run build`; rendered check extended (picker shows this phone once, tabs bar,
overview menu + undo, narrow 320/360 px rating row, rotated JPEG upright); screenshots in `docs/shots/phone-fixes-1/`;
server tests green if the server changed (`cd server && python -m pytest -q`); Docker and Windows agent runs green.
