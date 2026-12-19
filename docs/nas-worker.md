# The NAS as a worker (brief `docs/nas-worker-brief.md`, 6 Dec 2026)

darktable's engine runs inside LPL's container and takes jobs like a PC agent: previews that show the edit, exports,
and (when turned on) darktable's AI denoise and upscale. The engine is darktable-android's Linux build (bridge +
darktable + ONNX Runtime) with its worker program `dtb_worker` (darktable-android branch `p10f-linux-engine`).

## Status

| brief item | state | evidence |
|---|---|---|
| B1 Docker image: engine tarball per platform, pinned tag + SHA-256; no engine = worker off | done | `Dockerfile` (stage `engine`), workflow `docker.yml` job `size` |
| B2 worker in the server process, device "NAS" with caps, one job at a time, cores setting, progress / stop / retry / why | done | `server/lpl/nasworker.py`, `tests/test_nas_worker.py` |
| B3 rendered previews on the NAS (dialog lists it; automatic after a sync when no PC is online, setting) | done | `test_render_job_on_nas`, `test_auto_render_when_no_pc` |
| B4 AI models on the NAS: download (SHA-256), sizes, licences, delete; off until turned on | done | `test_model_download_checks_sha256`, `test_ai_off_refused_then_models_and_denoise` |
| B5 job kinds denoise (raw / RGB), upscale, export; results next to the source, indexed, grouped with it; exports to a folder, downloadable | done (grouping: see "Versions" below) | `test_ai_off_...`, `test_export_job_folder_and_exports_list` |
| B6 API for the phone (contract text below) | done | `test_phone_api_with_uploaded_xmp` |
| B7 estimates from a benchmark of the NAS; refusal when memory is too small | done | `test_estimate_bench_and_memory_refusal` |
| B8 tests: server, web, Docker builds both platforms; this report with CI numbers | done | below |

## What the owner does on the NAS

1. **Update the container** as always (the NAS app's "update" / pull `ghcr.io/nannolo45/lpl:latest` and recreate). The
   new image is larger (sizes below) because it carries darktable's engine.
2. Open LPL › Settings › **The NAS as a worker**. It says which darktable engine the image has, how many cores and how
   much memory the NAS has. Leave "Cores to use" on Default (all but one) unless the library feels slow during jobs.
3. Press **Measure the NAS** once (a few minutes; it shows on the bar at the top). Estimates then use the NAS's own speed.
4. For AI: switch **AI denoise and upscale** On, then **Download** the models you want (raw denoise 58 MB, denoise
   55 MB, upscale 55 MB; GPL-3.0 / MIT). They go to `/data/ai-models` (the data volume) and survive updates.
   Press Measure again after the downloads, so the AI estimates are the NAS's own.
5. Use it: select photos › **Process on NAS…** (raw denoise → DNG next to each RAW, denoise / upscale → TIFF next to
   each photo, export → a folder, listed with each photo's exports), or "Update previews from the edit" and tick NAS.

Nothing else to configure: no new volume, no port. To keep the NAS out of it: the switch "Work on the NAS" (Off), or
`LPL_NAS_WORKER=0` in `docker-compose.yml`.

## How it works

- **Engine**: `Dockerfile` stage `engine` downloads `engine-linux-<arch>.tar.gz` of darktable-android's release
  `ENGINE_TAG` for the image's platform, checks `ENGINE_SHA256_AMD64` / `_ARM64`, unpacks it to `/opt/dtb-engine`
  (`LPL_ENGINE_DIR`). The tarball is relocatable: every library but glibc is inside (glibc 2.39 or newer needed;
  `python:3.12-slim` has 2.41), with darktable's data, the lens database and ONNX Runtime 1.24.3.
- **Worker** (`nasworker.py`): a thread of the server. Every 2 s it writes the device row `nas` (name "NAS", os `nas`,
  caps, `state.render` = the job in hand in the PC agent's shape, plus `kind`, `phase`, `fraction`, `estimate_s`), takes
  the oldest queued job addressed to `nas`, and runs `bin/dtb-worker` once per job (one process, all photos of the job,
  `--threads` = the cores setting). The worker answers one JSON event per line; LPL turns them into the progress the
  bar shows. **Stop** sends SIGTERM: darktable stops between tiles or modules, the partial file is removed. A job the
  NAS had when the server stopped is queued again at the next start (at most 3 times).
- **Edit jobs never go to the NAS**: `POST /api/jobs` without an agent no longer counts the NAS among the online
  devices, and the web app does not offer it as a place to edit.
- **Previews** (`render`): the same jobs as the PCs' (`POST /api/previews/render` with `agent_ids: ["nas"]`); a 1920 px
  JPEG through the phone's export path, stored as the PC's would be (`store_preview`). Setting "Previews after a sync":
  "When no PC is online" (default), "Always", "Off"; only edits that arrived after the setting was turned on, 2 min
  after their XMP changed, up to 200 per job.
- **AI**: darktable's neural restore exactly as desktop's lighttable module writes its files (bridge call
  `dtb_ai_restore`): raw denoise → `<name>_raw-denoise.dng` (Bayer: CFA DNG; X-Trans / linear: LinearRaw DNG, with the
  camera's JPEG as preview, Exif and the "already denoised" mark), denoise → `<name>_denoise.tif`, upscale →
  `<name>_upscale.tif` (16-bit, deflate, the working profile embedded), next to the source; a taken name gets `_1`, `_2`.
- **Versions**: LPL's versions are darktable duplicates (XMPs of one RAW); a DNG or TIFF is a file of its own. The
  results are indexed as photos and recorded as made from their source (`nas_derived`): the photo panel of the source
  lists them ("Made from it on the NAS: …") and theirs names the source; `GET /api/photos/{id}` and `.../versions`
  carry `derived` and `derived_from`. They are not merged into the source's version strip (see questions).
- **Exports**: to `<data>/exports/nas-<job>/` or a folder the user types (inside the data folder or the library),
  recorded in `photo_exports` (device "NAS"): listed and downloadable with the photo's exports (R18), and by
  `GET /api/nas/jobs/{id}/results/{photo}/file`.
- **Estimates**: `POST /api/nas/estimate` (also inside `POST /api/nas/jobs`): seconds per megapixel per task from the
  benchmark (`POST /api/nas/bench`: RGB denoise of 1536 px, 2x upscale of 512 px, raw denoise of a 1 MP crop, a 1920 px
  export of a RAW of the library) times each photo's megapixels; "about N min". Before a benchmark: numbers of the
  build workspace, said as "not measured yet".
- **Memory**: MemAvailable, and the container's cgroup limit when set. Needed: the model's peak (P10a: denoise
  1.9 GB, upscale 1.8 GB, raw denoise 0.5 GB; the benchmark's own peak when larger) plus buffers per megapixel. A job
  that does not fit is refused before it starts: "The NAS has 1.0 GB of memory free; AI denoise of a 24 MP photo needs
  about 2.9 GB. …".

## API for the phone (proposed text for darktable-android PLAN.md section 4.3, R22)

| # | Where | Request | Needed for |
|---|---|---|---|
| R22 | Server + app | **Jobs on the NAS (LPL brief `nas-worker`, darktable-android P10f / P10g); opt-in by `caps`.** LPL's own worker is the device `nas` in `GET /api/agents` (name "NAS", `os: "nas"`); its `caps` say what it can do now: `render`, `export`, `ai-denoise`, `ai-rawdenoise`, `ai-upscale` (empty: it cannot, and `state.render_unavailable` says why). It never takes `edit`, `open`, `sync` or `release` jobs, and the app never offers it as a place to edit. The heartbeat answer's `server_caps` lists `"nas_jobs"`. **`GET /api/nas`** -> `{available, reason, caps, engine: {tag, darktable_version, arch}, settings: {enabled, cores, auto_render, ai_enabled}, cpus, threads, memory: {total, available, limit}, bench, rates, models: [{id, name, task, license, size, installed, installed_bytes}]}`. **`POST /api/nas/estimate {kind, ids, options}`** -> `{seconds, text: "about N min", measured, need_mb, available_mb, refuse?}`. **`POST /api/nas/jobs {kind, ids, options, folder?, xmps?, agent}`**: `kind` `rawdenoise` \| `denoise` \| `upscale` \| `export` \| `render`; `ids` LPL photo ids (1..5000, each once); `options`: rawdenoise `{strength: 0..100}`, denoise `{strength: 0..100, bit_depth: 8\|16\|32}`, upscale `{scale: 2\|4, bit_depth}`, export `{format: jpeg\|png\|tiff\|webp, size: long edge px (absent = full size), quality, bit_depth, profile: image\|srgb\|adobergb\|displayp3}`; `folder` (export only): where the files go, default `<data>/exports/nas-<job>/`; `xmps`: `{"<id>": "<XMP text>"}` for photos the phone holds a newer edit of: used for this job instead of the NAS's sidecar, which is not changed (at most 4 MB each); `agent`: the app's install id. -> `200 {id, estimate}`; `409 {"error": "refused", "message"}` (NAS off or without engine, AI off, model missing, too little memory; the message is for the user); `400` bad kind, ids, options, folder or XMP; `404` unknown photo; `413` XMP too large. **`GET /api/nas/jobs?agent=<install id>`** -> `{jobs: [...]}` newest first (without `results`). **`GET /api/nas/jobs/{id}`** -> `{id, kind, status: queued\|taken\|stopping\|done\|failed\|stopped, total, done, failed, fraction: 0..1 (inside the photo in hand too), phase: load\|render\|model\|write\|null, current: file name, estimate_s, created, taken, ended, ids, options, folder?, results: [{photo_id, state: done\|failed, error, seconds, name, size, has_file, new_photo_id?, export_id?}]}`; the app polls it every 2-5 s while a job of its own runs. **`POST /api/nas/jobs/{id}/stop`** (waiting: stopped; running: stopping, then stopped within seconds; the photo in hand leaves no file). **`POST /api/nas/jobs/{id}/retry`** -> `{id}`: a new job for the photos not done (`null`: none left). **`GET /api/nas/jobs/{id}/results/{photo_id}/file`**: the file made (DNG, TIFF or the export; answers `Range`). Results: AI files are new photos next to the source, named as desktop darktable names them (`<name>_raw-denoise.dng`, `<name>_denoise.tif`, `<name>_upscale.tif`, then `_1`, `_2`), `new_photo_id` (also `derived` / `derived_from` in `GET /api/photos/{id}`); exports are R18 exports (`export_id`, listed by `GET /api/photos/{id}/exports`, device "NAS"). Auth: `x-lpl-token` as for the other calls of the app (device keys, R7). A server without the cap: the app offers no "run on NAS". | Phase 10 (P10g) |

## Numbers

All on GitHub's runners (4 cores; amd64 `ubuntu-latest` for the image, `ubuntu-24.04` / `ubuntu-24.04-arm` for the
engine). **Not NAS numbers**: the NAS measures itself with "Measure the NAS".

**Image size** (docker.yml job `size`, run 47689315549, the same image before = `main`, after = this branch):

| platform | before | after | engine inside |
|---|---|---|---|
| amd64 | 104 150 746 B | 199 380 439 B (+95.2 MB) | 238.6 MB unpacked (tarball 92.9 MB) |
| arm64 | 102 838 530 B | 178 155 242 B (+75.3 MB) | 199.9 MB unpacked (tarball 72.5 MB) |

**The NAS worker with the real engine inside the amd64 image** (`server/tests/ci/nas_smoke.py`; test raw `mire1.cr2`,
10.3 MP, Canon; 3 of 4 cores used, the default). Two runs: 47689315549 (before the estimate fixes) and 47691053924:

| step | took (run 1 / run 2) | LPL's estimate before (run 1 / run 2) |
|---|---|---|
| download + install the 3 models through LPL (SHA-256 checked) | 7.5 s (180.6 MB installed) | |
| benchmark ("Measure the NAS") | 126 s / 153 s | |
| export, JPEG 1920 px | 1.9 s / 2.4 s | 2 s / 3 s |
| preview (render job) | 1.4 s / 1.7 s | 1 s / 1 s |
| AI raw denoise -> `mire1_raw-denoise.dng` (21.3 MB, indexed as a new photo) | 8.6 s / 10.0 s | 8 s / 26 s |
| AI denoise full size -> `mire1_denoise.tif` (46.2 MB, a new photo) | 101 s / 121 s | 30 s / 133 s |

Benchmark (run 2): denoise 12.8 s per MP (peak 1.95 GB), upscale 445 s per input MP (peak 1.80 GB), raw denoise
2.3 s per MP on a 1 MP crop (peak 0.57 GB), export 0.16 s per MP. The owner's phone (CPU), for comparison: denoise
24 s/MP, upscale 414 s/MP, raw denoise 0.9 s/MP.

Estimates, what went wrong and what changed: run 1's denoise estimate was 3x short because the library lists this RAW
at its embedded preview's size (about 2.5 MP); since then the estimate reads a RAW's sensor size with rawpy (run 2:
133 s estimated, 121 s taken). The raw denoise estimate of run 2 is 2.6x long: the benchmark's 1 MP crop pays a fixed
cost (2.3 s/MP; a whole 10 MP sensor runs at 0.9-1.0 s/MP). Since then every finished AI photo of at least 1 MP
updates that task's rate (`learn`, averaged), and learned rates win over the benchmark; the first raw denoise job on
a NAS is still estimated from the benchmark. Not yet re-run in CI.

**Engine** (darktable-android PR #63, run 47689312484): C65 passes on all three test raws on amd64 and arm64: the
export identical to darktable-cli (max difference 0); raw denoise Bayer 0.9 s/MP, X-Trans (demosaic included) 3.3 s/MP;
a stop ends the model in 0.1-0.25 s; the tarball runs in `python:3.12-slim` on both.

## Tests

- Server: `cd server && python -m pytest -q` (all; the NAS worker: `tests/test_nas_worker.py`, 14 tests, with
  `tests/fixtures/fake_engine.py` standing in for `dtb_worker`: same arguments, request and events).
- Web: `cd web && npm test` (`tests/nas.test.ts`: the bar's lines, time left, retry, the NAS never an edit target).
- Docker: workflow `docker.yml`: `tests`, `build` (amd64 + arm64; pushed only from main), `size` (both platforms before
  and after, the engine answers inside the amd64 image, a 1920 px export of a test RAW through the NAS worker).
- Engine: darktable-android workflow `p10f-linux-engine` (test C65 on amd64 and arm64 runners, and the tarball inside
  `python:3.12-slim`).

## Questions for the reviewer

1. **Versions.** LPL's versions are XMPs of one RAW; the NAS's DNG / TIFF are files of their own. They are indexed as
   photos and linked to the source (`nas_derived`), shown in the photo panel both ways, not folded into the version
   strip or hidden from the library. Folding them into the strip (a "version" that is another file) would change the
   R17 model; desktop darktable groups them (a group with the result as leader). Which do you want?
2. **Exports folder.** NAS exports default to `<data>/exports/nas-<job>/` (the brief), not to the R18 exports folder in
   the library (where the phone's exports go). A typed folder may be inside the data folder or the library.
3. **Automatic previews** go to the NAS when no PC that can render is online (default), only for edits that arrived
   after the setting was turned on (not the library's backlog); "Always" and "Off" are offered.
4. **Memory rule**: the model's measured peak (P10a, or the NAS's benchmark if larger) plus 20-50 MB per megapixel;
   refused when that is more than MemAvailable (or the container's limit). The numbers per megapixel are estimates.
5. The image grows by about 95 MB (amd64) / 75 MB (arm64) for everyone, also for owners who never use the NAS worker.

## Film data for spektrafilm (19 Dec 2026)

darktable's spektrafilm (film emulation, often used for black-and-white looks) needs a spectral data pack that
darktable downloads apart from itself (github.com/darktable-org/darktable-spektrafilm). Without it the module passes
the photo through, so B&W edits came out in colour from the NAS. Before rendering an edit that uses spektrafilm, the
worker fetches the packs the manifest lists (sha256-checked, about 8 MB, re-checked once a day) into
`<data>/nas-worker/xdg/darktable/spektrafilm/packs/<lut hash>/` and starts the engine with `XDG_DATA_HOME` there.
When no pack can be fetched, such photos fail with why ("render it on a PC") instead of rendering in colour.
