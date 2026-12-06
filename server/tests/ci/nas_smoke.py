# SPDX-License-Identifier: GPL-3.0-or-later
"""The NAS worker with the real engine, inside the built image (docker.yml job "size"): a test RAW in /photos/t,
the three AI models downloaded through LPL (SHA-256 checked) and installed by the engine, the benchmark, then an
export, a raw denoise and a full-size denoise, each with LPL's estimate before and the time it took. Prints one line
per step and "NAS-NUMBERS <json>"; exit 1 when a job does not end "done"."""
import json
import sys
import time

from lpl import db, main, nasworker, scanner

main.create_app()
scanner.scan()
pid = db.conn().execute("SELECT id FROM photos WHERE filename='mire1.cr2'").fetchone()[0]
nasworker.set_settings({"ai_enabled": True})
out = {"cpus": nasworker.cpu_count(), "threads": nasworker.threads(), "memory": nasworker.memory()}
t = time.time()
for m in nasworker.MODELS:
    with nasworker._dl_lock:
        nasworker._dl[m["id"]] = {"state": "downloading", "done": 0, "total": m["size"]}
    nasworker._download(m)
out["models_s"] = round(time.time() - t, 1)
out["models"] = [{k: x[k] for k in ("id", "installed", "installed_bytes")} for x in nasworker.models()]
print("models", out["models"], flush=True)
assert all(x["installed"] for x in out["models"]), nasworker._dl


def run(kind, options=None, extra=None):
    est = nasworker.check_job(kind, [pid], options or {})
    jid = nasworker.create_job(kind, [pid], {"options": options or {}, **(extra or {})})
    t = time.time()
    nasworker.worker.run(nasworker.worker.take())
    st = nasworker.job_state(jid)
    took = round(time.time() - t, 1)
    print(kind, st["status"], "took", took, "s, estimated", est.get("seconds"), "s", st["results"], flush=True)
    return {"status": st["status"], "seconds": took, "estimate_s": est.get("seconds"), "refuse": est.get("refuse"),
            "results": st["results"]}


bid = nasworker.queue_bench()
t = time.time()
nasworker.worker.run(nasworker.worker.take())
b = nasworker.bench()
out["bench_s"] = round(time.time() - t, 1)
out["bench"] = {k: v for k, v in (b or {}).items() if k in ("s_per_mp", "peak_mb", "cpus", "threads")}
print("bench", out["bench_s"], "s", out["bench"], flush=True)
out["export_1920"] = run("export", {"format": "jpeg", "size": 1920, "quality": 90})
out["render"] = run("render")
out["rawdenoise"] = run("rawdenoise")
out["denoise"] = run("denoise")
print("NAS-NUMBERS", json.dumps(out), flush=True)
bad = [k for k in ("export_1920", "render", "rawdenoise", "denoise") if out[k]["status"] != "done"]
sys.exit(1 if bad or not b else 0)
