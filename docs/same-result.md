# Same result on every device (19 Dec 2026)

Tom asked how to make sure the NAS renders an edit exactly as the desktop, laptop and phone. Devices tab › **Same result on every device**.

## What decides a rendering
Besides the edit (the XMP), a rendering depends on darktable's version and on files outside the edit. Each PC agent (0.3.2 and later) sends `state.fingerprint` with the heartbeat, refreshed every 10 minutes. The NAS's own fingerprint is made in `server/lpl/sameness.py`. The fingerprint covers:

| field | PC | NAS |
|---|---|---|
| darktable | `darktable-cli --version` | engine `VERSION.json` |
| luts | the darktable LUT folder: names + sizes | LPL's LUT store (`lut_files`) |
| icc_in / icc_out | `<darktable config>/color/in`, `/out`: sha256 per file | `<data>/nas-worker/config/color/...` |
| watermarks | `<darktable config>/watermarks` | `<data>/nas-worker/config/watermarks` |
| lensfun | newest `version_*/timestamp.txt` | the same, under the engine's `share/` |

Each device is compared with the NAS (or with the first PC when the NAS has no engine). For profiles and watermarks, the panel lists the files that are missing, extra or different. **Copy … to the NAS** gives the PC a `send-conf` job: the PC uploads those folders to `/api/sameness/conf/...`, which writes them into the NAS engine's config folder. Nothing is removed there.

Found while building this: PC renders through darktable-cli used a temporary config folder holding only `darktablerc` and `data.db`, so edits that use the user's own ICC profiles or watermarks rendered differently from darktable itself. `render_preview` now copies `color/` and `watermarks/` too.

## One photo on every device
The photo panel's **Compare rendering on every device** button (one photo selected, two or more devices that can render at full size) makes one full-size export job per device: the NAS, and each online PC with the `full` capability. These are the same jobs as a full-size download, with `options.for_compare` set. A PC takes LPL's copy of the edit (`fresh`), never its working-set copy. When every job has ended, each picture is compared pixel by pixel with the reference picture:

- the mean and the 99.9th percentile of the largest channel difference (0-255);
- the share of pixels whose difference is above 6 (JPEG noise stays below that);
- different sizes alone mean a different rendering.

The verdicts are: **identical** (no pixel above 6, max ≤ 2), **the same** (under 0.1 % of pixels and mean < 1: JPEG noise), or **different**. A difference map (8× brighter) shows where the pictures differ.

## Not covered
- The phone app does not send a fingerprint or render for comparisons yet. Its engine is the same build as the NAS's when the two versions match.
- darktablerc settings other than OpenCL (shown only) are not compared.
