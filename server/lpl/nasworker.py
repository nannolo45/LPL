# SPDX-License-Identifier: GPL-3.0-or-later
"""The NAS as a worker (docs/nas-worker.md): darktable's engine inside LPL's container.

The engine comes from darktable-android's release `engine-linux-<pin>-<hash>` (the Docker image unpacks it to
/opt/dtb-engine, LPL_ENGINE_DIR); its program `bin/dtb-worker` takes one JSON request and answers one JSON event per
line (darktable-android engine/tests/dtb_worker.c). Without the engine (a platform with no tarball, a development
checkout) the worker is simply off and says why.

The worker is a thread of the server process. It shows in the devices list as the device "NAS" (agent id `nas`,
os `nas`), with caps `render` and `export` and, when AI is on and the models are there, `ai-denoise`,
`ai-rawdenoise`, `ai-upscale`. It takes jobs addressed to it from the job queue one at a time, like a PC agent:
  render       previews that show the edit (the PC render job, docs/rendered-previews.md): a 1920 px JPEG per photo
  rawdenoise   AI raw denoise -> DNG next to the source, as desktop's neural restore writes it
  denoise      AI denoise -> TIFF next to the source
  upscale      AI upscale 2x -> TIFF next to the source
  export       the edit exported (JPEG / TIFF / PNG) to a folder (default <data>/exports/nas-<job>/), recorded as the
               photo's exports (R18 list and download)
Results next to the source are indexed at once and recorded as made from the source (`nas_derived`), which the
versions list shows. Progress, Stop, "why?" and Retry go through the same bar as the PCs' render jobs.
"""
import json
import logging
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import db
from .config import config

log = logging.getLogger("lpl.nas")

SERVER_CAPS = ["nas_jobs"]  # heartbeat answer: this server has /api/nas/* (R22)
NAS_ID = "nas"
NAS_NAME = "NAS"
NAS_OS = "nas"
PROC_KINDS = ("rawdenoise", "denoise", "upscale", "export")
KINDS = ("render",) + PROC_KINDS
AI_KINDS = ("rawdenoise", "denoise", "upscale")
CAP_OF = {"render": "render", "export": "export", "denoise": "ai-denoise", "rawdenoise": "ai-rawdenoise",
          "upscale": "ai-upscale"}
MAX_IDS = 5000
MAX_XMP_BYTES = 4 * 1024 * 1024
RENDER_SIZE = int(os.environ.get("LPL_NAS_RENDER_SIZE", "1920"))
AUTO_RENDER_DELAY = 120   # seconds after an XMP changed before the NAS renders it (the sender's preview may follow)
AUTO_RENDER_BATCH = 200
# "When no PC is online" with a PC online: the PC renders what it syncs itself (bridge, working set). An edit it never
# saw (darktable on the PC writing straight to the NAS share, a rotation or style applied in lighttable) stays out of
# date there; after this long the NAS renders it anyway.
AUTO_RENDER_PC_GRACE = 900

SCHEMA = """
CREATE TABLE IF NOT EXISTS nas_results (
    job_id INTEGER NOT NULL,
    photo_id INTEGER NOT NULL,
    state TEXT NOT NULL,          -- done, failed
    error TEXT,
    out_path TEXT,                -- the file written (absolute)
    new_photo_id INTEGER,         -- a result next to the source, indexed
    export_id INTEGER,            -- an export, in photo_exports
    seconds REAL,
    ended REAL,
    PRIMARY KEY (job_id, photo_id)
);
CREATE TABLE IF NOT EXISTS nas_derived (
    photo_id INTEGER PRIMARY KEY, -- the result, a photo of its own
    source_id INTEGER NOT NULL,
    task TEXT NOT NULL,
    job_id INTEGER,
    created REAL
);
CREATE INDEX IF NOT EXISTS idx_nas_derived_source ON nas_derived(source_id);
"""


def migrate(c) -> None:
    c.executescript(SCHEMA)


# ---------------------------------------------------------------- the models (darktable-ai releases)
# darktable's default models for the three tasks, from https://github.com/darktable-org/darktable-ai release
# nightly-5.7.0, versions.json (sha256 and sizes as listed there; darktable-android
# docs/experiments/P10a-results/darktable-ai-versions-nightly-5.7.0.json)
MODELS_RELEASE = os.environ.get("LPL_AI_MODELS_URL",
                                "https://github.com/darktable-org/darktable-ai/releases/download/nightly-5.7.0")
MODELS = [
    {"id": "rawdenoise-nind", "name": "raw denoise nind", "task": "rawdenoise", "license": "GPL-3.0",
     "sha256": "445e009ba9664ff65cf9d57f44a2a93272c6fcf3b876498b50c8bddc432940e8", "size": 57700134},
    {"id": "denoise-nind", "name": "denoise nind", "task": "denoise", "license": "GPL-3.0",
     "sha256": "e5de1f541a3b429599444e4b99b505bd984f44d7cb9ed1e23d1187bd910eb988", "size": 55008210},
    {"id": "upscale-realplksr", "name": "upscale realplksr", "task": "upscale", "license": "MIT",
     "sha256": "175898960bfe32bb0b6d9f44aee031ef55457d5b28a66f9e33849c25e838e06e", "size": 54935127},
]
MODEL_OF_TASK = {m["task"]: m["id"] for m in MODELS}

# memory a task needs, in MB: the model's peak (measured, P10a: denoise 1.9 GB with its 768 px tile, upscale 1.8 GB,
# raw denoise 0.5 GB) and the buffers per megapixel of the photo (float RGBA input and output, sensor data)
MEM_BASE_MB = {"render": 500, "export": 500, "rawdenoise": 700, "denoise": 2000, "upscale": 1900}
MEM_PER_MP_MB = {"render": 30, "export": 40, "rawdenoise": 20, "denoise": 40, "upscale": 50}
# seconds per megapixel before the NAS was measured: the build workspace numbers (x86_64, 4 vCPU, P10a), only so that
# a first estimate is not empty; replaced by the NAS's own benchmark
DEFAULT_RATE = {"denoise": 11.2, "upscale": 191.0, "rawdenoise": 2.0, "export": 0.15, "render": 0.08}


def models_dir() -> Path:
    return Path(os.environ.get("LPL_AI_MODELS_DIR", str(config.data_dir / "ai-models")))


def engine_dir() -> Path:
    return Path(os.environ.get("LPL_ENGINE_DIR", "/opt/dtb-engine"))


def worker_cmd() -> Optional[List[str]]:
    """The engine's worker program as a command, or None. LPL_ENGINE_CMD (tests: a fake engine) wins."""
    fake = os.environ.get("LPL_ENGINE_CMD", "").strip()
    if fake:
        return fake.split()
    p = engine_dir() / "bin" / "dtb-worker"
    return [str(p)] if p.is_file() else None


_polite: Optional[List[str]] = None


def polite() -> List[str]:
    """What goes before the engine's command for a job: lowest CPU priority (nice 19, and the idle scheduling class
    where the container allows it) and idle disk priority. The engine takes most of the cores for minutes or hours;
    without this the library itself (photo lists, previews) crawled on the NAS while a job ran. LPL_NAS_POLITE=0
    turns it off. The programs run the engine in their own place (exec), so its process id and Stop are unchanged."""
    global _polite
    if _polite is None:
        pre: List[str] = []
        if os.environ.get("LPL_NAS_POLITE", "1") != "0":
            for name, args in (("nice", ["-n", "19"]), ("ionice", ["-c", "3"]), ("chrt", ["-i", "0"])):
                exe = shutil.which(name)
                if not exe:
                    continue
                try:  # tried once: a container may refuse one of them
                    if subprocess.run([exe] + args + ["true"], capture_output=True, timeout=10).returncode == 0:
                        pre += [exe] + args
                except (OSError, subprocess.SubprocessError):
                    pass
        _polite = pre
    return list(_polite)


_engine_version: Dict[str, Any] = {}


def engine_info() -> Optional[Dict[str, Any]]:
    try:
        info = json.loads((engine_dir() / "VERSION.json").read_text())
    except (OSError, ValueError):
        return None
    # the release engine-linux-04477d32-fc2b2cf8a17b wrote "darktable" as its version (a parsing slip in its pack
    # script): ask the engine itself once
    if info.get("darktable_version") in (None, "", "darktable"):
        if "v" not in _engine_version:
            _engine_version["v"] = None
            cmd = worker_cmd()
            if cmd:
                try:
                    p = subprocess.run(cmd + _common_args(), input='{"task":"info"}', capture_output=True, text=True, timeout=120)
                    for line in p.stdout.splitlines():
                        e = json.loads(line) if line.startswith("{") else {}
                        if e.get("event") == "start":
                            _engine_version["v"] = (e.get("engine") or {}).get("darktable_version")
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
        info["darktable_version"] = _engine_version.get("v")
    return info


# ---------------------------------------------------------------- settings
DEFAULTS = {"enabled": True, "cores": None, "auto_render": "no_pc", "auto_since": None, "ai_enabled": False}


def settings() -> Dict[str, Any]:
    try:
        s = json.loads(db.get_setting("nas_worker") or "{}")
    except ValueError:
        s = {}
    return {**DEFAULTS, **(s if isinstance(s, dict) else {})}


def set_settings(body: Dict[str, Any]) -> Dict[str, Any]:
    s = settings()
    if "enabled" in body:
        s["enabled"] = bool(body["enabled"])
    if "cores" in body:
        v = body["cores"]
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1 or v > 256):
            raise ValueError("cores: a number from 1, or null (all but one)")
        s["cores"] = v
    if "auto_render" in body:
        if body["auto_render"] not in ("off", "no_pc", "always"):
            raise ValueError("auto_render: off, no_pc or always")
        if body["auto_render"] != "off" and s["auto_render"] == "off":
            s["auto_since"] = time.time()  # only edits from now on: not the whole library's backlog
        s["auto_render"] = body["auto_render"]
    if "ai_enabled" in body:
        s["ai_enabled"] = bool(body["ai_enabled"])
    if s["auto_since"] is None:
        s["auto_since"] = time.time()
    db.set_setting("nas_worker", json.dumps(s))
    return s


def cpu_count() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def threads() -> int:
    c = settings()["cores"]
    n = cpu_count()
    return max(1, min(n, c)) if c else max(1, n - 1)


# ---------------------------------------------------------------- memory
def memory() -> Dict[str, Optional[int]]:
    """Bytes: the machine's total and available memory, and the container's limit when one is set (cgroup)."""
    total = avail = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            if k == "MemTotal":
                total = int(v.split()[0]) * 1024
            elif k == "MemAvailable":
                avail = int(v.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    limit = None
    for f in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            t = Path(f).read_text().strip()
            if t and t != "max" and int(t) < (1 << 60):
                limit = int(t)
                break
        except (OSError, ValueError):
            continue
    if limit is not None:
        used = None
        for f in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
            try:
                used = int(Path(f).read_text().strip())
                break
            except (OSError, ValueError):
                continue
        room = limit - (used or 0)
        avail = room if avail is None else min(avail, room)
    return {"total": total, "available": avail, "limit": limit}


def need_mb(kind: str, mp: float) -> int:
    b = bench()
    base = MEM_BASE_MB[kind]
    measured = (b.get("peak_mb") or {}).get(kind) if b else None
    if measured:
        base = max(base, int(measured))
    return int(base + MEM_PER_MP_MB[kind] * max(mp, 1.0))


# ---------------------------------------------------------------- benchmark and estimates
def bench() -> Optional[Dict[str, Any]]:
    try:
        return json.loads(db.get_setting("nas_bench") or "null")
    except ValueError:
        return None


def rates() -> Dict[str, float]:
    """Seconds per megapixel per task: the NAS's own benchmark where it measured the task, else DEFAULT_RATE."""
    r = dict(DEFAULT_RATE)
    b = bench()
    if b:
        r.update({k: v for k, v in (b.get("s_per_mp") or {}).items() if isinstance(v, (int, float)) and v > 0})
    r.update(learned())
    return r


def learned() -> Dict[str, float]:
    """Seconds per megapixel of the AI tasks as the NAS's real jobs took them (whole photos). They win over the
    benchmark, whose 1 MP raw denoise crop pays a fixed cost (CI: 2.3 s/MP in the benchmark, 0.9 s/MP on a whole
    10 MP sensor)."""
    try:
        d = json.loads(db.get_setting("nas_learned") or "{}")
    except ValueError:
        d = {}
    return {k: v for k, v in d.items() if k in AI_KINDS and isinstance(v, (int, float)) and v > 0}


def learn(kind: str, result: Dict[str, Any]) -> None:
    """A finished AI photo: its model time per input megapixel, averaged with what was learned before."""
    try:
        mp = float(result.get("input_mpix") or 0)
        secs = float(result.get("total_ms") or result.get("run_ms") or 0) / 1000.0
    except (TypeError, ValueError):
        return
    if kind not in AI_KINDS or mp < 1.0 or secs <= 0:
        return  # small pictures cost whole tiles: they say little per megapixel
    d = learned()
    v = secs / mp
    d[kind] = round(v if kind not in d else 0.7 * d[kind] + 0.3 * v, 4)
    db.set_setting("nas_learned", json.dumps(d))


_raw_mp: Dict[str, float] = {}


def _sensor_mp(row) -> Optional[float]:
    """A RAW's size as darktable processes it (rawpy reads it without decoding). The library's width and height of a
    RAW can be those of its embedded preview (CI: mire1.cr2 listed as about 2.5 MP, 10.3 MP in darktable), which made
    a denoise estimate 3x short."""
    from .config import RAW_EXTS
    if (row["ext"] or "").lower() not in RAW_EXTS:
        return None
    if row["relpath"] in _raw_mp:
        return _raw_mp[row["relpath"]]
    mp = None
    try:
        import rawpy
        from . import scanner
        with rawpy.imread(str(scanner.abs_of(row["relpath"]))) as r:
            mp = r.sizes.width * r.sizes.height / 1e6 or None
    except Exception:  # noqa: BLE001 - no rawpy on this platform, a file rawpy cannot read: the library's size
        mp = None
    _raw_mp[row["relpath"]] = mp
    return mp


def _mp(row, kind: str, options: Dict[str, Any]) -> float:
    w, h = (row["width"] or 0), (row["height"] or 0)
    mp = (w * h) / 1e6 if w and h else 24.0  # unknown size: a common sensor
    mp = _sensor_mp(row) or mp
    if kind == "render":
        mp = min(mp, (RENDER_SIZE * RENDER_SIZE * 0.67) / 1e6)
    return mp


def estimate(kind: str, ids: List[int], options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """About how long a job takes on the NAS, and whether its memory is enough for the largest photo."""
    options = options or {}
    rows = _rows(ids)
    r = rates()
    secs = 0.0
    biggest = 0.0
    for row in rows:
        mp = _mp(row, kind, options)
        biggest = max(biggest, mp)
        if kind == "export":
            secs += 1.5 + r["export"] * mp  # the pipe on the whole photo
        elif kind == "render":
            secs += 1.0 + r["render"] * mp
        else:
            secs += 3.0 + r[kind] * mp
    measured = bool(bench())
    mem = memory()
    need = need_mb(kind, biggest) if rows else 0
    out = {"kind": kind, "photos": len(rows), "seconds": round(secs), "measured": measured,
           "text": about(secs), "need_mb": need, "available_mb": (mem["available"] // (1 << 20)) if mem["available"] else None}
    if rows and mem["available"] and need > mem["available"] / (1 << 20):
        out["refuse"] = ("The NAS has %.1f GB of memory free; %s of a %.0f MP photo needs about %.1f GB. Close other "
                         "apps on the NAS, give the container more memory, or run it on a PC."
                         % (mem["available"] / (1 << 30), LABEL[kind], biggest, need / 1024))
    return out


LABEL = {"render": "rendering a preview", "export": "an export", "rawdenoise": "AI raw denoise",
         "denoise": "AI denoise", "upscale": "AI upscale"}


def about(secs: float) -> str:
    if secs < 90:
        return "about %d s" % max(1, round(secs))
    if secs < 90 * 60:
        return "about %d min" % round(secs / 60)
    return "about %.1f h" % (secs / 3600)


def _rows(ids: List[int]):
    if not ids:
        return []
    out = []
    c = db.conn()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        q = ",".join("?" * len(part))
        out += c.execute("SELECT id, relpath, filename, ext, width, height FROM photos WHERE missing=0 AND id IN (%s)" % q,
                         part).fetchall()
    by = {r["id"]: r for r in out}
    return [by[i] for i in ids if i in by]


# ---------------------------------------------------------------- AI models: download, install, delete
_dl: Dict[str, Dict[str, Any]] = {}   # model id -> {"state": "downloading"|"installing"|"failed", "done", "total", "error"}
_dl_lock = threading.Lock()


def _du(p: Path) -> int:
    n = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                n += f.stat().st_size
        except OSError:
            pass
    return n


def models() -> List[Dict[str, Any]]:
    out = []
    for m in MODELS:
        d = models_dir() / m["id"]
        installed = (d / "config.json").is_file()
        with _dl_lock:
            st = dict(_dl.get(m["id"]) or {})
        out.append({**m, "installed": installed, "installed_bytes": _du(d) if installed else 0, **({"download": st} if st else {})})
    return out


def installed_tasks() -> List[str]:
    return [m["task"] for m in models() if m["installed"]]


def start_download(mid: str) -> None:
    m = next((x for x in MODELS if x["id"] == mid), None)
    if m is None:
        raise KeyError(mid)
    if not settings()["ai_enabled"]:
        raise PermissionError("AI on the NAS is off: turn it on first (Settings › AI on the NAS)")
    with _dl_lock:
        if (_dl.get(mid) or {}).get("state") in ("downloading", "installing"):
            return
        _dl[mid] = {"state": "downloading", "done": 0, "total": m["size"]}
    threading.Thread(target=_download, args=(m,), name="nas-model-" + mid, daemon=True).start()


def _download(m: Dict[str, Any]) -> None:
    import hashlib
    import urllib.request
    mid = m["id"]
    tmpdir = models_dir() / ".downloads"
    tmpdir.mkdir(parents=True, exist_ok=True)
    f = tmpdir / (mid + ".dtmodel")
    part = tmpdir / (mid + ".dtmodel.part")
    try:
        h = hashlib.sha256()
        with urllib.request.urlopen("%s/%s.dtmodel" % (MODELS_RELEASE, mid), timeout=60) as r, open(part, "wb") as out:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                out.write(b)
                h.update(b)
                with _dl_lock:
                    _dl[mid]["done"] += len(b)
        if h.hexdigest() != m["sha256"]:
            raise ValueError("checksum mismatch: the download is not the file darktable-ai lists (sha256 %s)" % h.hexdigest()[:16])
        os.replace(part, f)
        with _dl_lock:
            _dl[mid]["state"] = "installing"
        install([str(f)])
        with _dl_lock:
            _dl.pop(mid, None)
    except Exception as e:  # noqa: BLE001 - every reason goes to the settings page
        log.warning("model %s: %s", mid, e)
        with _dl_lock:
            _dl[mid] = {"state": "failed", "error": str(e)}
    finally:
        for p in (part, f):
            try:
                p.unlink()
            except OSError:
                pass


def install(files: List[str]) -> Dict[str, Any]:
    """darktable's own installer, through the engine's worker (task install)."""
    cmd = worker_cmd()
    if not cmd:
        raise RuntimeError(unavailable_reason() or "no engine")
    models_dir().mkdir(parents=True, exist_ok=True)
    p = subprocess.run(cmd + _common_args(), input=json.dumps({"task": "install", "files": files}),
                       capture_output=True, text=True, timeout=1800)
    events = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
    bad = [e for e in events if e.get("event") == "failed"]
    if p.returncode != 0 or bad:
        raise RuntimeError("install failed: %s" % ((bad[0].get("error") if bad else p.stderr[-300:]) or p.returncode))
    _refresh_caps()
    return {"installed": len(files)}


def delete_model(mid: str) -> None:
    if mid not in {m["id"] for m in MODELS}:
        raise KeyError(mid)
    d = models_dir() / mid
    if d.is_dir():
        shutil.rmtree(d)
    _refresh_caps()


# ---------------------------------------------------------------- the device "NAS"
def unavailable_reason() -> Optional[str]:
    if config.multi_root:
        return "LPL runs on a PC here (local or host mode): the NAS worker is for the NAS server"
    if os.environ.get("LPL_NAS_WORKER", "1") == "0":
        return "turned off by LPL_NAS_WORKER=0"
    if not worker_cmd():
        return ("this image has no darktable engine for this platform (%s): the NAS cannot render or process; "
                "PCs still can" % os.uname().machine)
    if not settings()["enabled"]:
        return "turned off in Settings › The NAS as a worker"
    return None


def caps() -> List[str]:
    if unavailable_reason():
        return []
    out = ["render", "export"]
    if settings()["ai_enabled"]:
        have = set(installed_tasks())
        out += [CAP_OF[t] for t in AI_KINDS if t in have]
    return out


_caps_cache: List[str] = []


def _refresh_caps() -> None:
    global _caps_cache
    _caps_cache = caps()


# ---------------------------------------------------------------- what the NAS's darktable needs to render an edit
# 19 Dec 2026: Tom's black-and-white edits came out in colour from the NAS. Two causes: the engine had no LUT folder
# (lut 3D found no file and passed the colours through), and an edit that uses a module this darktable lacks was
# rendered without it, silently. Now the LUT folder LPL keeps (R19) is laid out for the engine and named in its
# darktablerc, and a photo whose edit needs a module the engine lacks is not rendered on the NAS: it fails with the
# module's name, and "render on a PC" can take it.
LUT_KEY = "plugins/darkroom/lut3d/def_path"
_modules_cache: Dict[str, Any] = {}


def engine_modules() -> Optional[set]:
    """The processing modules the engine has (its plugins/lib<op>.so), or None when it cannot tell."""
    d = engine_dir() / "lib" / "darktable" / "plugins"
    try:
        key = d.stat().st_mtime
    except OSError:
        return None
    if _modules_cache.get("key") != key:
        mods = set()
        for f in d.iterdir():
            n = f.name
            if n.startswith("lib") and (n.endswith(".so") or ".so." in n):
                mods.add(n[3:].split(".so")[0])
        _modules_cache.update(key=key, mods=mods or None)
    return _modules_cache.get("mods")


def edit_modules(xmp_text: Optional[str]) -> set:
    """The modules an edit's history turns on (empty: none, or it cannot tell)."""
    if not xmp_text:
        return set()
    from . import xmp as xmp_mod
    try:
        hist = xmp_mod.parse(xmp_text.encode("utf-8", "replace"))["history"]
    except Exception:  # noqa: BLE001
        return set()
    return {h["operation"] for h in hist if h["enabled"]}


def lacking_modules(xmp_text: Optional[str]) -> List[str]:
    """The modules the edit turns on that the engine does not have (empty: none, or it cannot tell)."""
    have = engine_modules()
    if not have or not xmp_text:
        return []
    return sorted(m for m in edit_modules(xmp_text) if m not in have)


# ---------------------------------------------------------------- spektrafilm's film data
# 19 Dec 2026, second cause of Tom's colour previews: his black-and-white look is darktable's spektrafilm (film
# emulation), and that module needs a spectral data pack that darktable downloads apart from itself (from
# github.com/darktable-org/darktable-spektrafilm, into <user data dir>/darktable/spektrafilm/packs/<lut hash>/). The
# engine on the NAS had none, so the module passed the photo through and the film's B&W never happened. LPL now
# fetches the packs the manifest lists (sha256-checked, ~8 MB) into <data>/nas-worker/xdg and runs the engine with
# XDG_DATA_HOME there. An edit that uses spektrafilm while no pack can be had fails, it is not rendered in colour.
SPEKTRA_URL = os.environ.get("LPL_SPEKTRAFILM_URL",
                             "https://raw.githubusercontent.com/darktable-org/darktable-spektrafilm/main")
SPEKTRA_RECHECK_S = 24 * 3600
_spektra: Dict[str, Any] = {"checked": 0.0, "error": None}
_spektra_lock = threading.Lock()


def engine_data_home() -> Path:
    """The engine's XDG_DATA_HOME: darktable's user data dir is <this>/darktable."""
    return config.data_dir / "nas-worker" / "xdg"


def _spektra_root() -> Path:
    return engine_data_home() / "darktable" / "spektrafilm"


def _spektra_have() -> bool:
    packs = _spektra_root() / "packs"
    try:
        return any((d / "pack.json").is_file() for d in packs.iterdir())
    except OSError:
        return False


def _fetch(url: str, timeout: float = 60) -> bytes:
    import urllib.request
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def ensure_spektrafilm() -> Optional[str]:
    """Make sure spektrafilm's data packs are where the engine looks. None when they are there, else why not.
    The manifest is read again at most once a day; a pack already there is kept when GitHub cannot be reached."""
    import hashlib
    with _spektra_lock:
        have = _spektra_have()
        if have and time.time() - _spektra["checked"] < SPEKTRA_RECHECK_S:
            return None
        try:
            manifest = json.loads(_fetch(SPEKTRA_URL + "/manifest.json").decode("utf-8"))
            packs = manifest.get("packs") or []
            if not packs:
                raise ValueError("the manifest lists no pack")
            for pk in packs:
                h = str(pk["lut_hash"]).lower()
                if not h or any(c not in "0123456789abcdef" for c in h):
                    raise ValueError("bad pack id %r" % h)
                dest = _spektra_root() / "packs" / h
                base = str(pk.get("base") or "").strip("/")
                for f in pk.get("files") or []:
                    rel = Path(str(f["path"]))
                    if rel.is_absolute() or ".." in rel.parts:
                        raise ValueError("bad file path %r" % f["path"])
                    out = dest / rel
                    if out.is_file() and out.stat().st_size == int(f.get("size", -1)):
                        continue  # sizes match: assume it is the one already checked
                    data = _fetch("%s/%s/%s" % (SPEKTRA_URL, base, rel.as_posix()), timeout=300)
                    if hashlib.sha256(data).hexdigest() != str(f["sha256"]).lower():
                        raise ValueError("%s did not match its checksum" % rel.as_posix())
                    out.parent.mkdir(parents=True, exist_ok=True)
                    tmp = out.with_name(out.name + ".part")
                    tmp.write_bytes(data)
                    os.replace(tmp, out)
                log.info("NAS: spektrafilm data pack %s ready", h)
            _spektra.update(checked=time.time(), error=None)
            return None
        except Exception as e:  # noqa: BLE001
            log.warning("NAS: spektrafilm data not fetched: %s", e)
            _spektra["checked"] = time.time() - SPEKTRA_RECHECK_S + 600  # try again in 10 minutes
            if _spektra_have():
                return None
            _spektra["error"] = str(e)
            return "darktable's film data for spektrafilm could not be downloaded to the NAS (%s)" % e


def engine_env() -> Dict[str, str]:
    d = engine_data_home()
    d.mkdir(parents=True, exist_ok=True)
    return dict(os.environ, XDG_DATA_HOME=str(d))


def lut_folder() -> Optional[Path]:
    """LPL's LUT files laid out as a folder for the engine (<data>/nas-worker/luts/<path>): each current file as a
    hard link to its stored content (a copy where links are refused); files removed in LPL go. None: no LUTs."""
    from . import luts
    try:
        rows = db.conn().execute("SELECT path, sha256 FROM lut_files WHERE deleted=0").fetchall()
    except Exception:  # noqa: BLE001
        return None
    root = config.data_dir / "nas-worker" / "luts"
    if not rows:
        return None
    want = {}
    for r in rows:
        try:
            want[luts.clean_path(r["path"])] = r["sha256"]
        except ValueError:
            continue
    for rel, sha in want.items():
        src, dst = luts.blob_path(sha), root / rel
        if not src.is_file():
            continue
        try:
            if dst.is_file() and os.path.samefile(src, dst):
                continue
        except OSError:
            pass
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".part")
        try:
            if tmp.exists():
                tmp.unlink()
            try:
                os.link(src, tmp)
            except OSError:
                shutil.copy2(src, tmp)
            os.replace(tmp, dst)
        except OSError as e:
            log.warning("LUT %s not laid out for the NAS: %s", rel, e)
    for f in [f for f in root.rglob("*") if f.is_file()]:
        if f.relative_to(root).as_posix() not in want:
            try:
                f.unlink()
            except OSError:
                pass
    return root


def set_engine_conf(key: str, value: str) -> None:
    """One key of the engine's darktablerc (<work>/config/darktablerc), which darktable reads when it starts."""
    rc = config.data_dir / "nas-worker" / "config" / "darktablerc"
    rc.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = rc.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    line = "%s=%s" % (key, value)
    out = [l for l in lines if not l.startswith(key + "=")] + [line]
    if out != lines:
        tmp = rc.with_name("darktablerc.part")
        tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
        os.replace(tmp, rc)


def prepare_engine() -> None:
    """Before a render or export: the LUT folder, named in the engine's darktablerc."""
    try:
        d = lut_folder()
        if d is not None:
            set_engine_conf(LUT_KEY, str(d))
    except Exception:  # noqa: BLE001
        log.exception("NAS: LUT folder not prepared")


def _common_args() -> List[str]:
    work = config.data_dir / "nas-worker"
    work.mkdir(parents=True, exist_ok=True)
    return ["--work", str(work), "--models", str(models_dir()), "--threads", str(threads())]


class Worker:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.prog: Optional[Dict[str, Any]] = None   # the job in hand, as state.render of a PC agent
        self.proc: Optional[subprocess.Popen] = None
        self.started = time.time()
        self.thread: Optional[threading.Thread] = None
        self.stop_flag = threading.Event()
        self.last_auto = 0.0

    # -- the device row
    def beat(self) -> None:
        reason = unavailable_reason()
        info = engine_info() or {}
        with self.lock:
            prog = dict(self.prog) if self.prog else None
        state: Dict[str, Any] = {"agent_started": self.started, "nas": True,
                                 "version": "engine %s" % (info.get("tag") or "?"),
                                 "render_with": {"cli": "darktable engine (NAS)", "version": info.get("darktable_version")}}
        if prog:
            state["render"] = prog
        if reason:
            state["render_unavailable"] = reason
        cps = caps()
        with db.write_lock:
            c = db.conn()
            c.execute("INSERT INTO agents(id,name,os,last_seen,state,caps) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                      "name=excluded.name, os=excluded.os, last_seen=excluded.last_seen, state=excluded.state, caps=excluded.caps",
                      (NAS_ID, NAS_NAME, NAS_OS, time.time(), json.dumps(state), json.dumps(cps) if cps else None))
            c.commit()

    # -- the loop
    def start(self) -> None:
        if self.thread:
            return
        with db.write_lock:  # whatever the NAS had in hand when the server stopped is queued again (at most 3 times)
            c = db.conn()
            c.execute("UPDATE jobs SET status='stopped', ended=? WHERE agent_id=? AND status='stopping'", (time.time(), NAS_ID))
            c.execute("UPDATE jobs SET status=CASE WHEN COALESCE(attempts,0)<3 THEN 'queued' ELSE 'failed' END, "
                      "ended=CASE WHEN COALESCE(attempts,0)<3 THEN NULL ELSE ? END WHERE agent_id=? AND status='taken'",
                      (time.time(), NAS_ID))
            c.commit()
        self.thread = threading.Thread(target=self.loop, name="nas-worker", daemon=True)
        self.thread.start()

    def loop(self) -> None:
        while not self.stop_flag.is_set():
            try:
                self.beat()
                if not unavailable_reason():
                    self.auto_render()
                    job = self.take()
                    if job is not None:
                        self.run(job)
                        continue
            except Exception:  # noqa: BLE001
                log.exception("NAS worker")
            self.stop_flag.wait(2.0)

    def take(self):
        with db.write_lock:
            c = db.conn()
            kinds = KINDS + ("bench",)
            j = c.execute("SELECT * FROM jobs WHERE agent_id=? AND status='queued' AND kind IN (%s) ORDER BY id LIMIT 1"
                          % ",".join("?" * len(kinds)), (NAS_ID,) + kinds).fetchone()
            if j is None:
                return None
            c.execute("UPDATE jobs SET status='taken', taken=?, attempts=COALESCE(attempts,0)+1 WHERE id=?", (time.time(), j["id"]))
            c.commit()
            return dict(j)

    # -- automatic previews after a sync (setting auto_render)
    def auto_render(self) -> None:
        now = time.time()
        if now - self.last_auto < 60:
            return
        self.last_auto = now
        s = settings()
        if s["auto_render"] == "off":
            return
        from . import api
        c = db.conn()
        delay = AUTO_RENDER_DELAY
        if s["auto_render"] == "no_pc" and any(a["id"] != NAS_ID for a in api._render_agents(c)):
            delay = AUTO_RENDER_PC_GRACE
        if c.execute("SELECT 1 FROM jobs WHERE kind='render' AND status IN ('queued','taken','stopping') AND agent_id=?",
                     (NAS_ID,)).fetchone():
            return
        rows = c.execute("SELECT id FROM photos WHERE missing=0 AND " + api.STALE_SQL + " AND xmp_mtime>? AND xmp_mtime<? "
                         "ORDER BY xmp_mtime DESC LIMIT ?", (s["auto_since"] or now, now - delay,
                                                            AUTO_RENDER_BATCH)).fetchall()
        from . import autorender
        waiting = autorender.open_render_ids(c)  # e.g. sent to the PC chosen to render new edits
        ids = [r[0] for r in rows if r[0] not in waiting]
        if ids:
            create_job("render", ids, {"auto": True})
            log.info("NAS: rendering %d previews after their sync", len(ids))

    # -- one job
    def run(self, job: Dict[str, Any]) -> None:
        if job["kind"] == "bench":
            _run_with_bench(job)
            return
        jid, kind = job["id"], job["kind"]
        payload = json.loads(job["payload"] or "{}")
        ids = [i for i in payload.get("ids") or [] if isinstance(i, int)]
        if (job.get("attempts") or 0) > 0:
            done_before = {r[0] for r in db.conn().execute("SELECT photo_id FROM nas_results WHERE job_id=? AND state='done'", (jid,))}
            ids = [i for i in ids if i not in done_before]
        prog = {"job": jid, "kind": kind, "total": len(payload.get("ids") or []), "done": 0, "failed": 0, "current": None,
                "phase": None, "fraction": 0.0, "started": time.time(), "ended": None, "stopped": False, "errors": [],
                "download_s": 0.0, "render_s": 0.0, "upload_s": 0.0, "bytes": 0, "fetched": 0, "rendered": 0,
                "lacking": [], "lacking_modules": [], "estimate_s": None}
        prog["done"] = prog["total"] - len(ids) if ids else 0
        try:
            prog["estimate_s"] = estimate(kind, ids, payload.get("options")).get("seconds")
        except Exception:  # noqa: BLE001
            pass
        with self.lock:
            self.prog = prog
        status = "failed"
        try:
            status = self._run(jid, kind, payload, ids, prog)
        except Exception as e:  # noqa: BLE001
            log.exception("NAS job %s", jid)
            prog["errors"] = (prog["errors"] + [{"photo": "-", "error": str(e)}])[-5:]
        prog.update(ended=time.time(), current=None, phase=None)
        with db.write_lock:
            c = db.conn()
            st = c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
            if st and st[0] == "stopping":
                status = "stopped"
            prog["stopped"] = status == "stopped"
            c.execute("UPDATE jobs SET status=?, ended=? WHERE id=?", (status, time.time(), jid))
            c.commit()
        self.beat()
        # the line stays on the bar for its minute: keep the last report with the device until another job starts
        with self.lock:
            self.prog = prog

    def _stopping(self, jid: int) -> bool:
        st = db.conn().execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
        return bool(st and st[0] == "stopping")

    def _run(self, jid: int, kind: str, payload: Dict[str, Any], ids: List[int], prog: Dict[str, Any]) -> str:
        from . import scanner
        cmd = worker_cmd()
        if not cmd:
            raise RuntimeError(unavailable_reason() or "no engine")
        if kind in AI_KINDS and not settings()["ai_enabled"]:
            raise RuntimeError("AI on the NAS is off (Settings › AI on the NAS)")
        rows = {r["id"]: r for r in _rows(ids)}
        options = dict(payload.get("options") or {})
        xmps = payload.get("xmps") or {}
        items = []
        tmp = config.data_dir / "nas-worker" / ("job-%d" % jid)
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        out_dir = None
        if kind == "export":
            out_dir = export_dir(payload.get("folder"), jid)
            out_dir.mkdir(parents=True, exist_ok=True)
        for pid in ids:
            r = rows.get(pid)
            if r is None:
                self._result(jid, pid, prog, False, "the photo is not in the library any more")
                continue
            src = scanner.abs_of(r["relpath"])
            xmp = xmps.get(str(pid)) or None
            xmp_text = xmp
            if not xmp:
                side = Path(str(src) + ".xmp")
                xmp = str(side) if side.is_file() else None
                if xmp:
                    try:
                        xmp_text = side.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        xmp_text = None
            if kind in ("render", "export"):
                lack = lacking_modules(xmp_text)
                if lack:  # rendered without them it would look wrong (a black-and-white edit in colour): not here
                    prog["lacking"].append(pid)
                    for m in lack:
                        if m not in prog["lacking_modules"]:
                            prog["lacking_modules"].append(m)
                    info = engine_info() or {}
                    self._result(jid, pid, prog, False, "the edit uses %s, which darktable on the NAS (%s) does not have: "
                                 "render it on a PC" % (", ".join(lack), info.get("darktable_version") or "engine"))
                    continue
                if "spektrafilm" in edit_modules(xmp_text):
                    why = ensure_spektrafilm()
                    if why:  # without its data the film look (often black and white) would be left out
                        self._result(jid, pid, prog, False, why + ": render it on a PC")
                        continue
            it = {"id": pid, "raw": str(src), "xmp": xmp}
            if kind == "render":
                it["out"] = str(tmp / ("%d.jpg" % pid))
            elif kind == "export":
                it["out_dir"] = str(out_dir)
            else:
                it["out_dir"] = str(src.parent)  # desktop's default: $(FILE_FOLDER)/$(FILE.NAME)_<task>
            items.append(it)
        if not items:
            return "failed" if prog["failed"] else "done"
        if kind in ("render", "export"):
            prepare_engine()
        if kind == "render":
            task, opts = "export", {"format": "jpeg", "quality": 90, "max_width": RENDER_SIZE, "max_height": RENDER_SIZE,
                                    "high_quality": False}
        elif kind == "export":
            task, opts = "export", _export_options(options)
        else:
            task, opts = kind, _ai_options(kind, options)
        req = {"task": task, "options": opts, "items": items}
        n_total = max(prog["total"], 1)
        base_done = prog["done"]
        p = subprocess.Popen(polite() + cmd + _common_args() + ["-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True, env=engine_env())
        with self.lock:
            self.proc = p
        err_tail: List[str] = []

        def drain():
            for line in p.stderr:
                err_tail.append(line.rstrip())
                del err_tail[:-30]
        threading.Thread(target=drain, daemon=True).start()
        stop_watch = threading.Event()

        def watch():  # Stop: the worker is asked to stop (SIGTERM), it removes its partial file
            n = 0
            while not stop_watch.wait(1.0):
                n += 1
                if n % 5 == 0:  # keep the device row fresh during a long job: it read as offline after 15 s (19 Dec 2026)
                    try:
                        self.beat()
                    except Exception:  # noqa: BLE001
                        log.exception("NAS beat")
                if self._stopping(jid) and p.poll() is None:
                    try:
                        os.killpg(p.pid, signal.SIGTERM)
                    except OSError:
                        pass
                    return
        threading.Thread(target=watch, daemon=True).start()
        p.stdin.write(json.dumps(req))
        p.stdin.close()
        t_item = time.time()
        ended = None
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            ev = e.get("event")
            if ev == "item":
                r = rows.get(e.get("id"))
                prog["current"] = r["filename"] if r else None
                t_item = time.time()
            elif ev == "progress":
                prog["phase"] = e.get("phase")
                frac = float(e.get("fraction") or 0)
                prog["item_fraction"] = frac
                prog["fraction"] = min(1.0, (base_done + e.get("index", 0) + frac) / n_total) if kind != "render" else \
                    min(1.0, (prog["done"] + prog["failed"]) / n_total)
            elif ev == "done":
                pid = e.get("id")
                prog["render_s"] += time.time() - t_item
                prog["rendered"] += 1
                try:
                    self._finish_item(jid, kind, pid, e, rows.get(pid), prog, payload)
                except Exception as x:  # noqa: BLE001
                    log.exception("NAS job %s photo %s", jid, pid)
                    self._result(jid, pid, prog, False, "the result could not be stored: %s" % x)
            elif ev == "failed":
                self._result(jid, e.get("id"), prog, False, e.get("error") or "failed")
            elif ev == "end":
                ended = e
        rc = p.wait()
        stop_watch.set()
        with self.lock:
            self.proc = None
        shutil.rmtree(tmp, ignore_errors=True)
        if rc == 3 or (ended or {}).get("state") == "cancelled":
            return "stopped"
        if rc not in (0, 1) and ended is None:
            why = "the engine stopped (exit %s)%s" % (rc, (": " + " / ".join(err_tail[-3:])) if err_tail else "")
            if rc and rc < 0:
                why = "the engine was killed (signal %d%s)" % (-rc, ", out of memory?" if -rc == 9 else "")
            prog["errors"] = (prog["errors"] + [{"photo": prog.get("current") or "-", "error": why}])[-5:]
            left = [i["id"] for i in items if not db.conn().execute(
                "SELECT 1 FROM nas_results WHERE job_id=? AND photo_id=?", (jid, i["id"])).fetchone()]
            for pid in left:
                self._result(jid, pid, prog, False, why)
        if self._stopping(jid):
            return "stopped"
        return "done" if prog["done"] or not prog["failed"] else "failed"

    def _result(self, jid: int, pid, prog: Dict[str, Any], ok: bool, error: Optional[str] = None, **kw) -> None:
        if not isinstance(pid, int):
            return
        if ok:
            prog["done"] += 1
        else:
            prog["failed"] += 1
            r = _rows([pid])
            prog["errors"] = (prog["errors"] + [{"photo": r[0]["filename"] if r else pid, "photo_id": pid, "error": error}])[-5:]
        n_total = max(prog["total"], 1)
        prog["fraction"] = min(1.0, (prog["done"] + prog["failed"]) / n_total)
        with db.write_lock:
            c = db.conn()
            c.execute("INSERT INTO nas_results(job_id,photo_id,state,error,out_path,new_photo_id,export_id,seconds,ended) "
                      "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(job_id,photo_id) DO UPDATE SET state=excluded.state, "
                      "error=excluded.error, out_path=excluded.out_path, new_photo_id=excluded.new_photo_id, "
                      "export_id=excluded.export_id, seconds=excluded.seconds, ended=excluded.ended",
                      (jid, pid, "done" if ok else "failed", error, kw.get("out_path"), kw.get("new_photo_id"),
                       kw.get("export_id"), kw.get("seconds"), time.time()))
            c.commit()

    def _finish_item(self, jid: int, kind: str, pid: int, e: Dict[str, Any], row, prog: Dict[str, Any],
                     payload: Dict[str, Any]) -> None:
        from . import api, scanner
        out = Path(e["out"])
        if kind == "render":
            api.store_preview(pid, out.read_bytes(), 0, None)
            prog["bytes"] += out.stat().st_size
            out.unlink()
            self._result(jid, pid, prog, True, seconds=e.get("seconds"))
            return
        if kind == "export" and (payload.get("options") or {}).get("for_compare"):
            # a picture for "same result on every device" (sameness.py): not one of the photo's exports
            self._result(jid, pid, prog, True, out_path=str(out), seconds=e.get("seconds"))
            return
        if kind == "export":
            from . import exports
            with db.write_lock:
                cur = db.conn().execute(
                    "INSERT INTO photo_exports(photo_id,version,path,name,size,format,created,agent) VALUES(?,?,?,?,?,?,?,?)",
                    (pid, 0, exports.shown(out), out.name, out.stat().st_size,
                     exports.FORMATS.get(out.suffix.lstrip(".").lower(), "jpeg"), time.time(), NAS_ID))
                db.conn().commit()
            self._result(jid, pid, prog, True, out_path=str(out), export_id=cur.lastrowid, seconds=e.get("seconds"))
            return
        learn(kind, e.get("result") or {})
        # a result next to the source: indexed now, recorded as made from it
        ids = scanner.index_paths([out])
        new_id = ids.get(scanner.rel_of(out))
        if new_id:
            with db.write_lock:
                db.conn().execute("INSERT OR REPLACE INTO nas_derived(photo_id,source_id,task,job_id,created) VALUES(?,?,?,?,?)",
                                  (new_id, pid, kind, jid, time.time()))
                db.conn().commit()
        self._result(jid, pid, prog, True, out_path=str(out), new_photo_id=new_id, seconds=e.get("seconds"))


def _export_options(o: Dict[str, Any]) -> Dict[str, Any]:
    fmt = o.get("format", "jpeg")
    if fmt not in ("jpeg", "png", "tiff", "webp"):
        raise ValueError("format: jpeg, png, tiff or webp")
    out: Dict[str, Any] = {"format": fmt}
    size = o.get("size")
    if size:
        out["max_width"] = out["max_height"] = int(size)
    if fmt in ("jpeg", "webp"):
        out["quality"] = int(o.get("quality") or 95)
    if fmt in ("png", "tiff") and o.get("bit_depth"):
        out["bit_depth"] = int(o["bit_depth"])
    if o.get("profile") in ("image", "srgb", "adobergb", "displayp3"):
        out["profile"] = o["profile"]
    return out


def _ai_options(kind: str, o: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "strength" in o:
        out["strength"] = float(o["strength"])
    if kind == "upscale":
        out["scale"] = int(o.get("scale") or 2)
    if kind != "rawdenoise" and o.get("bit_depth") in (8, 16, 32):
        out["bit_depth"] = o["bit_depth"]
    return out


def export_dir(folder: Optional[str], jid: int) -> Path:
    """Where an export job writes: the folder the user picked (absolute, or relative to the data folder's exports/),
    default <data>/exports/nas-<job>/. Never outside the data folder or the library."""
    base = config.data_dir / "exports"
    if not folder:
        return base / ("nas-%d" % jid)
    p = Path(folder)
    p = (p if p.is_absolute() else base / p).resolve()
    roots = [config.data_dir.resolve(), config.photo_root.resolve()]
    if not any(p == r or r in p.parents for r in roots):
        raise ValueError("the export folder must be inside the data folder or the library")
    return p


# ---------------------------------------------------------------- jobs
def check_job(kind: str, ids: List[int], options: Dict[str, Any]) -> Dict[str, Any]:
    """What would refuse the job now: the NAS cannot, AI is off or its model is missing, the memory is too small."""
    if kind not in KINDS:
        raise ValueError("unknown kind: one of %s" % ", ".join(KINDS))
    why = unavailable_reason()
    if why:
        return {"refuse": "The NAS cannot do this: " + why + "."}
    if kind in AI_KINDS:
        if not settings()["ai_enabled"]:
            return {"refuse": "AI on the NAS is off. Turn it on in Settings › AI on the NAS and download the models."}
        if kind not in installed_tasks():
            return {"refuse": "The %s model is not on the NAS: download it in Settings › AI on the NAS." % MODEL_OF_TASK[kind]}
    if kind == "export":
        _export_options(options)
    return estimate(kind, ids, options)


def create_job(kind: str, ids: List[int], payload_extra: Optional[Dict[str, Any]] = None,
               xmps: Optional[Dict[int, str]] = None) -> int:
    payload: Dict[str, Any] = {"ids": ids, **(payload_extra or {})}
    with db.write_lock:
        c = db.conn()
        jid = c.execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                        (NAS_ID, kind, json.dumps(payload), time.time())).lastrowid
        if xmps:  # the phone's newer edits, kept with the job
            d = config.data_dir / "nas-worker" / "xmps" / str(jid)
            d.mkdir(parents=True, exist_ok=True)
            paths = {}
            for pid, text in xmps.items():
                f = d / ("%d.xmp" % pid)
                f.write_text(text, encoding="utf-8")
                paths[str(pid)] = str(f)
            payload["xmps"] = paths
            c.execute("UPDATE jobs SET payload=? WHERE id=?", (json.dumps(payload), jid))
        c.commit()
    return jid


def job_state(jid: int) -> Optional[Dict[str, Any]]:
    c = db.conn()
    j = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not j or j["agent_id"] != NAS_ID:
        return None
    payload = json.loads(j["payload"] or "{}")
    prog = None
    with worker.lock:
        if worker.prog and worker.prog.get("job") == jid:
            prog = dict(worker.prog)
    results = []
    for r in c.execute("SELECT * FROM nas_results WHERE job_id=? ORDER BY ended", (jid,)):
        x = {"photo_id": r["photo_id"], "state": r["state"], "error": r["error"], "seconds": r["seconds"]}
        if r["out_path"] and r["state"] == "done":
            p = Path(r["out_path"])
            x.update(name=p.name, size=p.stat().st_size if p.is_file() else None, has_file=p.is_file())
            if r["new_photo_id"]:
                x["new_photo_id"] = r["new_photo_id"]
            if r["export_id"]:
                x["export_id"] = r["export_id"]
        results.append(x)
    ids = payload.get("ids") or []
    done = sum(1 for r in results if r["state"] == "done")
    failed = sum(1 for r in results if r["state"] == "failed")
    fraction = (prog or {}).get("fraction")
    if fraction is None:
        fraction = 1.0 if j["status"] == "done" else (done + failed) / max(len(ids), 1)
    out = {"id": jid, "kind": j["kind"], "status": j["status"], "created": j["created"], "taken": j["taken"],
           "ended": j["ended"], "total": len(ids), "done": done, "failed": failed, "fraction": round(fraction, 4),
           "phase": (prog or {}).get("phase"), "current": (prog or {}).get("current"),
           "estimate_s": (prog or {}).get("estimate_s"), "options": payload.get("options") or {},
           "ids": ids, "results": results}
    if j["kind"] == "export":
        out["folder"] = str(export_dir(payload.get("folder"), jid))
    return out


def result_file(jid: int, pid: int) -> Optional[Path]:
    r = db.conn().execute("SELECT out_path FROM nas_results WHERE job_id=? AND photo_id=? AND state='done'", (jid, pid)).fetchone()
    if not r or not r["out_path"]:
        return None
    p = Path(r["out_path"])
    return p if p.is_file() else None


def retry(jid: int) -> Optional[int]:
    """A new job for the photos of an ended job that failed or were never reached."""
    c = db.conn()
    j = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not j or j["agent_id"] != NAS_ID:
        raise KeyError(jid)
    if j["status"] in ("queued", "taken", "stopping"):
        raise ValueError("the job has not ended")
    payload = json.loads(j["payload"] or "{}")
    done = {r[0] for r in c.execute("SELECT photo_id FROM nas_results WHERE job_id=? AND state='done'", (jid,))}
    left = [i for i in payload.get("ids") or [] if i not in done]
    if not left:
        return None
    extra = {k: v for k, v in payload.items() if k not in ("ids", "xmps")}
    xmps = {}
    for k, v in (payload.get("xmps") or {}).items():
        try:
            if int(k) in left:
                xmps[int(k)] = Path(v).read_text(encoding="utf-8")
        except (OSError, ValueError):
            pass
    extra["retry_of"] = jid
    return create_job(j["kind"], left, extra, xmps or None)


def derived_of(pid: int) -> List[Dict[str, Any]]:
    """Results the NAS made from this photo (rows of nas_derived), for the versions list."""
    rows = db.conn().execute("SELECT d.photo_id, d.task, d.created, p.filename, p.relpath FROM nas_derived d JOIN photos p "
                             "ON p.id=d.photo_id WHERE d.source_id=? AND p.missing=0 ORDER BY d.created", (pid,)).fetchall()
    return [{"photo_id": r["photo_id"], "task": r["task"], "created": r["created"], "filename": r["filename"]} for r in rows]


def source_of(pid: int) -> Optional[Dict[str, Any]]:
    r = db.conn().execute("SELECT d.source_id, d.task, p.filename FROM nas_derived d JOIN photos p ON p.id=d.source_id "
                          "WHERE d.photo_id=?", (pid,)).fetchone()
    return {"photo_id": r["source_id"], "task": r["task"], "filename": r["filename"]} if r else None


# ---------------------------------------------------------------- benchmark
def queue_bench() -> int:
    """A small benchmark job: the phone benchmark's tasks (RGB denoise, 2x upscale, raw denoise of a 1 MP crop) and a
    1920 px export, on a raw of the library when there is one."""
    from .config import RAW_EXTS
    c = db.conn()
    q = ",".join("?" * len(RAW_EXTS))
    r = c.execute("SELECT id FROM photos WHERE missing=0 AND lower(ext) IN (%s) ORDER BY id DESC LIMIT 1" % q,
                  sorted(RAW_EXTS)).fetchone()
    return create_job("bench", [r[0]] if r else [], {})


def run_bench(job: Dict[str, Any]) -> str:
    from . import scanner
    payload = json.loads(job["payload"] or "{}")
    rows = _rows(payload.get("ids") or [])
    items = [{"id": r["id"], "raw": str(scanner.abs_of(r["relpath"]))} for r in rows]
    cmd = worker_cmd()
    t0 = time.time()
    p = subprocess.run(polite() + cmd + _common_args() + ["-"], input=json.dumps({"task": "bench", "items": items}),
                       capture_output=True, text=True, timeout=7200)
    res = None
    for line in p.stdout.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("event") == "bench":
            res = e.get("results") or {}
    if res is None:
        raise RuntimeError("the benchmark gave no result (exit %s)" % p.returncode)
    s_per_mp: Dict[str, float] = {}
    peak: Dict[str, float] = {}

    def take(task, key="run_ms_per_mpix"):
        x = (res.get(task) or {})
        r = x.get("result") or {}
        v = r.get(key) or r.get("run_ms_per_input_mpix") or r.get("run_ms_per_mpix")
        if x.get("ok") and v:
            s_per_mp[task] = round(v / 1000.0, 3)
            if r.get("peak_rss_mb"):
                peak[task] = r["peak_rss_mb"]
    take("denoise")
    take("upscale", "run_ms_per_input_mpix")
    take("rawdenoise")
    ex = res.get("export_1920") or {}
    if ex.get("ok"):
        img = ex.get("image") or {}
        mp = (img.get("width") or 0) * (img.get("height") or 0) / 1e6
        if mp:
            s_per_mp["export"] = round(ex["seconds"] / mp, 4)
            s_per_mp["render"] = round(ex["seconds"] / mp * 0.6, 4)  # previews: high_quality off, processed near 1920 px
    b = {"measured": time.time(), "seconds": round(time.time() - t0, 1), "cpus": cpu_count(), "threads": threads(),
         "s_per_mp": s_per_mp, "peak_mb": peak, "memory": memory(), "engine": (engine_info() or {}).get("tag"),
         "raw": rows[0]["filename"] if rows else None, "raw_bench": res}
    db.set_setting("nas_bench", json.dumps(b))
    return "done"


worker = Worker()


def _run_with_bench(job: Dict[str, Any]) -> None:
    jid = job["id"]
    status = "failed"
    prog = {"job": jid, "kind": "bench", "total": 1, "done": 0, "failed": 0, "current": "benchmark", "phase": "bench",
            "fraction": 0.0, "started": time.time(), "ended": None, "stopped": False, "errors": []}
    with worker.lock:
        worker.prog = prog
    try:
        status = run_bench(job)
        prog["done"] = 1
    except Exception as e:  # noqa: BLE001
        prog["failed"] = 1
        prog["errors"] = [{"photo": "benchmark", "error": str(e)}]
    prog.update(ended=time.time(), fraction=1.0, current=None)
    with db.write_lock:
        db.conn().execute("UPDATE jobs SET status=?, ended=? WHERE id=?", (status, time.time(), jid))
        db.conn().commit()


def start_background() -> None:
    if config.multi_root or os.environ.get("LPL_NAS_WORKER", "1") == "0":
        return
    worker.start()


# ---------------------------------------------------------------- HTTP API (web app and phone; LPL contract R22)
from fastapi import APIRouter, Body, HTTPException  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402

router = APIRouter()


def _ids_of(body: Dict[str, Any]) -> List[int]:
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, "ids: a list of photo ids")
    out = []
    for i in ids:
        if isinstance(i, bool) or not isinstance(i, int):
            raise HTTPException(400, "ids: whole numbers")
        if i not in out:
            out.append(i)
    if len(out) > MAX_IDS:
        raise HTTPException(400, "at most %d photos in one job" % MAX_IDS)
    return out


@router.get("/api/nas")
def nas_info():
    """What the NAS can do: engine, caps, settings, memory, benchmark, models, the job in hand."""
    s = settings()
    with worker.lock:
        prog = dict(worker.prog) if worker.prog else None
    b = bench()
    return {"available": unavailable_reason() is None, "reason": unavailable_reason(), "engine": engine_info(),
            "caps": caps(), "settings": s, "cpus": cpu_count(), "threads": threads(), "memory": memory(),
            "bench": {k: v for k, v in (b or {}).items() if k != "raw_bench"} or None,
            "rates": rates(), "models": models(), "models_dir": str(models_dir()), "job": prog,
            "kinds": list(KINDS)}


@router.put("/api/nas/settings")
def nas_settings(body: Dict[str, Any] = Body(...)):
    try:
        s = set_settings(body)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _refresh_caps()
    worker.beat()
    return {"settings": s, "caps": caps()}


@router.post("/api/nas/models/{mid}/download")
def nas_model_download(mid: str):
    try:
        start_download(mid)
    except KeyError:
        raise HTTPException(404, "unknown model")
    except PermissionError as e:
        raise HTTPException(409, str(e))
    if not worker_cmd():
        raise HTTPException(409, unavailable_reason() or "no engine")
    return {"ok": True}


@router.delete("/api/nas/models/{mid}")
def nas_model_delete(mid: str):
    try:
        delete_model(mid)
    except KeyError:
        raise HTTPException(404, "unknown model")
    worker.beat()
    return {"ok": True}


@router.post("/api/nas/bench")
def nas_bench():
    if unavailable_reason():
        raise HTTPException(409, unavailable_reason())
    return {"id": queue_bench()}


@router.post("/api/nas/estimate")
def nas_estimate(body: Dict[str, Any] = Body(...)):
    """{kind, ids, options} -> {seconds, text ("about N min"), measured, need_mb, available_mb, refuse?}"""
    try:
        return check_job(str(body.get("kind")), _ids_of(body), body.get("options") or {})
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/nas/jobs")
def nas_job_create(body: Dict[str, Any] = Body(...)):
    """A job for the NAS: {kind: render | rawdenoise | denoise | upscale | export, ids: [photo ids],
    options: {...}, folder: export folder (export only), xmps: {"<id>": "<XMP text>"} (the phone's newer edit of a
    photo: used instead of the sidecar on the NAS, which is not changed), agent: the asking device's id}.
    409 {"error": "refused", "message"} when the NAS cannot (off, no engine, AI off or model missing, too little
    memory); 200 {id, estimate}."""
    kind = str(body.get("kind"))
    ids = _ids_of(body)
    options = body.get("options") or {}
    if not isinstance(options, dict):
        raise HTTPException(400, "options: an object")
    try:
        est = check_job(kind, ids, options)
        if kind == "export":
            export_dir(body.get("folder"), 0)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if est.get("refuse"):
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": "refused", "message": est["refuse"], "estimate": est}, status_code=409)
    known = {r["id"] for r in _rows(ids)}
    missing = [i for i in ids if i not in known]
    if missing:
        raise HTTPException(404, "unknown photos: %s" % missing[:20])
    xmps: Dict[int, str] = {}
    raw_x = body.get("xmps") or {}
    if not isinstance(raw_x, dict):
        raise HTTPException(400, "xmps: an object of photo id -> XMP text")
    for k, v in raw_x.items():
        try:
            pid = int(k)
        except ValueError:
            raise HTTPException(400, "xmps: keys are photo ids")
        if pid not in ids or not isinstance(v, str) or "<x:xmpmeta" not in v[:4096] and "<?xpacket" not in v[:200]:
            raise HTTPException(400, "xmps: photo %s: not an XMP of a photo of the job" % k)
        if len(v.encode("utf-8")) > MAX_XMP_BYTES:
            raise HTTPException(413, "xmps: photo %s: too large" % k)
        xmps[pid] = v
    extra: Dict[str, Any] = {"options": options}
    if kind == "export" and body.get("folder"):
        extra["folder"] = str(body["folder"])
    if body.get("agent"):
        extra["agent"] = str(body["agent"])[:80]
    jid = create_job(kind, ids, extra, xmps or None)
    return {"id": jid, "estimate": est}


@router.get("/api/nas/jobs")
def nas_jobs(agent: str = "", limit: int = 50):
    """The NAS's jobs, newest first (agent: only those a device asked for)."""
    rows = db.conn().execute("SELECT id, payload FROM jobs WHERE agent_id=? ORDER BY id DESC LIMIT ?",
                             (NAS_ID, max(1, min(limit, 500)))).fetchall()
    out = []
    for r in rows:
        if agent and json.loads(r["payload"] or "{}").get("agent") != agent:
            continue
        st = job_state(r["id"])
        if st:
            st.pop("results", None)
            out.append(st)
    return {"jobs": out}


@router.get("/api/nas/jobs/{jid}")
def nas_job(jid: int):
    st = job_state(jid)
    if st is None:
        raise HTTPException(404, "no such NAS job")
    return st


@router.post("/api/nas/jobs/{jid}/stop")
def nas_job_stop(jid: int):
    if job_state(jid) is None:
        raise HTTPException(404, "no such NAS job")
    from . import api
    return api.previews_render_stop(jid)


@router.post("/api/nas/jobs/{jid}/retry")
def nas_job_retry(jid: int):
    try:
        nid = retry(jid)
    except KeyError:
        raise HTTPException(404, "no such NAS job")
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"id": nid}


@router.get("/api/nas/jobs/{jid}/results/{pid}/file")
def nas_job_file(jid: int, pid: int):
    """The file a job made for a photo (DNG, TIFF or the export), as a download."""
    p = result_file(jid, pid)
    if p is None:
        raise HTTPException(404, "no file")
    return FileResponse(str(p), filename=p.name)
