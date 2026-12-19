# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for darktable-android's dtb_worker (engine/tests/dtb_worker.c) for the NAS worker's tests: the same
command line, request and events, files made with Pillow. A photo whose path contains "fail" fails; "slow" takes
30 s in steps and stops on SIGTERM (exit 3, no file), as the real worker does; "crash" kills the process."""
import json
import os
import signal
import sys
import time
from pathlib import Path

from PIL import Image

args = sys.argv[1:]
models = args[args.index("--models") + 1] if "--models" in args else None
req = json.loads(sys.stdin.read())
if os.environ.get("FAKE_ENGINE_LOG"):
    with open(os.environ["FAKE_ENGINE_LOG"], "a") as f:
        f.write(json.dumps({"args": args, "req": req, "xdg_data_home": os.environ.get("XDG_DATA_HOME")}) + "\n")
stop = {"v": False}
signal.signal(signal.SIGTERM, lambda *a: stop.update(v=True))


def emit(**e):
    print(json.dumps(e), flush=True)


task = req.get("task")
items = req.get("items") or []
emit(event="start", task=task, items=len(items), engine={"darktable_version": "fake"}, ai={"built": True})
if task == "install":
    for i, f in enumerate(req.get("files") or []):
        mid = Path(f).name.split(".")[0]
        d = Path(models) / mid
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text("{}")
        (d / "model.onnx").write_bytes(b"x" * 1000)
        emit(event="done", index=i, id=f, seconds=0.01, result={})
    emit(event="models", ai={})
    emit(event="end", state="done", done=1, failed=0)
    sys.exit(0)
if task == "bench":
    emit(event="bench", results={"denoise": {"ok": True, "result": {"run_ms_per_mpix": 20000, "peak_rss_mb": 1500}},
                                 "upscale": {"ok": True, "result": {"run_ms_per_input_mpix": 300000, "peak_rss_mb": 1700}},
                                 "rawdenoise": {"ok": True, "result": {"run_ms_per_mpix": 1500, "peak_rss_mb": 600}},
                                 "export_1920": {"ok": True, "seconds": 2.0, "image": {"width": 4000, "height": 3000}}})
    emit(event="end", state="done", done=1, failed=0)
    sys.exit(0)
done = failed = 0
for i, it in enumerate(items):
    emit(event="item", index=i, id=it["id"], raw=it["raw"])
    raw = it["raw"]
    if "fail" in raw or not os.path.exists(raw):
        emit(event="failed", index=i, id=it["id"], code=-6, error="cannot read %s" % raw)
        failed += 1
        continue
    if "crash" in raw:
        os.kill(os.getpid(), signal.SIGKILL)
    steps = 30 if "slow" in raw else 3
    for k in range(steps):
        if stop["v"]:
            emit(event="end", state="cancelled", done=done, failed=failed)
            sys.exit(3)
        emit(event="progress", index=i, id=it["id"], phase="model", fraction=(k + 1) / steps, overall=(i + (k + 1) / steps) / len(items))
        time.sleep(1.0 if "slow" in raw else 0.01)
    stem = Path(raw).stem
    ext = {"rawdenoise": "dng", "denoise": "tif", "upscale": "tif"}.get(task) or {"png": "png", "tiff": "tif"}.get((req.get("options") or {}).get("format"), "jpg")
    suffix = {"rawdenoise": "_raw-denoise", "denoise": "_denoise", "upscale": "_upscale"}.get(task, "")
    if it.get("out"):
        out = Path(it["out"])
    else:
        d = Path(it["out_dir"])
        out = d / ("%s%s.%s" % (stem, suffix, ext))
        n = 1
        while out.exists():
            out = d / ("%s%s_%d.%s" % (stem, suffix, n, ext))
            n += 1
    w = 64 * (2 if task == "upscale" else 1)
    img = Image.new("RGB", (w, 48), (120, 80, 40) if not it.get("xmp") else (10, 200, 10))
    img.save(out, format={"jpg": "JPEG", "png": "PNG"}.get(ext, "TIFF"))
    emit(event="done", index=i, id=it["id"], out=str(out), seconds=0.05,
         result={"width": w, "height": 48, "xmp_used": it.get("xmp")})
    done += 1
emit(event="end", state="failed" if failed else "done", done=done, failed=failed)
sys.exit(1 if failed else 0)
