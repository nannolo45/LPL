# Phone: resizable photo / panel split (13 Dec 2026)

Owner ask: on the phone, the boundary between a photo and its panel of controls can be dragged up or down to give
more room to the photo or to the panel, on every phone screen that shows a photo together with controls.

- Screens: the photo page (`PhonePhoto.tsx`, key `photo`, default 40 %) and the Devices full view on the phone
  (`DeviceFullView.tsx`, key `devices`, default 55 %).
- A grab handle (a pill, 24 px tall bar, `touch-action: none`) sits between the photo and the panel. Drag it: down =
  bigger photo, up = bigger panel. The photo stays on top; only the panel scrolls.
- Range 15–75 % of the height below the header, as the darktable phone app's darkroom.
- Remembered per screen in this browser: localStorage `lpl.phone.split.photo`, `lpl.phone.split.devices`.
- Two quick taps on the handle put back the default. With focus: ↑ ↓ (5 % steps), Home, End.
- Upright only. On its side the photo page scrolls as one, as before.
- Code: `src/phonesplit.ts` (pure, `tests/phonesplit.test.ts`), `components/SplitHandle.tsx` (`usePhoneSplit`).
