# Brief: the NAS works too (darktable engine in LPL's container): AI denoise, AI upscale, exports, rendered previews

Owner's request (6 Dec 2026): delegate heavy work from the phone to the NAS. Decisions: run it on the NAS (LPL's Docker container); jobs: AI denoise (raw and normal), AI upscale, exports / full renders; build directly, no mockups.

Background (read first):
- darktable-android repo (public, nannolo45/darktable-android): `docs/PLAN.md` section 4 (the LPL contract), `docs/experiments/P10a-ai-feasibility-REPORT.md` (darktable's AI through the bridge: `dtb_ai_*`, ONNX Runtime 1.24.3, models and their URLs, numbers; on the branch `p10a-ai-feasibility`, PR #61), `docs/briefs/P10b-ai-interface.md` (the phone's AI interface, being built on `p10b-ai-interface`). The bridge `engine/include/dtbridge.h` is darktable's engine behind a C API (open a photo with its XMP, render, export, AI); `tools/build-engine-linux.sh` builds it for Linux (`DTA_AI=1` turns on AI).
- This repo: `docs/rendered-previews.md` (today PCs render previews with darktable-cli through "render" jobs; the NAS "can't run darktable"), the jobs and agents code in `server/lpl/api.py` and `transfers.py`, `Dockerfile` (multi-arch: amd64 and arm64).
- Phone numbers (owner's phone, CPU): RGB denoise ≈ 24 s per MP (24 MP ≈ 10 min), upscale ≈ 414 s per input MP, raw denoise ≈ 0.9 s per sensor MP. The NAS's CPU is unknown: measure, and show the estimate.

## Part A · darktable-android: a Linux engine for servers (branch `p10f-linux-engine` in darktable-android, from `main`)
1. A workflow that builds the bridge + darktable engine for **Linux amd64 and arm64** (GitHub's `ubuntu-24.04-arm` runner for arm64; public repo) with AI on, packs it as a relocatable tarball (libs, darktable's data and kernels, ONNX Runtime) and publishes it as a release `engine-linux-<pin>-<hash>` like the Android engines. Builds from `p10a-ai-feasibility` work if PR #61 is not on main yet: say which.
2. A small command-line program over the bridge (`dtb_worker`, or extend the existing test tools), stable JSON in/out, enough for the worker: render a RAW + XMP to JPEG/TIFF at a size and quality (export as darktable does, same output as the phone's export and as `darktable-cli` where comparable), AI raw denoise → DNG, AI RGB denoise → TIFF/DNG as desktop's neural restore writes it, AI upscale 2x, model install from files, progress lines, cancel by signal. Tests under `engine/tests` with ids from `TEST-IDS.md`. Never edit `upstream/`.
3. Rules: that repo's `CLAUDE.md` binds. PR from the branch, not merged by you.

## Part B · LPL: the NAS as a worker (branch `nas-worker` in this repo)
1. Docker image: fetch the engine tarball for the image's platform (pinned tag + SHA-256), install, keep the image size stated in the report. If the engine is missing for a platform, the worker is simply off there.
2. A worker inside the server process (or a sidecar process in the same container) that appears in the devices list as **"NAS"** with capabilities (`render`, `export`, `ai-denoise`, `ai-rawdenoise`, `ai-upscale`), takes jobs from the existing job queue like a PC agent does, one at a time (setting: how many cores; default all but one), with progress, stop, retry, "why?" on failure, exactly as the PC render jobs show in the progress bar.
3. **Rendered previews on the NAS**: the existing "render" jobs can run on the NAS (the dialog's machine choice lists the NAS; automatic renders after a sync go to the NAS when no PC is online, setting to choose).
4. **AI models on the NAS**: Settings › AI on the NAS: download the models (darktable-ai releases, SHA-256 checked) into `/data/ai-models`, list sizes and licences, delete. Off until the owner turns it on.
5. **Jobs and results**: new job kinds for denoise (raw / RGB), upscale and export, on photos of the library, from the web app (selection › "Process on NAS…") and from the phone (API below). Results are written next to the source in the library as desktop darktable does (DNG / TIFF), indexed, grouped as versions of the source (LPL's versions), and exports go to a folder the user picks (default `<data>/exports/<job>/`), downloadable from the web app and by the phone.
6. **API for the phone** (part of the LPL contract: propose the text for darktable-android's PLAN.md section 4 in the report; do not edit that repo's PLAN.md yourself): submit a job for photos by LPL id (and for a photo the phone holds a newer edit of: its XMP is uploaded with the job), query state and progress, stop, fetch results. Device tokens as for the other phone endpoints.
7. Time estimates: measure the NAS once (a small benchmark job, same tasks as the phone's) and show "about N min" before a job starts; refuse with a clear message when the NAS's memory is too small for a task.
8. Tests: server pytest for the job kinds, worker (with a fake engine), API; web tests; the Docker workflow builds both platforms. Report `docs/nas-worker.md` with numbers from CI (amd64 runner; label them) and the steps the owner does on the NAS (update the container, turn AI on, download models).

## Not in this brief
The phone's "run on: phone / NAS" choice in its AI and export sheets: a later darktable-android package (P10g) once P10b has landed; this brief only provides and documents the API it will call.

## Rules
No personal data (no addresses, names). Commit messages and PR text as the coordinator tells you. Do not merge.
