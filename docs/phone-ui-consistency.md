# Phone UI consistency pass (4 Dec 2026)

Owner, on the phone (~360 dp wide): "make sure the UI is consistent, right now there's a bunch of differently sized
buttons and text all over the place".

This pass defines one small scale for the phone layout and applies it to every phone screen. It changes no behaviour,
gesture or action. The rules apply under `body.phone-ui`. `MobileApp` sets that class when it mounts and removes it
when it unmounts. The desktop layout never gets the class, so its look does not change: the desktop screenshots of
`phone-library-check.py` are pixel-identical before and after.

## Before: what the phone used (audit of styles.css and the phone components)

### Text sizes (px)
| Where | Size |
|---|---|
| Page header title (`.mhead .display`) | 22; 30 with the "large" header; 16 to 18 for a long tab name (inline style) |
| Page header subtitle (`.mhead-sub`) | 12.5, with an inline "TAB" chip at 10.5 uppercase on a grey background |
| Tabs overview title ("2 tabs") | 22 |
| Sheet titles (Rate & tag, Sort, Filters, New series, device sheet, Ask, Link again, Update previews, Miro) | 19 (inline styles) |
| Settings sheet title | 19 (inline) |
| Body | 14 (phone `body`), desktop default 13 |
| Selection header "3 selected" | 14, 600 |
| View-bar pills (sort, Filters) | 13 |
| Series card name / Tray | 14 bold |
| Help paragraphs (Series page, tabs overview, settings) | 12 (`.small`), but up to 6 lines long |
| Photo page file name | 16; fold headers 14; Edit button 15 + 12 |
| List rows (`.mrow-n` / `.mrow-l`) | 14.5 / 12 |
| Tab cards name / line | 14 / 11.5 |
| Strip lane name / count | 16 / 14; strip tip 12; "+ New strip" 14, inside folders 13 |
| Devices card title | 19 (`.devcard.m .devfold .display`), 18 (`DevicesBits`, inline), 16 ("Recent hand-offs", inline) |
| Devices transfer title / detail | 15 / 13 (compact 13 / 12) |
| Toast | 13 |
| Bottom tab bar | 12, badge 10.5 |
| Menus (⋮) | 15; tab-card menu 14; `.smenu` 14 |

### Button heights (px), padding and font
| Where | Height | Padding | Font |
|---|---|---|---|
| `.btn` (default) | ~30 (7 px padding) | 7 / 12 | 12 |
| `.btn.big` (header Tabs count, sheet Done, Series card Board / Open photos, "+ New folder", Devices) | 44 | 0 / 14 | 14 |
| Library bottom selection bar (`.mselbar > .btn`) | **56** | 0 / 4 | 15 |
| Selection header "All" | 44 | 0 / 14 | 14 |
| View-bar pills (sort, Filters) | 36 | 0 / 12 | 13 |
| Grid/list segmented control (`.mswitch`) | 36 buttons in a 42 box | n/a | n/a |
| Board/Strip segmented control (`.sv-seg`) | 44 | 0 / 12 | 14 |
| Settings On/Off and section tabs (`.seg`) | ~29 | 6 / 10 | 12 |
| Series head link toggle (`.sv-link`) | 50 | 0 / 10 | 14 |
| Series head find (`.sv-findbtn`) / ⋯ (`.sv-more`) / + Add | ~30 / 44 / 44 | | 12 / – / 12 |
| Floating "− 3 / row +" (`.mperrow`) | 40 buttons in a 44 pill, radius 22 | | 20 / 13 |
| Undo / Redo (`.bundo`) | 38 buttons in a 44 box, radius 10 | 0 / 10 | 13 |
| Board zoom (`.bzoom`) | ~28 box, radius 8 | | 12 |
| Strip selection bar buttons (`.strip-sel .btn`) | 36 (48 bar) | 0 / 12 | 12 |
| Board selection bar buttons (`.bselbar .btn`) | ~30 | 7 / 12 | 12 |
| Look buttons (`.btn.tiny`, Rate & tag) | ~26 | | 11 |
| Devices stop buttons (`.btn.stop`) | 36 / 32 (small) / 34 (compact) / 44 (big) | | 13 / 12 / 12 / 14 |
| Devices "Open" (`.dev-open`) | 36 | | 13 |
| Settings sheet "Close" | ~30 (plain `.btn`) | 7 / 12 | 12 |
| Tabs overview "Done" | 44, **primary** | | 14 |
| Sheet "Done" (Rate & tag, Sort, Filters) | 44, **primary** | | 14 |
| Sheet "Cancel" (New series, device sheet) | 44, secondary | | 14 |
| Toast action ("Undo") | 36 | 0 / 12 | 11 |
| Inputs (`.input`) | ~30; 40 in search; 44 in New series (inline) | 7 / 9 | 12 to 16 |
| Chips (`.chip`) | 24 to 34 | 5 / 9 | 11 to 12.5 |

### Corner radii (px)
4 (cover thumbnails), 5, 6 (`.btn`, `.input`), 7 (undo buttons), 8 (segmented, zoom, toasts, chips in places),
9 (`.sv-link`), 10 (`.big`, cards, `.mswitch`), 12 (menus, tab cards), 14 (`.chip`), 17 / 18 / 20 / 22 (pills),
18 (sheets).

### Row heights (px)
Menus 46; photo page folds 48; device rows 48 / 56; tab-card menu 44; settings rows ~38; series tree 44;
library list 76 / 52 (compact; kept: they hold thumbnails).

## After: the scale (styles.css, "phone UI scale")

Custom properties on `body.phone-ui`:

| Token | Value | Used for |
|---|---|---|
| `--fs-title` / `--fs-title-l` | 24 / 30 | page header title (normal / "large" header setting) |
| `--fs-section` | 17 | sheet titles, photo page file name, Devices card titles |
| `--fs-body` | 15 | body, every button label, card and row names, menu items |
| `--fs-secondary` | 13 | header subtitles, `.small` help text, pills, chips, toasts |
| `--fs-caption` | 12 | `.tiny`, `.caps`, list second lines, tab bar labels, strip tip |
| `--h-btn` | 44 | every action button (primary / secondary / ghost / danger), icon buttons 44 x 44, inputs, segmented controls |
| `--h-compact` | 36 | chips only, plus inline buttons inside a toast or the render bar (`.btn.compact`) |
| `--h-row` | 52 | menu items, photo page folds, device rows, settings rows (minimum) |
| `--h-float` | 48 | floating pills: per row, Undo / Redo, board zoom (44 buttons inside) |
| `--r-mark` / `--r-ctl` / `--r-sheet` / `--r-full` | 6 / 10 / 16 / full | marks; buttons, inputs, cards, segmented; sheets; chips and floating pills |
| `--sp-1` … `--sp-5`, `--gutter` | 4 / 8 / 12 / 16 / 24, gutter 16 | gaps and padding; page side margin 16 |

The patterns:
- **Page header**: the same on every page (Library, Folders, Series, a board, Devices, the tabs overview). The title
  is 24 (30 with the large header), the subtitle is 13 in one line, and the icon buttons on the right are 44.
  The open tab's name in the subtitle reads "Tab: name", in the subtitle's own size, with no chip.
- **Sheet header**: the title on the left at 17 semibold; on the right one text button (Done, Cancel or Close: the
  labels are unchanged), 44 tall, accent colour. The pattern is the same in Rate & tag, Sort, Filters, More,
  Settings, New series, Send to / Edit on device, and the tabs overview (also Ask, Link again, Update previews and
  Miro import, which have no close button).
- **Bars**: the view bar, the selection header, the library's bottom selection bar, the board's and the Strip's
  selection bars all use 44 controls with 15 px labels. The view bar and the selection header are the same height,
  so the photos do not move when selecting starts.
- **Chips**: one style: 36 tall, full radius, 13 px. Chips sit at least 8 apart, so the tap pitch is 44 or more.
- **Help text**: 13 px, muted. The Series page's six-line paragraph is now an "ⓘ How it works" disclosure with four
  short points (same content). The tabs overview note is shortened to two lines, with the same meaning.
- **Contrast**: muted text `#9a9aa0` on the page `#18181a` is about 6.3:1 and on sheets `#222226` about 5.7:1.
  Accent `#E8A33D` on sheets is about 7.4:1. All text passes 4.5:1.

## Changed per screen

| Screen | Change |
|---|---|
| All pages | header title 22 → 24, subtitle 12.5 → 13; "TAB" chip → "Tab:" in the subtitle's style; header side padding 16 |
| Library grid / list | view-bar pills 36 → 44 (radius 10, 13 px); grid/list switch 36 → 44; floating per-row pill 48 with 44 buttons |
| Library selecting | selection header the same height as the view bar; bottom bar buttons 56 → 44, 15 px |
| Rate & tag, Sort, Filters, More sheets | title 19 → 17 semibold; "Done" primary → standard header text button; all buttons 44 (Look buttons were ~26); inputs and selects 44 / 16 px; chips 36 |
| Photo page | file name 16 → 17; Edit button 52 → 44 min; folds 48 → 52 rows, labels 15 |
| Folders | Select, Arrange select and breadcrumb buttons 44; tile per-row pill as above |
| Series | card name 15 semibold; Board / Open photos 44 (unchanged height, 15 px); the long help paragraph → "ⓘ How it works" |
| Board | head: link toggle 50 → 44, find 30 → 44; selection bar buttons ~30 → 44; zoom and Undo/Redo pills both 48 with 44 buttons, full radius |
| Strip | lane names 16 → 15 semibold; "+ New strip" 15; selection bar buttons 36 → 44 (bar still 50, one row); tip 12 |
| Devices | card titles 16 / 18 / 19 → 17; stop/open buttons 32 / 34 / 36 → 44; the "no agent" card is flowing 13 px text (was broken onto three lines) |
| Settings sheet | "Close" ~30 → standard header text button; section tabs and On/Off 29 → 44; rows at least 52 |
| Tabs overview | "Done" primary → standard header text button; card names 15 / 12; note shortened |
| Toasts | 13 px, 44 minimum, radius 10; the Undo action 36 |

## Screenshots

`web/tests/phone-ui-shots.py` takes the screenshots at 360 x 800 with device pixel ratio 3. The images are reduced to
256 colours to keep the repository small.

    cd web && npm run build && python tests/phone-ui-shots.py python ../docs/shots/phone-ui-consistency after

| Screen | Before | After |
|---|---|---|
| Library grid | [before](shots/phone-ui-consistency/01-library-grid-before.png) | [after](shots/phone-ui-consistency/01-library-grid-after.png) |
| Library selecting (selection bar) | [before](shots/phone-ui-consistency/02-library-selecting-before.png) | [after](shots/phone-ui-consistency/02-library-selecting-after.png) |
| Sheet: Rate & tag | [before](shots/phone-ui-consistency/03-sheet-rate-tag-before.png) | [after](shots/phone-ui-consistency/03-sheet-rate-tag-after.png) |
| Sheet: Sort | [before](shots/phone-ui-consistency/04-sheet-sort-before.png) | [after](shots/phone-ui-consistency/04-sheet-sort-after.png) |
| Photo page | [before](shots/phone-ui-consistency/05-photo-page-before.png) | [after](shots/phone-ui-consistency/05-photo-page-after.png) |
| Folders | [before](shots/phone-ui-consistency/06-folders-before.png) | [after](shots/phone-ui-consistency/06-folders-after.png) |
| Series tab | [before](shots/phone-ui-consistency/07-series-before.png) | [after](shots/phone-ui-consistency/07-series-after.png) |
| Series board | [before](shots/phone-ui-consistency/08-board-before.png) | [after](shots/phone-ui-consistency/08-board-after.png) |
| Board, a photo picked | [before](shots/phone-ui-consistency/08b-board-selected-before.png) | [after](shots/phone-ui-consistency/08b-board-selected-after.png) |
| Strip | [before](shots/phone-ui-consistency/09-strip-before.png) | [after](shots/phone-ui-consistency/09-strip-after.png) |
| Strip, a photo picked | [before](shots/phone-ui-consistency/09b-strip-selected-before.png) | [after](shots/phone-ui-consistency/09b-strip-selected-after.png) |
| Devices | [before](shots/phone-ui-consistency/10-devices-before.png) | [after](shots/phone-ui-consistency/10-devices-after.png) |
| Settings | [before](shots/phone-ui-consistency/11-settings-before.png) | [after](shots/phone-ui-consistency/11-settings-after.png) |
| Tabs overview (+ toast) | [before](shots/phone-ui-consistency/12-tabs-before.png) | [after](shots/phone-ui-consistency/12-tabs-after.png) |

## Not changed, on purpose
- Library list rows stay at 76 / 52 (compact). They hold thumbnails and are not action rows.
- The photo page's rating row keeps its width-dependent sizes (phone-fixes-1: it fits from 320 px).
- Board marks and handles keep their zoom-independent sizes.
- The desktop is unchanged: every rule is scoped to `body.phone-ui`. Shared components (Ask, Settings, Link again,
  Update previews, Miro import) keep their desktop inline title size when they are not on the phone.
