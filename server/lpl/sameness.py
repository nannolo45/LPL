# SPDX-License-Identifier: GPL-3.0-or-later
"""Same result on every device (Tom, 19 Dec 2026: "how do we make sure the NAS can edit exactly 1:1 as the desktop,
phone and laptop?"). Two checks, in the Devices tab (docs/same-result.md):

1. What decides a rendering, per device, side by side with the NAS: darktable's version, the LUT files, the colour
   profiles (ICC, input and output), the watermarks and the lens database. PC agents send it as state.fingerprint
   (agent 0.3.2); the NAS's is made here (nas_fingerprint).
2. One photo rendered at full size on every device that can (the NAS and PCs with the `full` cap, the same export
   jobs as a full-size download), then compared pixel by pixel with the NAS's (or the first device's) picture.

GET  /api/sameness                      the fingerprints and the differences
POST /api/sameness/compare {photo_id, devices?}   start a comparison -> {id}
GET  /api/sameness/compare              recent comparisons
GET  /api/sameness/compare/{id}         one comparison: per device its job, picture and difference
GET  /api/sameness/compare/{id}/image/{agent}?diff=1   a device's picture (1600 px), or its difference map"""
import hashlib
import io
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response

from . import db
from .config import config

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS sameness_runs (
    id INTEGER PRIMARY KEY,
    photo_id INTEGER NOT NULL,
    cover INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    jobs TEXT NOT NULL,          -- {agent_id: job id}
    result TEXT                  -- the comparison once every job has ended: {reference, devices: {agent: {...}}}
);
"""
OPTIONS = {"format": "jpeg", "quality": 98, "for_compare": True}
SHOW_PX = 1600          # pictures and difference maps shown in the page
NOISE = 6               # a pixel differs when a channel differs by more than this (JPEG noise is below it)
FIELDS = ("darktable", "luts", "icc_in", "icc_out", "watermarks", "lensfun")
LABELS = {"darktable": "darktable version", "luts": "LUT files", "icc_in": "input colour profiles (ICC)",
          "icc_out": "output colour profiles (ICC)", "watermarks": "watermarks", "lensfun": "lens database"}


def migrate(c) -> None:
    c.executescript(SCHEMA)


# ---------------------------------------------------------------- 1. what decides a rendering
def _digest(files: Dict[str, str]) -> str:
    return hashlib.sha256("\n".join("%s\t%s" % kv for kv in sorted(files.items())).encode("utf-8")).hexdigest()


def _folder(folder: Path, content: bool = True, limit: int = 2000) -> Dict[str, Any]:
    """As the agent's file_digest: {count, digest, files: {relpath: sha256 or size}}."""
    files: Dict[str, str] = {}
    if folder.is_dir():
        for root, dirs, names in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for n in sorted(names):
                if n.startswith("."):
                    continue
                f = Path(root) / n
                try:
                    files[f.relative_to(folder).as_posix()] = (hashlib.sha256(f.read_bytes()).hexdigest() if content
                                                               else str(f.stat().st_size))
                except OSError:
                    continue
                if len(files) >= limit:
                    break
    return {"count": len(files), "digest": _digest(files), "files": files}


def _lensfun(roots: List[Path]) -> Dict[str, Any]:
    best: Dict[str, Any] = {}
    for r in roots:
        if not r.is_dir():
            continue
        for t in r.glob("**/version_*/timestamp.txt"):
            try:
                v = int(t.read_text().strip().split()[0])
            except (OSError, ValueError, IndexError):
                continue
            if v > best.get("stamp", 0):
                best = {"stamp": v, "where": str(t.parent)}
    return best


_nas_fp: Dict[str, Any] = {}


def nas_fingerprint(max_age: float = 600) -> Optional[Dict[str, Any]]:
    """The NAS engine's fingerprint (cached for max_age seconds). None without an engine."""
    from . import nasworker
    if _nas_fp.get("at", 0) > time.time() - max_age:
        return _nas_fp
    info = nasworker.engine_info()
    if info is None:
        return None
    conf = config.data_dir / "nas-worker" / "config"
    rows = db.conn().execute("SELECT path, size FROM lut_files WHERE deleted=0").fetchall() if _has_table("lut_files") else []
    luts = {r["path"]: str(r["size"]) for r in rows}
    eng = nasworker.engine_dir()
    fp = {"at": time.time(), "darktable": info.get("darktable_version"),
          "icc_in": _folder(conf / "color" / "in"), "icc_out": _folder(conf / "color" / "out"),
          "watermarks": _folder(conf / "watermarks"),
          "luts": {"count": len(luts), "digest": _digest(luts)},
          "lensfun": _lensfun([eng / "share" / "lensfun", eng / "share", conf / "lensfun"]), "opencl": None}
    _nas_fp.clear()
    _nas_fp.update(fp)
    return fp


def _has_table(name: str) -> bool:
    return db.conn().execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _value(fp: Dict[str, Any], field: str):
    """What is compared for a field: the version text, a folder's digest, the lens database's stamp."""
    v = fp.get(field)
    if field == "darktable":
        return _version_key(v)
    if field == "lensfun":
        return (v or {}).get("stamp")
    return (v or {}).get("digest") if isinstance(v, dict) else None


def _version_key(v: Optional[str]) -> Optional[str]:
    """darktable's version from what darktable-cli or the engine says: "this is darktable-cli 5.7.0+2306~g04477d32"
    and "5.7.0+2306~g04477d32" compare equal; the words around it do not count."""
    if not v:
        return None
    import re
    m = re.search(r"(\d+\.\d+(?:\.\d+)?(?:[+~\-][0-9A-Za-z.+~\-]*)?)", v)
    return m.group(1) if m else v.strip()


def _shown(fp: Dict[str, Any], field: str) -> str:
    v = fp.get(field)
    if field == "darktable":
        return _version_key(v) or "unknown"
    if field == "lensfun":
        return time.strftime("%d %b %Y", time.gmtime(v["stamp"])) if v and v.get("stamp") else "not found"
    if not isinstance(v, dict):
        return "unknown"
    n = v.get("count") or 0
    text = "none" if n == 0 else "%d file%s" % (n, "" if n == 1 else "s")
    return text + (" (%s)" % v["note"] if v.get("note") else "")


def _file_diff(ref: Dict[str, Any], other: Dict[str, Any]) -> Dict[str, List[str]]:
    a, b = (ref or {}).get("files") or {}, (other or {}).get("files") or {}
    return {"missing": sorted(k for k in a if k not in b), "extra": sorted(k for k in b if k not in a),
            "different": sorted(k for k in a if k in b and a[k] != b[k])}


def overview() -> Dict[str, Any]:
    """Per device its fingerprint shown as text, and per field whether it matches the reference (the NAS when it has
    an engine, else the first PC)."""
    from . import api, nasworker
    devs = []
    nas = nas_fingerprint()
    if nas:
        devs.append({"id": nasworker.NAS_ID, "name": nasworker.NAS_NAME, "online": True, "nas": True, "fp": nas})
    for a in api.list_agents():
        if a["id"] == nasworker.NAS_ID:
            continue
        fp = (a.get("state") or {}).get("fingerprint")
        if isinstance(fp, dict):
            devs.append({"id": a["id"], "name": a["name"] or a["id"], "online": a["online"], "nas": False, "fp": fp,
                         "phone": a.get("os") == "android"})
    ref = devs[0] if devs else None
    out = []
    for d in devs:
        rows = []
        for f in FIELDS:
            same = None if d is ref else (_value(d["fp"], f) == _value(ref["fp"], f))
            row = {"field": f, "label": LABELS[f], "text": _shown(d["fp"], f), "same": same}
            if same is False and f in ("icc_in", "icc_out", "watermarks"):
                row["files"] = _file_diff(ref["fp"].get(f), d["fp"].get(f))
            rows.append(row)
        out.append({"id": d["id"], "name": d["name"], "online": d["online"], "nas": d["nas"], "at": d["fp"].get("at"),
                    "rows": rows, "same": all(r["same"] is not False for r in rows),
                    "opencl": d["fp"].get("opencl")})
    return {"reference": ref["id"] if ref else None, "devices": out}


@router.get("/api/sameness")
def sameness():
    return overview()


# ---------------------------------------------------------------- 2. one photo on every device
def _devices(wanted: Optional[List[str]]) -> List[dict]:
    from . import download
    devs = download.full_devices()
    if wanted:
        devs = [d for d in devs if d["id"] in wanted]
    devs.sort(key=lambda d: (not d["nas"], d["name"].casefold()))
    return devs


@router.post("/api/sameness/compare")
def compare_start(body: Dict[str, Any] = Body(...)):
    from . import nasworker, versions
    pid = body.get("photo_id")
    if isinstance(pid, bool) or not isinstance(pid, int):
        raise HTTPException(400, "photo_id required")
    if db.conn().execute("SELECT 1 FROM photos WHERE id=?", (pid,)).fetchone() is None:
        raise HTTPException(404, "no such photo")
    devs = _devices(body.get("devices") if isinstance(body.get("devices"), list) else None)
    if len(devs) < 2:
        raise HTTPException(400, "fewer than two devices can render at full size now (the NAS with its engine, PCs with "
                                 "an LPL agent 0.3.0 or newer that are online)")
    n = versions.cover_of(pid)
    jobs: Dict[str, int] = {}
    xmps = None
    if n:  # the cover version's own edit, as a full-size download sends it (download.prepare_full)
        from . import scanner
        row = db.conn().execute("SELECT relpath FROM photos WHERE id=?", (pid,)).fetchone()
        sc = versions.version_path(scanner.abs_of(row["relpath"]), n)
        if sc.is_file():
            xmps = {pid: sc.read_text(encoding="utf-8", errors="replace")}
    for d in devs:
        if d["nas"]:
            jobs[d["id"]] = nasworker.create_job("export", [pid], {"options": dict(OPTIONS), "cover": n}, xmps)
    with db.write_lock:
        c = db.conn()
        for d in devs:
            if not d["nas"]:
                jobs[d["id"]] = c.execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                                          (d["id"], "export", json.dumps({"ids": [pid], "options": dict(OPTIONS), "cover": n,
                                                                          "fresh": True}), time.time())).lastrowid
        rid = c.execute("INSERT INTO sameness_runs(photo_id,cover,created,jobs) VALUES(?,?,?,?)",
                        (pid, n, time.time(), json.dumps(jobs))).lastrowid
        c.commit()
    return {"id": rid, "devices": [d["id"] for d in devs]}


def _run(rid: int):
    r = db.conn().execute("SELECT * FROM sameness_runs WHERE id=?", (rid,)).fetchone()
    if r is None:
        raise HTTPException(404, "no such comparison")
    return r


def _job_states(jobs: Dict[str, int], pid: int) -> Dict[str, Dict[str, Any]]:
    c = db.conn()
    out = {}
    for aid, jid in jobs.items():
        j = c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
        res = c.execute("SELECT state, error, out_path FROM nas_results WHERE job_id=? AND photo_id=?", (jid, pid)).fetchone()
        st = {"job": jid, "status": j["status"] if j else "gone", "state": res["state"] if res else None,
              "error": res["error"] if res else None, "path": res["out_path"] if res else None}
        if st["state"] is None and st["status"] in ("failed", "stopped", "gone"):
            st["state"], st["error"] = "failed", st["error"] or "the job %s" % st["status"]
        if st["state"] == "done" and not (st["path"] and Path(st["path"]).is_file()):
            st["state"], st["error"] = "failed", "the picture is no longer on the NAS"
        out[aid] = st
    return out


def diff_images(a_path: str, b_path: str, map_out: Optional[Path] = None) -> Dict[str, Any]:
    """How far picture b is from picture a: mean and 99.9th percentile of the largest channel difference (0-255) and
    the share of pixels that differ by more than NOISE. Pictures of different sizes are not compared pixel by pixel:
    that alone says the renderings differ (a crop, a lens correction or a scaling step). map_out: a difference map
    (black = same, brighter = more different, amplified 8x), SHOW_PX wide."""
    import numpy as np
    from PIL import Image
    with Image.open(a_path) as ia, Image.open(b_path) as ib:
        if ia.size != ib.size:
            return {"size_a": list(ia.size), "size_b": list(ib.size), "same_size": False}
        a = np.asarray(ia.convert("RGB"))
        b = np.asarray(ib.convert("RGB"))
    h = a.shape[0]
    total = 0.0
    over = 0
    hist = np.zeros(256, dtype=np.int64)
    rows = []
    for y in range(0, h, 256):  # in bands: a 24 MP picture in int16 at once is 150 MB
        d = np.abs(a[y:y + 256].astype(np.int16) - b[y:y + 256].astype(np.int16)).max(axis=2).astype(np.uint8)
        total += float(d.sum())
        over += int((d > NOISE).sum())
        hist += np.bincount(d.ravel(), minlength=256)
        if map_out is not None:
            rows.append(d)
    n = a.shape[0] * a.shape[1]
    p999 = int(np.searchsorted(np.cumsum(hist), n * 0.999))
    out = {"same_size": True, "size": [a.shape[1], a.shape[0]], "mean": round(total / n, 3), "p999": p999,
           "max": int(np.nonzero(hist)[0].max()) if hist.any() else 0, "over": round(100.0 * over / n, 4)}
    if map_out is not None:
        m = Image.fromarray(np.minimum(np.concatenate(rows).astype(np.uint16) * 8, 255).astype(np.uint8))
        m.thumbnail((SHOW_PX, SHOW_PX))
        map_out.parent.mkdir(parents=True, exist_ok=True)
        m.save(map_out, "PNG")
    return out


def verdict(d: Dict[str, Any]) -> str:
    """identical / same (JPEG noise only) / different."""
    if not d.get("same_size"):
        return "different"
    if d["over"] == 0 and d["max"] <= 2:
        return "identical"
    if d["over"] < 0.1 and d["mean"] < 1.0:
        return "same"
    return "different"


def _dir(rid: int) -> Path:
    return config.data_dir / "sameness" / str(rid)


def state_of(rid: int) -> Dict[str, Any]:
    r = _run(rid)
    jobs = json.loads(r["jobs"])
    st = _job_states(jobs, r["photo_id"])
    result = json.loads(r["result"]) if r["result"] else None
    ended = all(s["state"] in ("done", "failed") for s in st.values())
    if result is None and ended:
        done = [a for a in jobs if st[a]["state"] == "done"]  # in the order made: the NAS first
        ref = done[0] if done else None
        devs = {}
        for a in done[1:]:
            try:
                d = diff_images(st[ref]["path"], st[a]["path"], _dir(rid) / ("diff-%s.png" % _safe(a)))
                d["verdict"] = verdict(d)
            except Exception as e:  # noqa: BLE001  (a picture that cannot be read)
                d = {"error": str(e), "verdict": "error"}
            devs[a] = d
        result = {"reference": ref, "devices": devs}
        with db.write_lock:
            db.conn().execute("UPDATE sameness_runs SET result=? WHERE id=?", (json.dumps(result), rid))
            db.conn().commit()
    names = _names()
    row = db.conn().execute("SELECT filename FROM photos WHERE id=?", (r["photo_id"],)).fetchone()
    devices = []
    for a, s in st.items():
        e = {"id": a, "name": names.get(a, a), "state": s["state"] or ("rendering" if s["status"] == "taken" else "waiting"),
             "error": s["error"]}
        if result:
            e["diff"] = (result["devices"] or {}).get(a)
            e["reference"] = a == result.get("reference")
        devices.append(e)
    return {"id": rid, "photo_id": r["photo_id"], "filename": row["filename"] if row else None, "cover": r["cover"],
            "created": r["created"], "ended": result is not None, "reference": (result or {}).get("reference"),
            "devices": devices}


def _names() -> Dict[str, str]:
    return {r["id"]: (r["name"] or r["id"]) for r in db.conn().execute("SELECT id, name FROM agents")}


def _safe(aid: str) -> str:
    return hashlib.sha256(aid.encode("utf-8")).hexdigest()[:16]


@router.get("/api/sameness/compare")
def compare_list():
    rows = db.conn().execute("SELECT id FROM sameness_runs ORDER BY id DESC LIMIT 5").fetchall()
    return {"items": [state_of(r["id"]) for r in rows]}


@router.get("/api/sameness/compare/{rid}")
def compare_get(rid: int):
    return state_of(rid)


@router.get("/api/sameness/compare/{rid}/image/{aid}")
def compare_image(rid: int, aid: str, diff: int = 0):
    from PIL import Image
    r = _run(rid)
    jobs = json.loads(r["jobs"])
    if aid not in jobs:
        raise HTTPException(404, "that device is not in this comparison")
    if diff:
        p = _dir(rid) / ("diff-%s.png" % _safe(aid))
        if not p.is_file():
            raise HTTPException(404, "no difference map (the reference has none, or the comparison has not ended)")
        return Response(p.read_bytes(), media_type="image/png")
    st = _job_states({aid: jobs[aid]}, r["photo_id"])[aid]
    if st["state"] != "done":
        raise HTTPException(404, "no picture from that device")
    small = _dir(rid) / ("show-%s.jpg" % _safe(aid))
    if not small.is_file():
        with Image.open(st["path"]) as im:
            im = im.convert("RGB")
            im.thumbnail((SHOW_PX, SHOW_PX))
            small.parent.mkdir(parents=True, exist_ok=True)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            small.write_bytes(buf.getvalue())
    return Response(small.read_bytes(), media_type="image/jpeg")


# ---------------------------------------------------------------- copy a PC's profiles and watermarks to the NAS
CONF_DIRS = {"icc_in": "color/in", "icc_out": "color/out", "watermarks": "watermarks"}
CONF_MAX = 64 * 1024 * 1024


@router.post("/api/sameness/copy")
def copy_to_nas(body: Dict[str, Any] = Body(...)):
    """{from: a PC agent, what: [icc_in, icc_out, watermarks]}: that PC sends those files (job send-conf); they go to
    the NAS engine's config folder, beside what is there (nothing is removed)."""
    from . import transfers
    aid = str(body.get("from") or "")
    what = [w for w in body.get("what") or [] if w in CONF_DIRS]
    if not what:
        raise HTTPException(400, "what: icc_in, icc_out and/or watermarks")
    with db.write_lock:
        c = db.conn()
        if "send-conf" not in transfers.caps_of(c, aid):
            raise HTTPException(400, "that device cannot send them (an LPL agent 0.3.2 or newer is needed)")
        jid = c.execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                        (aid, "send-conf", json.dumps({"what": what}), time.time())).lastrowid
        c.commit()
    return {"job": jid}


def conf_target(what: str, rel: str) -> Path:
    """Where a sent file goes: <data>/nas-worker/config/<color/in|color/out|watermarks>/<rel>, never outside it."""
    if what not in CONF_DIRS:
        raise HTTPException(400, "unknown kind of file")
    base = (config.data_dir / "nas-worker" / "config" / CONF_DIRS[what]).resolve()
    parts = rel.replace("\\", "/").split("/")
    if not rel or any(x in ("", ".", "..") for x in parts) or rel.startswith("/") or ":" in rel:
        raise HTTPException(400, "path not allowed")
    p = (base / rel).resolve()
    if base not in p.parents:
        raise HTTPException(400, "path not allowed")
    return p


@router.post("/api/sameness/conf/{what}/{rel:path}")
async def conf_file(what: str, rel: str, request: Request, job: int = 0):
    c = db.conn()
    j = c.execute("SELECT agent_id, kind FROM jobs WHERE id=?", (job,)).fetchone()
    if not j or j["kind"] != "send-conf":
        raise HTTPException(404, "no such job")
    dev = getattr(request.state, "device", None)
    if dev is not None and dev.get("agent") != j["agent_id"]:
        raise HTTPException(403, "this job belongs to another device")
    data = await request.body()
    if len(data) > CONF_MAX:
        raise HTTPException(413, "file too large")
    p = conf_target(what, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(p)
    _nas_fp.clear()  # the NAS's fingerprint is made again at the next look
    return {"ok": True}
