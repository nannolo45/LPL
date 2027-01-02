"""HTTP API + static web UI."""
import hashlib
import json
import logging
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import db, edits, exports, media, query, scanner, tokens, versions, xmp
from .config import RAW_EXTS  # which formats are RAW (the Format filter groups by it)
from .config import config

log = logging.getLogger("lpl.api")
app = FastAPI(title="LightPhotoLibrary", version="0.1.0")


@app.middleware("http")
async def _entry_paths(request, call_next):
    """A copy of a photo on a board (an entry, db.COPY) asks for its photo: /api/photos/<entry>/… and
    /api/preview/<entry> are the photo's own routes."""
    path = request.scope.get("path") or ""
    if path.startswith(("/api/photos/", "/api/preview/")):
        head, _, rest = path[5:].partition("/")
        num, sep, tail = rest.partition("/")
        if num.isdigit() and int(num) >= db.COPY:
            new = "/api/%s/%d%s%s" % (head, db.pid_of(int(num)), sep, tail)
            request.scope["path"] = new
            request.scope["raw_path"] = new.encode()
    return await call_next(request)
AGENT_ONLINE_SECONDS = 15
JOB_MAX_HANDOUTS = 3  # a job that was never reported done is handed out at most this often (see config.job_retry_seconds)


# ---------------------------------------------------------------- auth
def _token() -> str:
    salt = db.get_setting("auth_salt")
    if not salt:
        salt = secrets.token_hex(16)
        db.set_setting("auth_salt", salt)
    return hashlib.sha256((salt + config.password).encode()).hexdigest()


def _is_shared(tok: str) -> bool:
    """The shared password or the web login token (constant-time)."""
    return bool(tok) and any(secrets.compare_digest(tok.encode(), t.encode()) for t in (_token(), config.password))


@app.middleware("http")
async def auth_mw(request: Request, call_next):
    path = request.url.path
    request.state.device = None
    # /api/download/t/...: a download link whose secret is its authorisation (download.py; Android's download manager)
    if config.password and path.startswith("/api/") and path not in ("/api/login", "/api/auth", "/api/auth/token", "/api/auth/check") \
            and not path.startswith("/api/download/t/"):
        cookie = request.cookies.get("lpl_token") or ""
        tok = request.headers.get("x-lpl-token") or ""
        if not (_is_shared(cookie) or _is_shared(tok)):
            dev = tokens.check(tok)  # R7: a device's own token
            if dev is None:
                return JSONResponse({"detail": "login required"}, status_code=401)
            ag = request.query_params.get("agent")
            if ag is not None and ag != dev["agent"]:
                return JSONResponse({"detail": "this key belongs to another device"}, status_code=403)
            request.state.device = dev
    return await call_next(request)


@app.get("/api/auth")
def auth_status(request: Request):
    if not config.password:
        return {"required": False, "ok": True}
    return {"required": True, "ok": request.cookies.get("lpl_token") == _token()}


@app.get("/api/auth/check")
@app.get("/api/auth/token")
def auth_token(request: Request):
    """Is the x-lpl-token header right? Only the header counts (not the login cookie), so an app can check a
    password before it uses it. 200 {"ok": true, "required": ..., "kind": "password" | "device"} or 401 like every
    other call."""
    if not config.password:
        return {"required": False, "ok": True}
    tok = request.headers.get("x-lpl-token") or ""
    if _is_shared(tok):
        return {"required": True, "ok": True, "kind": "password"}
    dev = tokens.check(tok)
    if dev is not None:
        return {"required": True, "ok": True, "kind": "device", "token_id": dev["id"], "agent": dev["agent"]}
    return JSONResponse({"detail": "login required"}, status_code=401)


@app.post("/api/login")
def login(body: Dict[str, Any] = Body(...)):
    if not config.password or body.get("password") == config.password:
        r = JSONResponse({"ok": True})
        if config.password:
            r.set_cookie("lpl_token", _token(), max_age=3600 * 24 * 365, httponly=True, samesite="lax")
        return r
    raise HTTPException(401, "wrong password")


# ---------------------------------------------------------------- helpers
def photo_row(pid: int):
    r = db.conn().execute("SELECT * FROM photos WHERE id=?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "photo not found")
    return r


def photo_dicts(ids: List[int]) -> List[dict]:
    if not ids:
        return []
    # ids may be entries: a copy of a photo on a board / in a series (db.COPY) comes as the photo's dict with
    # id = the entry and photo = the photo's own id
    pids = list(dict.fromkeys(db.pid_of(i) for i in ids))
    where, args, join = query.build_where({"ids": pids})
    rows = db.conn().execute("SELECT %s FROM photos p%s WHERE %s" % (query.SELECT_COLS, join, where), args).fetchall()
    by = {r["id"]: query.row_to_photo(r) for r in rows}
    out = []
    for i in ids:
        p = by.get(db.pid_of(i))
        if p is not None:
            out.append(p if i == p["id"] else dict(p, id=i, photo=p["id"]))
    return out


def category_tags() -> List[str]:
    return [r["path"] for r in db.conn().execute("SELECT path FROM tags WHERE category=1").fetchall()]


def write_xmp(pid: int, cats: Optional[List[str]] = None, version: Optional[int] = None) -> Optional[str]:
    """Write the DB state (rating, labels, tags) of one photo into its sidecar. Returns an error message or None.
    version: which sidecar (R17); None = the cover version (version 0 unless the owner chose another)."""
    r = photo_row(pid)
    n = versions.cover_of(pid) if version is None else version
    try:
        img = scanner.abs_of(r["relpath"])
        sc = versions.version_path(img, n)
        data = sc.read_bytes() if sc.is_file() else None
        if n == 0 and not versions.has_rows(pid):
            rating, labels, tags = r["rating"], db.photo_labels(pid), db.photo_tags(pid)
        else:
            m = versions.meta_of(pid, n)
            if m is None:
                return "%s: no version %d" % (r["relpath"], n)
            rating, labels, tags = m["rating"], m["labels"], m["tags"]
        tags = [t for t in tags if not t.startswith("darktable|")]
        new = xmp.apply_meta(data, rating=rating, labels=labels, tags=tags,
                             category_tags=cats if cats is not None else category_tags())
        xmp.atomic_write(sc, new, config.backup_dir, versions.rel_of_version(r["relpath"], n))
        mt = sc.stat().st_mtime
        if n == 0:
            db.conn().execute("UPDATE photos SET xmp_mtime=? WHERE id=?", (mt, pid))
        if versions.has_rows(pid):
            db.conn().execute("UPDATE photo_versions SET mtime=? WHERE photo_id=? AND n=?", (mt, pid, n))
        return None
    except Exception as e:
        log.warning("XMP write failed for %s: %s", r["relpath"], e)
        return "%s: %s" % (r["relpath"], e)


def write_xmps(ids: List[int], version: Optional[int] = None) -> List[str]:
    cats = category_tags()
    errs = []
    for pid in ids:
        e = write_xmp(pid, cats, version)
        if e:
            errs.append(e)
    return errs


# ---------------------------------------------------------------- status / scan
def build_info() -> Dict[str, str]:
    """The build (Docker image): git commit and date. From /app/VERSION.json, written into the image when it is built:
    a container recreated from a newer image can keep the old container's environment, so the variables are only
    the fallback (a checkout: "dev")."""
    try:
        with open(os.environ.get("LPL_VERSION_FILE") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "VERSION.json")) as f:
            v = json.load(f)
        if v.get("sha"):
            return {"sha": str(v["sha"])[:7], "date": str(v.get("date") or "")}
    except (OSError, ValueError, AttributeError):
        pass
    return {"sha": (os.environ.get("LPL_GIT_SHA") or "dev")[:7], "date": os.environ.get("LPL_BUILD_DATE") or ""}


@app.get("/api/status")
def status():
    c = db.conn()
    n = c.execute("SELECT COUNT(*) n FROM photos WHERE missing=0").fetchone()["n"]
    agents = list_agents()
    return {"photos": n, "scan": scanner.status, "agents": agents, "server_time": time.time(),
            "photo_root": str(config.photo_root), "version": app.version, "mode": config.mode,
            "build": build_info(),
            "nas_url": config.nas_url if config.local else None,
            "host_agent": config.host_agent if config.host else None}


@app.get("/api/diag")
def diag():
    """Where the time goes on this machine, measured now: for "LPL is slow" (open it in the browser and send the text).
    Seconds for the library's usual questions and for the disk, the machine's load and memory, the last scan. If
    these are quick and the pages are slow, the time is lost between the server and the browser (network, VPN)."""
    import threading
    def timed(f):
        t = time.perf_counter()
        try:
            v = f()
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)}
        return {"seconds": round(time.perf_counter() - t, 3), **(v or {})}
    c = db.conn()
    f0 = {"ratings": [], "labels": [], "subfolders": True}
    def q(filters):
        where, args, join = query.build_where(filters)
        order = query.build_order([{"f": "taken", "d": "asc"}, {"f": "name", "d": "asc"}], 1, False)
        n = c.execute("SELECT COUNT(*) n FROM photos p%s WHERE %s" % (join, where), args).fetchone()["n"]
        rows = c.execute("SELECT %s FROM photos p%s WHERE %s ORDER BY %s LIMIT 300" % (query.SELECT_COLS, join, where, order), args).fetchall()
        return {"photos": n, "rows": len(rows)}
    def files():
        rows = c.execute("SELECT id, relpath FROM photos WHERE missing=0 ORDER BY id DESC LIMIT 200").fetchall()
        for r in rows:
            try:
                scanner.abs_of(r["relpath"]).stat()
            except (OSError, ValueError):
                pass
        return {"files": len(rows)}
    def previews():
        rows = c.execute("SELECT id FROM photos WHERE missing=0 AND preview_state=1 ORDER BY id DESC LIMIT 40").fetchall()
        size = 0
        for r in rows:
            try:
                size += len(media.preview_paths(r["id"])[0].read_bytes())
            except OSError:
                pass
        return {"previews": len(rows), "bytes": size}
    out: Dict[str, Any] = {"build": build_info(), "server_time": time.time(), "scan": dict(scanner.status),
                           "query_all": timed(lambda: q(f0)), "query_3_stars": timed(lambda: q({**f0, "ratings": [3]})),
                           "query_all_again": timed(lambda: q(f0)),
                           "status": timed(lambda: {"bytes": len(json.dumps(status(), default=str))}),
                           "stat_200_photo_files": timed(files), "read_40_thumbnails": timed(previews),
                           "threads": threading.active_count()}
    try:
        out["load"] = list(os.getloadavg()); out["cpus"] = os.cpu_count()
    except OSError:
        pass
    try:
        mem = {}
        for line in open("/proc/meminfo"):
            k, v = line.split(":", 1)
            if k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                mem[k] = int(v.split()[0]) // 1024
        out["memory_mb"] = mem
    except (OSError, ValueError):
        pass
    try:
        out["db_mb"] = round(sum(f.stat().st_size for f in config.db_path.parent.glob(config.db_path.name + "*")) / 1e6, 1)
    except OSError:
        pass
    try:
        out["jobs_open"] = [dict(r) for r in c.execute("SELECT kind, status, agent_id, COUNT(*) n FROM jobs WHERE status IN "
                                                        "('queued','taken','stopping') GROUP BY kind, status, agent_id")]
    except Exception:  # noqa: BLE001
        pass
    return out


@app.post("/api/scan")
def start_scan(body: Dict[str, Any] = Body(default={})):
    """Start a scan. folder (optional): only that library folder and its subfolders, which takes seconds. busy: a
    scan was already running, so this one did not start; that scan's end (status.scan.last_result) is the answer."""
    import threading
    folder = str(body.get("folder") or "").strip("/")
    if folder:
        try:
            scanner.abs_of(folder)
        except ValueError as e:
            raise HTTPException(400, str(e))
    if scanner.scan_busy():
        return {"ok": True, "busy": True}
    after = (lambda res: res.update(render=render_after_refresh(folder))) if body.get("previews") else None
    threading.Thread(target=scanner.scan, kwargs={"full": bool(body.get("full")), "folder": folder, "after": after},
                     daemon=True).start()
    return {"ok": True, "busy": False}


REFRESH_RENDER_DAYS = 7
REFRESH_RENDER_MAX = 200


def render_after_refresh(folder: str) -> Dict[str, Any]:
    """After Refresh: edits whose preview does not show them yet (a rotation, a frame, any darktable change found on
    disk) get a render job, in that folder or the whole library; only edits of the last week (not an old backlog),
    at most 200, none already waiting in a render job. On the NAS when it can render (no download), else on the first
    PC that can. {"count", "where"}; count 0 when nothing was out of date or nobody can render ("where" says why)."""
    from . import nasworker
    c = db.conn()
    sql = "SELECT id FROM photos WHERE missing=0 AND " + STALE_SQL + " AND xmp_mtime>?"
    args: list = [time.time() - REFRESH_RENDER_DAYS * 86400]
    if folder:
        like = folder.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"
        sql += " AND (folder=? OR folder LIKE ? ESCAPE '\\')"
        args += [folder, like]
    ids = [r[0] for r in c.execute(sql + " ORDER BY xmp_mtime DESC LIMIT ?", args + [REFRESH_RENDER_MAX * 2])]
    if not ids:
        return {"count": 0, "where": None}
    from . import autorender
    waiting = autorender.open_render_ids(c)
    ids = [i for i in ids if i not in waiting][:REFRESH_RENDER_MAX]
    if not ids:
        return {"count": 0, "where": None, "waiting": True}
    if not nasworker.unavailable_reason():
        nasworker.create_job("render", ids, {"refresh": True})
        return {"count": len(ids), "where": nasworker.NAS_NAME}
    pcs = [a for a in _render_agents(c) if a["id"] != nasworker.NAS_ID]
    if not pcs:
        from . import notices
        why = _why_no_render(c)
        notices.add("render", "%d edit%s can't get a new preview yet: %s" % (len(ids), "" if len(ids) == 1 else "s", why),
                    level="warn")
        return {"count": 0, "where": None, "stale": len(ids), "why": why}
    with db.write_lock:
        db.conn().execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                          (pcs[0]["id"], "render", json.dumps({"ids": ids}), time.time()))
        db.conn().commit()
    return {"count": len(ids), "where": pcs[0]["name"] or pcs[0]["id"]}


# ---------------------------------------------------------------- photos
@app.post("/api/photos/query")
def photos_query(body: Dict[str, Any] = Body(...)):
    filters = body.get("filters") or {}
    if isinstance(filters.get("folder"), str):
        scanner.touch(filters["folder"])  # open in the web app: new ratings and edits there are read every minute
    where, args, join = query.build_where(filters)
    order = query.build_order(body.get("sort") or [], body.get("seed") or 1, bool(filters.get("series") or filters.get("series_folder")))
    limit = max(1, min(int(body.get("limit") or 200), 2000))
    offset = max(0, int(body.get("offset") or 0))
    c = db.conn()
    total = c.execute("SELECT COUNT(*) n FROM photos p%s WHERE %s" % (join, where), args).fetchone()["n"]
    rows = c.execute("SELECT %s FROM photos p%s WHERE %s ORDER BY %s LIMIT ? OFFSET ?" % (query.SELECT_COLS, join, where, order),
                     args + [limit, offset]).fetchall()
    return {"total": total, "offset": offset, "items": [query.row_to_photo(r) for r in rows]}


@app.post("/api/photos/ids")
def photos_ids(body: Dict[str, Any] = Body(...)):
    """All ids matching filters (for 'select all')."""
    filters = body.get("filters") or {}
    where, args, join = query.build_where(filters)
    order = query.build_order(body.get("sort") or [], body.get("seed") or 1, bool(filters.get("series") or filters.get("series_folder")))
    rows = db.conn().execute("SELECT p.id FROM photos p%s WHERE %s ORDER BY %s LIMIT 20000" % (join, where, order), args).fetchall()
    return {"ids": [r["id"] for r in rows]}


@app.post("/api/photos/position")
def photos_position(body: Dict[str, Any] = Body(...)):
    """Where a photo sits in a query's order (0-based), or -1 when it doesn't match."""
    filters = body.get("filters") or {}
    pid = int(body.get("id"))
    where, args, join = query.build_where(filters)
    order = query.build_order(body.get("sort") or [], body.get("seed") or 1, bool(filters.get("series") or filters.get("series_folder")))
    r = db.conn().execute(
        "SELECT n FROM (SELECT p.id, ROW_NUMBER() OVER (ORDER BY %s) - 1 AS n FROM photos p%s WHERE %s) WHERE id=?" % (order, join, where),
        args + [pid]).fetchone()
    return {"index": r["n"] if r else -1}


@app.post("/api/photos/get")
def photos_get(body: Dict[str, Any] = Body(...)):
    return {"items": photo_dicts([int(i) for i in body.get("ids") or []][:2000])}


@app.get("/api/photos/{pid}")
def photo_detail(pid: int):
    items = photo_dicts([pid])
    if not items:
        raise HTTPException(404)
    d = items[0]
    d["series"] = series_mod.photo_series(pid)
    d["last_edit"] = edits.last(pid)
    d["autotag"] = autotag.photo_info(pid)
    d["version_list"] = versions.list_versions(pid)
    d["derived"] = nasworker.derived_of(pid)    # files the NAS made from it (AI denoise, upscale), photos of their own
    d["derived_from"] = nasworker.source_of(pid)
    return d


@app.get("/api/photos/{pid}/versions")
def photo_versions(pid: int):
    photo_row(pid)
    return {"id": pid, "versions": versions.list_versions(pid), "cover": versions.cover_of(pid), "next": versions.next_n(pid),
            "derived": nasworker.derived_of(pid), "derived_from": nasworker.source_of(pid)}


def _version_arg(version: Optional[int], allow_none: bool = False) -> int:
    if version is None:
        return 0
    if version < 0 or version > 9999:
        raise HTTPException(400, "bad version")
    return version


@app.post("/api/photos/{pid}/cover")
def photo_cover(pid: int, version: int = 0):
    """Make a version the one the tile, filters, series and board show (R17)."""
    photo_row(pid)
    _version_arg(version)
    with db.write_lock:
        try:
            versions.set_cover(pid, version)
        except KeyError:
            raise HTTPException(404, "no such version")
        db.conn().commit()
    autotag.mark([pid])
    return {"id": pid, "cover": versions.cover_of(pid), "versions": versions.list_versions(pid)}


@app.put("/api/photos/{pid}/version-name")
def photo_version_name(pid: int, version: int, body: Dict[str, Any] = Body(...)):
    """Name a version ("black and white"); stored in its XMP as darktable does."""
    r = photo_row(pid)
    name = str(body.get("name") or "").strip()[:80]
    n = _version_arg(version)
    img = scanner.abs_of(r["relpath"])
    sc = versions.version_path(img, n)
    with db.write_lock:
        c = db.conn()
        if not (n == 0 or versions.row_of(pid, n)):
            raise HTTPException(404, "no such version")
        data = sc.read_bytes() if sc.is_file() else None
        if data is None:
            data = xmp.apply_meta(None, rating=(versions.meta_of(pid, n) or {}).get("rating"), category_tags=category_tags())
        xmp.atomic_write(sc, xmp.set_version_name(data, name), config.backup_dir, versions.rel_of_version(r["relpath"], n))
        versions.ensure_rows(pid)
        c.execute("UPDATE photo_versions SET name=?, mtime=?, xmp_path=? WHERE photo_id=? AND n=?", (name, sc.stat().st_mtime, sc.name, pid, n))
        if n == 0:
            c.execute("UPDATE photos SET xmp_mtime=? WHERE id=?", (sc.stat().st_mtime, pid))
        c.commit()
    return {"id": pid, "versions": versions.list_versions(pid)}


@app.get("/api/photos/{pid}/edits")
def photo_edits(pid: int, limit: int = 200):
    """Who edited the photo and what changed, newest first (see edits.py)."""
    photo_row(pid)
    return {"edits": edits.events(pid, max(1, min(limit, 1000)))}


@app.get("/api/preview/{pid}")
def preview(pid: int, s: str = "t", version: Optional[int] = None):
    """The preview of a photo: its cover version's (R17), or, with version=n, that version's. A version that has no
    preview of its own yet shows the original's."""
    n = versions.cover_of(pid) if version is None else max(0, version)
    t, l = media.preview_paths(pid, n)
    if n and not t.is_file() and not l.is_file():
        t, l = media.preview_paths(pid, 0)
    p = l if s == "l" else t
    if not p.is_file():
        if s == "l" and t.is_file():
            p = t
        else:
            scanner.prioritize([pid])  # someone wants to see it: make it next
            raise HTTPException(404, "preview not ready")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})


def _meta_of(pid: int, version: Optional[int]):
    """(rating, labels, tags, via_version): the values of the version an edit applies to. version None = the cover.
    via_version is False for a photo without versions (its values are the photo's own)."""
    n = versions.cover_of(pid) if version is None else version
    if n == 0 and not versions.has_rows(pid):
        return None, set(db.photo_labels(pid)), set(db.photo_tags(pid)), False
    m = versions.meta_of(pid, n)
    if m is None:
        raise KeyError(n)
    return m["rating"], set(m["labels"]), set(m["tags"]), True


@app.post("/api/meta")
def set_meta(body: Dict[str, Any] = Body(...)):
    """Change rating / labels / tags of many photos at once and write their XMP files.

    body: ids, rating, add_labels, remove_labels, toggle_label, attach, detach, title, description,
    version (R17: which version of each photo; absent = the cover version)
    """
    ids = list(dict.fromkeys(db.pid_of(int(i)) for i in body.get("ids") or []))  # a copy on a board (db.COPY) is its photo
    if not ids:
        return {"items": [], "errors": []}
    ver = int(body["version"]) if body.get("version") is not None else None
    errors: List[str] = []
    with db.write_lock:
        c = db.conn()
        done = []
        for pid in ids:
            try:
                _r, labels, tags, via = _meta_of(pid, ver)
            except KeyError:
                errors.append("photo %d has no version %s" % (pid, ver))
                continue
            if "toggle_label" in body:
                lab = int(body["toggle_label"])
                all_have = all(lab in _meta_of_safe(i, ver) for i in ids)
                labels.discard(lab) if all_have else labels.add(lab)
            for lab in body.get("add_labels") or []:
                labels.add(int(lab))
            for lab in body.get("remove_labels") or []:
                labels.discard(int(lab))
            for t in body.get("attach") or []:
                t = t.strip().strip("|")
                if t:
                    tags.add(t)
            for t in body.get("detach") or []:
                tags.discard(t)
            if via:
                n = versions.cover_of(pid) if ver is None else ver
                versions.set_meta(pid, n, rating=body.get("rating"), labels=sorted(labels), tags=sorted(tags))
                if body.get("title") is not None or body.get("description") is not None:
                    db.set_photo_meta(pid, title=body.get("title"), description=body.get("description"), touch=False)
            else:
                db.set_photo_meta(pid, rating=body.get("rating"), labels=sorted(labels), tags=sorted(tags),
                                  title=body.get("title"), description=body.get("description"))
            done.append(pid)
        c.commit()
        errors += write_xmps(done, ver)
        c.commit()
    return {"items": photo_dicts(ids), "errors": errors}


def _meta_of_safe(pid: int, version: Optional[int]) -> set:
    try:
        return _meta_of(pid, version)[1]
    except KeyError:
        return set()


# ---------------------------------------------------------------- facets, folders, timeline
@app.get("/api/facets")
def facets():
    c = db.conn()
    lenses = [dict(r) for r in c.execute("SELECT lens AS v, COUNT(*) n FROM photos WHERE missing=0 AND lens IS NOT NULL AND lens<>'' GROUP BY lens ORDER BY lens").fetchall()]
    cams = [dict(r) for r in c.execute("SELECT camera AS v, COUNT(*) n FROM photos WHERE missing=0 AND camera IS NOT NULL AND camera<>'' GROUP BY camera ORDER BY camera").fetchall()]
    fm: Dict[str, int] = {}
    for r in c.execute("SELECT ext, COUNT(*) n FROM photos WHERE missing=0 AND ext<>'' GROUP BY ext").fetchall():
        k = query.format_of(r["ext"])
        fm[k] = fm.get(k, 0) + r["n"]
    formats = [{"v": k, "n": n, "raw": k.lower() in RAW_EXTS} for k, n in sorted(fm.items(), key=lambda kv: (-kv[1], kv[0]))]
    # photos per capture day (the Date filter adds them up to months and years); "none": photos without a date
    dm: Dict[str, int] = {}
    for r in c.execute("SELECT substr(taken,1,10) d, COUNT(*) n FROM photos WHERE missing=0 GROUP BY d").fetchall():
        if r["d"] is None:
            dm["none"] = r["n"]
        elif len(r["d"]) == 10 and query.DATE_PREFIX.match(r["d"]) and "01" <= r["d"][5:7] <= "12":
            dm[r["d"]] = r["n"]
    dates = [{"v": k, "n": n} for k, n in sorted(dm.items())]
    hidden = c.execute("SELECT COUNT(*) n FROM photos WHERE missing=0 AND hidden=1").fetchone()["n"]
    return {"lenses": lenses, "cameras": cams, "formats": formats, "dates": dates, "hidden_photos": hidden}


@app.post("/api/photos/hide")
def photos_hide(body: Dict[str, Any] = Body(...)):
    """Hide photos from the library views, or show them again. Only in LPL: nothing is written to the files."""
    ids = list(dict.fromkeys(db.pid_of(int(i)) for i in body.get("ids") or []))[:20000]  # copies (db.COPY): their photo
    flag = 1 if body.get("hidden", True) else 0
    with db.write_lock:
        c = db.conn()
        for k in range(0, len(ids), 900):
            part = ids[k:k + 900]
            c.execute("UPDATE photos SET hidden=? WHERE id IN (%s)" % ",".join("?" * len(part)), [flag] + part)
        c.commit()
    n = db.conn().execute("SELECT COUNT(*) n FROM photos WHERE missing=0 AND hidden=1").fetchone()["n"]
    return {"changed": len(ids), "hidden_photos": n}


@app.get("/api/folders")
def folders():
    c = db.conn()
    rows = c.execute(
        "SELECT folder, COUNT(*) n, SUM(edited) ed, MIN(taken) first, MAX(taken) last "
        "FROM photos WHERE missing=0 GROUP BY folder ORDER BY MAX(taken) DESC").fetchall()
    # covers: photos whose preview is ready first, then the best rated, then the newest
    covers = {}
    for r in c.execute(
            "SELECT folder, id, preview_ver, preview_state FROM (SELECT folder, id, preview_ver, preview_state, ROW_NUMBER() OVER "
            "(PARTITION BY folder ORDER BY preview_state=1 DESC, rating DESC, taken DESC) rn FROM photos WHERE missing=0) WHERE rn<=4").fetchall():
        covers.setdefault(r["folder"], []).append({"id": r["id"], "v": r["preview_ver"], "ready": r["preview_state"] == 1})
    agg: Dict[str, dict] = {}
    for r in rows:  # newest subfolders first, so a year folder shows recent photos
        f = r["folder"]
        parts = f.split("/") if f else []
        for k in range(0, len(parts) + 1):
            p = "/".join(parts[:k])
            a = agg.setdefault(p, {"path": p, "count": 0, "edited": 0, "first": None, "last": None, "covers": [], "direct": 0})
            a["count"] += r["n"]
            a["edited"] += r["ed"] or 0
            if r["first"] and (a["first"] is None or r["first"] < a["first"]):
                a["first"] = r["first"]
            if r["last"] and (a["last"] is None or r["last"] > a["last"]):
                a["last"] = r["last"]
            if k == len(parts):
                a["direct"] = r["n"]
            a.setdefault("_cand", []).extend(covers.get(f, []))
    pending = []
    for a in agg.values():
        cand = a.pop("_cand")
        ready = [x for x in cand if x["ready"]]
        pick = (ready + [x for x in cand if not x["ready"]])[:4]
        a["covers"] = [{"id": x["id"], "v": x["v"]} if x["ready"] else {"id": x["id"], "v": x["v"], "pending": True} for x in pick]
        pending += [x["id"] for x in pick if not x["ready"]]
    scanner.prioritize(pending)
    pos = {r["path"]: r["pos"] for r in c.execute("SELECT path, pos FROM folder_order").fetchall()}
    hidden = set(scanner.hidden_folders())
    for p, a in agg.items():
        a["pos"] = pos.get(p)
        a["hidden"] = p in hidden
    return {"folders": sorted(agg.values(), key=lambda a: a["path"]), "excluded": scanner.excluded_folders(),
            "previews_pending": scanner.status.get("previews_pending", 0)}


@app.post("/api/folders/hide")
def folders_hide(body: Dict[str, Any] = Body(...)):
    """Hide a folder (and everything in it) from the views, or show it again. Files and data are untouched."""
    path = (body.get("path") or "").strip("/")
    if not path:
        raise HTTPException(400, "choose a folder")
    with db.write_lock:
        cur = [h for h in scanner.hidden_folders() if h != path]
        if body.get("hidden", True):
            cur.append(path)
        db.set_setting("hidden_folders", json.dumps(sorted(set(cur))))
        db.conn().commit()
    return {"hidden": scanner.hidden_folders()}


@app.post("/api/folders/exclude")
def folders_exclude(body: Dict[str, Any] = Body(...)):
    """Leave a folder out of the library (not scanned, no previews, gone from LPL), or take it back in.
    The files and their XMPs on disk are never touched."""
    path = (body.get("path") or "").strip("/")
    if not path:
        raise HTTPException(400, "choose a folder")
    exclude = bool(body.get("excluded", True))
    removed = 0
    with db.write_lock:
        c = db.conn()
        cur = [e for e in scanner.excluded_folders() if e != path]
        if exclude:
            cur.append(path)
        db.set_setting("excluded_folders", json.dumps(sorted(set(cur))))
        if exclude:
            like = path.replace("%", "\\%").replace("_", "\\_") + "/%"
            ids = [r["id"] for r in c.execute("SELECT id FROM photos WHERE folder=? OR folder LIKE ? ESCAPE '\\'", (path, like)).fetchall()]
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                qs = ",".join("?" * len(chunk))
                for t in ("photo_labels", "photo_tags", "series_items", "folder_items", "sent"):
                    c.execute("DELETE FROM %s WHERE photo_id IN (%s)" % (t, qs), chunk)
                c.execute("DELETE FROM photos WHERE id IN (%s)" % qs, chunk)
            db.drop_orphan_copies(c)
            removed = len(ids)
            c.execute("DELETE FROM folder_order WHERE path=? OR path LIKE ? ESCAPE '\\'", (path, like))
        c.commit()
    if exclude:
        threading.Thread(target=_drop_previews, args=(ids,), daemon=True).start()
    else:
        threading.Thread(target=scanner.scan, daemon=True).start()
    return {"excluded": scanner.excluded_folders(), "removed": removed}


def _drop_previews(ids) -> None:
    for pid in ids:
        vs = [v["n"] for v in versions.list_versions(pid)] or [0]
        for n in sorted(set(vs) | {0}):
            for p in media.preview_paths(pid, n):
                try:
                    p.unlink()
                except OSError:
                    pass


@app.post("/api/folders/order")
def folder_order(body: Dict[str, Any] = Body(...)):
    with db.write_lock:
        c = db.conn()
        for i, p in enumerate(body.get("order") or []):
            c.execute("INSERT INTO folder_order(path,pos) VALUES(?,?) ON CONFLICT(path) DO UPDATE SET pos=excluded.pos", (p, i))
        c.commit()
    return {"ok": True}


@app.post("/api/timeline")
def timeline(body: Dict[str, Any] = Body(default={})):
    """Months with their photo count, folders and best photos. Two passes over the photos in total (it used to be
    one full pass per month, seconds on a big library)."""
    f = dict(body.get("filters") or {})
    f.pop("month", None)
    per = max(1, min(int(body.get("covers") or 30), 60))
    where, args, join = query.build_where(f)
    c = db.conn()
    rows = c.execute("SELECT substr(p.taken,1,7) m, COUNT(*) n, group_concat(DISTINCT p.folder) folders FROM photos p%s WHERE %s AND p.taken IS NOT NULL "
                     "GROUP BY m ORDER BY m DESC" % (join, where), args).fetchall()
    covers: Dict[str, list] = {}
    for x in c.execute(
            "SELECT m, id, v FROM (SELECT substr(p.taken,1,7) m, p.id id, p.preview_ver v, "
            "ROW_NUMBER() OVER (PARTITION BY substr(p.taken,1,7) ORDER BY p.rating DESC, p.taken) k "
            "FROM photos p%s WHERE %s AND p.taken IS NOT NULL) WHERE k <= ? ORDER BY m, k" % (join, where), args + [per]).fetchall():
        covers.setdefault(x["m"], []).append({"id": x["id"], "v": x["v"]})
    out = []
    for r in rows:
        paths = sorted({x for x in (r["folders"] or "").split(",") if x}, key=lambda x: x.split("/")[-1].lower())
        out.append({"month": r["m"], "count": r["n"], "folders": [x.split("/")[-1] for x in paths], "paths": paths,
                    "covers": covers.get(r["m"], [])})
    return {"months": out}


# ---------------------------------------------------------------- tags
@app.get("/api/tags")
def tags_list():
    rows = db.conn().execute(
        "SELECT t.path, t.synonyms, t.category, t.private, COUNT(pt.photo_id) n FROM tags t "
        "LEFT JOIN photo_tags pt ON pt.tag_id=t.id LEFT JOIN photos p ON p.id=pt.photo_id AND p.missing=0 "
        "WHERE t.path NOT LIKE 'darktable|%' GROUP BY t.id ORDER BY t.path").fetchall()
    return {"tags": [dict(r) for r in rows]}


@app.post("/api/tags/create")
def tag_create(body: Dict[str, Any] = Body(...)):
    path = (body.get("path") or "").strip().strip("|")
    if not path:
        raise HTTPException(400, "empty tag")
    with db.write_lock:
        db.tag_id(path)
        db.conn().commit()
    return {"ok": True}


@app.post("/api/tags/props")
def tag_props(body: Dict[str, Any] = Body(...)):
    path = body.get("path")
    with db.write_lock:
        c = db.conn()
        tid = db.tag_id(path)
        for k in ("synonyms", "category", "private"):
            if k in body:
                v = body[k]
                c.execute("UPDATE tags SET %s=? WHERE id=?" % k, (v if k == "synonyms" else int(bool(v)), tid))
        c.commit()
        if "category" in body:
            ids = [r["photo_id"] for r in c.execute("SELECT photo_id FROM photo_tags WHERE tag_id=?", (tid,)).fetchall()]
            errs = write_xmps(ids)
            c.commit()
            return {"ok": True, "errors": errs}
    return {"ok": True}


def _affected(path: str):
    """The tag itself and every tag below it."""
    return db.conn().execute(
        "SELECT t.id, t.path FROM tags t WHERE t.path=? OR t.path LIKE ? ESCAPE '\\'",
        (path, path.replace("%", "\\%").replace("_", "\\_") + "|%")).fetchall()


@app.post("/api/tags/rename")
def tag_rename(body: Dict[str, Any] = Body(...)):
    """Rename or move a tag (and everything below it). 'places|Lisboa' -> 'places|Portugal|Lisbon'."""
    old = (body.get("old") or "").strip().strip("|")
    new = (body.get("new") or "").strip().strip("|")
    if not old or not new or old == new:
        raise HTTPException(400, "nothing to rename")
    with db.write_lock:
        c = db.conn()
        rows = _affected(old)
        ids = set()
        for r in rows:
            target = new + r["path"][len(old):]
            existing = c.execute("SELECT id FROM tags WHERE path=?", (target,)).fetchone()
            pids = [x["photo_id"] for x in c.execute("SELECT photo_id FROM photo_tags WHERE tag_id=?", (r["id"],)).fetchall()]
            ids.update(pids)
            if existing:
                for pid in pids:
                    c.execute("INSERT OR IGNORE INTO photo_tags(photo_id,tag_id) VALUES(?,?)", (pid, existing["id"]))
                c.execute("DELETE FROM photo_tags WHERE tag_id=?", (r["id"],))
                c.execute("DELETE FROM tags WHERE id=?", (r["id"],))
            else:
                c.execute("UPDATE tags SET path=? WHERE id=?", (target, r["id"]))
        for pid in ids:
            c.execute("UPDATE photos SET meta_mtime=? WHERE id=?", (time.time(), pid))
        c.commit()
        errs = write_xmps(sorted(ids))
        c.commit()
    return {"ok": True, "photos": len(ids), "errors": errs}


@app.post("/api/tags/delete")
def tag_delete(body: Dict[str, Any] = Body(...)):
    path = (body.get("path") or "").strip().strip("|")
    with db.write_lock:
        c = db.conn()
        rows = _affected(path)
        ids = set()
        for r in rows:
            ids.update(x["photo_id"] for x in c.execute("SELECT photo_id FROM photo_tags WHERE tag_id=?", (r["id"],)).fetchall())
            c.execute("DELETE FROM photo_tags WHERE tag_id=?", (r["id"],))
            c.execute("DELETE FROM tags WHERE id=?", (r["id"],))
        for pid in ids:
            c.execute("UPDATE photos SET meta_mtime=? WHERE id=?", (time.time(), pid))
        c.commit()
        errs = write_xmps(sorted(ids))
        c.commit()
    return {"ok": True, "photos": len(ids), "errors": errs}


@app.post("/api/tags/suggest")
def tag_suggest(body: Dict[str, Any] = Body(...)):
    ids = [int(i) for i in body.get("ids") or []][:500]
    if not ids:
        return {"tags": []}
    c = db.conn()
    marks = ",".join(str(i) for i in ids)
    folders = [r["folder"] for r in c.execute("SELECT DISTINCT folder FROM photos WHERE id IN (%s)" % marks).fetchall()]
    fm = ",".join("?" * len(folders))
    rows = c.execute(
        "SELECT t.path, COUNT(*) n FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id JOIN photos p ON p.id=pt.photo_id "
        "WHERE p.folder IN (%s) AND t.path NOT LIKE 'darktable|%%' GROUP BY t.path ORDER BY n DESC LIMIT 12" % fm, folders).fetchall()
    have = None
    for pid in ids:
        s = set(db.photo_tags(pid))
        have = s if have is None else have & s
    return {"tags": [r["path"] for r in rows if r["path"] not in (have or set())][:6]}


# ---------------------------------------------------------------- user preferences kept on the server (shared by every PC)
PREF_KEYS = {"shortcuts", "settings"}


@app.get("/api/prefs/{key}")
def pref_get(key: str):
    if key not in PREF_KEYS:
        raise HTTPException(404, "unknown preference")
    try:
        return {"value": json.loads(db.get_setting("pref." + key) or "null")}
    except ValueError:
        return {"value": None}


@app.put("/api/prefs/{key}")
def pref_set(key: str, body: Dict[str, Any] = Body(...)):
    if key not in PREF_KEYS:
        raise HTTPException(404, "unknown preference")
    data = json.dumps(body.get("value"))
    if len(data) > 100_000:
        raise HTTPException(413, "too large")
    db.set_setting("pref." + key, data)
    return {"ok": True}


# ---------------------------------------------------------------- series + board
SERIES_TAG = "series|"


def _series(sid: int):
    r = db.conn().execute("SELECT * FROM series WHERE id=?", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "series not found")
    return r


@app.get("/api/series")
def series_list():
    c = db.conn()
    out = []
    for s in c.execute("SELECT * FROM series ORDER BY name COLLATE NOCASE").fetchall():
        items = c.execute("SELECT p.id id, p.preview_ver v FROM series_items si JOIN photos p ON p.id=si.photo_id % 1000000000 "
                          "WHERE si.series_id=? ORDER BY si.ord NULLS LAST LIMIT 8", (s["id"],)).fetchall()
        n = c.execute("SELECT COUNT(*) n FROM series_items WHERE series_id=?", (s["id"],)).fetchone()["n"]
        out.append({"id": s["id"], "name": s["name"], "count": n, "covers": [dict(i) for i in items], **series_mod.list_extra(s)})
    return {"series": out, "folders": series_mod.folders_list()}


@app.post("/api/series")
def series_create(body: Dict[str, Any] = Body(...)):
    """name, ids (photos to start with), folder_id (a series folder to put it in)."""
    return series_mod.create_series(body)


@app.patch("/api/series/{sid}")
def series_rename(sid: int, body: Dict[str, Any] = Body(...)):
    return series_mod.patch_series(sid, body)


@app.delete("/api/series/{sid}")
def series_delete(sid: int):
    s = _series(sid)
    ids = [r["photo_id"] for r in db.conn().execute("SELECT photo_id FROM series_items WHERE series_id=?", (sid,)).fetchall()]
    if ids and config.write_series_tags:
        set_meta({"ids": ids, "detach": [series_mod.tag_of(s)]})
    with db.write_lock:
        c = db.conn()
        series_mod.on_delete(c, s)
        c.execute("DELETE FROM series_items WHERE series_id=?", (sid,))
        c.execute("DELETE FROM series_frames WHERE series_id=?", (sid,))
        c.execute("DELETE FROM series WHERE id=?", (sid,))
        c.execute("DELETE FROM settings WHERE key=?", (_add_criteria_key(sid),))
        c.execute("DELETE FROM series_shapes WHERE series_id=?", (sid,))
        c.execute("DELETE FROM tags WHERE path=? AND id NOT IN (SELECT tag_id FROM photo_tags)", (series_mod.tag_of(s),))
        c.commit()
    return {"ok": True}


@app.get("/api/series/{sid}/board")
def series_board(sid: int):
    s = _series(sid)
    c = db.conn()
    frames = [dict(r) for r in c.execute("SELECT id,label,x,y,w,h,maybe,color,border FROM series_frames WHERE series_id=? ORDER BY id", (sid,)).fetchall()]
    pos = {r["photo_id"]: r for r in c.execute("SELECT photo_id,x,y,ord,version FROM series_items WHERE series_id=?", (sid,)).fetchall()}
    items = photo_dicts(list(pos.keys()))
    for it in items:
        r = pos[it["id"]]
        it["x"], it["y"], it["ord"] = r["x"], r["y"], r["ord"]
    versions.decorate(items, {k: v["version"] for k, v in pos.items()})  # a pinned version (R17)
    try:
        last_add = json.loads(db.get_setting(_add_criteria_key(sid)) or "null")
    except ValueError:
        last_add = None
    r = c.execute("SELECT data FROM series_shapes WHERE series_id=?", (sid,)).fetchone()
    try:
        shapes = json.loads(r["data"]) if r else []
    except ValueError:
        shapes = []
    return {"series": {"id": s["id"], "name": s["name"]}, "frames": frames, "items": items, "last_add": last_add, "shapes": shapes,
            **series_mod.board_extra(s, items)}


@app.put("/api/series/{sid}/pin")
def series_pin(sid: int, body: Dict[str, Any] = Body(...)):
    """"Use in series" (R17): this series shows version `version` of the photo (null: the photo's cover again)."""
    _series(sid)
    pid = int(body.get("photo_id"))
    n = body.get("version")
    with db.write_lock:
        try:
            versions.set_pin("series_items", "series_id", sid, pid, None if n is None else int(n))
        except KeyError:
            raise HTTPException(404, "no such version")
        except LookupError:
            raise HTTPException(404, "the photo is not in this series")
        db.conn().commit()
    return {"ok": True, "photo_id": pid, "version": n}


@app.put("/api/series/{sid}/shapes")
def series_shapes_save(sid: int, body: Dict[str, Any] = Body(...)):
    """Notes and arrows on the board, saved as a whole list."""
    _series(sid)
    shapes = body.get("shapes")
    if not isinstance(shapes, list):
        raise HTTPException(400, "shapes must be a list")
    data = json.dumps(shapes[:5000], ensure_ascii=False)
    if len(data) > 5_000_000:
        raise HTTPException(413, "too much on this board")
    with db.write_lock:
        c = db.conn()
        c.execute("INSERT INTO series_shapes(series_id,data) VALUES(?,?) ON CONFLICT(series_id) DO UPDATE SET data=excluded.data", (sid, data))
        c.commit()
    return {"ok": True, "n": len(shapes)}


@app.post("/api/series/{sid}/items")
def series_add(sid: int, body: Dict[str, Any] = Body(...)):
    s = _series(sid)
    ids = [int(i) for i in body.get("ids") or []]
    with db.write_lock:
        c = db.conn()
        existing = {r["photo_id"] for r in c.execute("SELECT photo_id FROM series_items WHERE series_id=?", (sid,)).fetchall()}
        maxy = c.execute("SELECT MAX(y) m FROM series_items WHERE series_id=?", (sid,)).fetchone()["m"]
        fr = c.execute("SELECT MAX(y+h) m FROM series_frames WHERE series_id=?", (sid,)).fetchone()["m"]
        base_y = max((maxy or 0) + 150, (fr or 0) + 40)
        new = [i for i in ids if i not in existing]
        for k, pid in enumerate(new):
            c.execute("INSERT INTO series_items(series_id,photo_id,x,y,ord) VALUES(?,?,?,?,NULL)",
                      (sid, pid, 40 + (k % 8) * 165, base_y + (k // 8) * 140))
        c.commit()
    moved = series_mod.moved_count(sid, new)
    series_mod.after_add(sid, new)  # their place in the order; in a folder: out of its other series, onto its board
    if new and config.write_series_tags:
        set_meta({"ids": new, "attach": [series_mod.tag_of(s)]})
    return {"added": len(new), "moved": moved}


@app.post("/api/series/{sid}/remove")
def series_remove(sid: int, body: Dict[str, Any] = Body(...)):
    s = _series(sid)
    ids = [int(i) for i in body.get("ids") or []]
    with db.write_lock:
        c = db.conn()
        for pid in ids:
            c.execute("DELETE FROM series_items WHERE series_id=? AND photo_id=?", (sid, pid))
        c.commit()
    series_mod.after_remove(sid, ids)
    tag = series_mod.tag_of(s)
    ids = [i for i in dict.fromkeys(db.pid_of(i) for i in ids) if tag not in series_mod.still_tags(db.conn(), i)]  # not while a copy stays
    if ids and config.write_series_tags:
        set_meta({"ids": ids, "detach": [tag]})
    return {"ok": True}


@app.put("/api/series/{sid}/board")
def series_save(sid: int, body: Dict[str, Any] = Body(...)):
    _series(sid)
    with db.write_lock:
        c = db.conn()
        for it in body.get("items") or []:
            # the order is not taken from the client (an "ord" it sends is ignored): while the board is linked the
            # server reads it from the places, otherwise the strip keeps it (series.py)
            c.execute("UPDATE series_items SET x=?, y=? WHERE series_id=? AND photo_id=?",
                      (float(it.get("x", 0)), float(it.get("y", 0)), sid, int(it["id"])))
        if "frames" in body:
            keep = []
            for f in body["frames"]:
                vals = (f.get("label") or "", float(f["x"]), float(f["y"]), float(f["w"]), float(f["h"]), int(bool(f.get("maybe"))),
                        str(f.get("color") or "")[:20], str(f.get("border") or "")[:10])
                cur = None
                if f.get("id"):
                    cur = c.execute("UPDATE series_frames SET label=?,x=?,y=?,w=?,h=?,maybe=?,color=?,border=? WHERE id=? AND series_id=?", vals + (int(f["id"]), sid))
                if cur is not None and cur.rowcount:
                    keep.append(int(f["id"]))
                else:  # new, or brought back by undo after it was deleted
                    cur = c.execute("INSERT INTO series_frames(label,x,y,w,h,maybe,color,border,series_id) VALUES(?,?,?,?,?,?,?,?,?)", vals + (sid,))
                    keep.append(cur.lastrowid)
            if keep:
                c.execute("DELETE FROM series_frames WHERE series_id=? AND id NOT IN (%s)" % ",".join(str(k) for k in keep), (sid,))
            else:
                c.execute("DELETE FROM series_frames WHERE series_id=?", (sid,))
        c.commit()
    series_mod.after_board_save(sid)
    return series_board(sid)


# ------------------------------------------------ add to a board by folders / criteria
ADD_LIMIT = 3000
CELL_W, CELL_H = 160, 115  # board grid cell; tiles are at most 150 x 105 (same sizes as the web board)


def _tile(w, h, o):
    w, h = (w or 3), (h or 2)
    if o in (5, 6, 7, 8):
        w, h = h, w
    r = w / h
    return (150, round(150 / r)) if r >= 1 else (round(105 * r), 105)


def _add_criteria_key(sid: int) -> str:
    return "series_add.%d" % sid


def _match(sid: int, filters: Dict[str, Any], sort: List[Dict[str, str]]):
    f = dict(filters or {})
    for k in ("series", "ids", "not_in_series"):
        f.pop(k, None)
    if not any(f.get(k) for k in ("folders", "folder", "ratings", "labels", "tags", "tag", "lenses", "cameras", "formats", "date_from", "date_to", "dates", "q", "edited", "preview", "exports", "month", "names")):
        raise HTTPException(400, "pick at least one folder or criterion")
    c = db.conn()
    where, args, join = query.build_where(f)
    total = c.execute("SELECT COUNT(*) n FROM photos p%s WHERE %s" % (join, where), args).fetchone()["n"]
    f["not_in_series"] = sid
    where, args, join = query.build_where(f)
    order = query.build_order(sort or [{"f": "taken", "d": "asc"}, {"f": "name", "d": "asc"}], 1, False)
    rows = c.execute("SELECT p.id, p.folder, p.width, p.height, p.orientation, p.preview_ver FROM photos p%s WHERE %s ORDER BY %s"
                     % (join, where, order), args).fetchall()
    return total, rows


@app.post("/api/series/{sid}/match")
def series_match(sid: int, body: Dict[str, Any] = Body(...)):
    """Dry run for the board's Add photos panel: how many match, how many are new, a few to preview."""
    _series(sid)
    total, rows = _match(sid, body.get("filters") or {}, body.get("sort") or [])
    folders: Dict[str, int] = {}
    for r in rows:
        folders[r["folder"]] = folders.get(r["folder"], 0) + 1
    return {"total": total, "new": len(rows), "limit": ADD_LIMIT, "folders": len(folders),
            "sample": [{"id": r["id"], "v": r["preview_ver"]} for r in rows[:14]], "names_missing": names_missing(body.get("filters") or {})}


def names_missing(filters: Dict[str, Any]) -> List[str]:
    """Names typed in Add photos that no photo matching the other criteria has (to say which were not found)."""
    names = query.name_tokens(filters.get("names"))
    if not names:
        return []
    f = {k: v for k, v in filters.items() if k not in ("series", "ids", "not_in_series", "series_folder")}
    where, args, join = query.build_where(f)
    files = [r["filename"].lower() for r in db.conn().execute("SELECT p.filename FROM photos p%s WHERE %s" % (join, where), args).fetchall()]
    return [n for n in names if not any(n.lower() in x for x in files)][:200]


@app.post("/api/series/{sid}/add-matching")
def series_add_matching(sid: int, body: Dict[str, Any] = Body(...)):
    """Add every photo matching folders/criteria that isn't on the board yet, laid out in a grid.

    target: {"frame": <frame id>} (an existing frame or maybe pile), {"new": true} (one new frame),
    or {"per_folder": true} (one new frame per folder, named after it). Frames grow to fit; whatever
    sits below a grown frame moves down with it."""
    s = _series(sid)
    filters = body.get("filters") or {}
    sort = body.get("sort") or []
    target = body.get("target") or {"new": True}
    _, rows = _match(sid, filters, sort)
    rows = rows[:ADD_LIMIT]
    if not rows:
        return {"added": 0}
    with db.write_lock:
        c = db.conn()
        frames = [dict(r) for r in c.execute("SELECT id,label,x,y,w,h,maybe,color,border FROM series_frames WHERE series_id=? ORDER BY id", (sid,)).fetchall()]
        items = [dict(r) for r in c.execute(
            "SELECT si.photo_id id, si.x, si.y, p.width, p.height, p.orientation FROM series_items si JOIN photos p ON p.id=si.photo_id % 1000000000 "
            "WHERE si.series_id=?", (sid,)).fetchall()]
        for it in items:
            it["tw"], it["th"] = _tile(it["width"], it["height"], it["orientation"])
            it["x"], it["y"] = it["x"] or 0, it["y"] or 0

        def inside(it, f):
            cx, cy = it["x"] + it["tw"] / 2, it["y"] + it["th"] / 2
            return f["x"] <= cx <= f["x"] + f["w"] and f["y"] <= cy <= f["y"] + f["h"]

        def bottom_of_all():
            return max([f["y"] + f["h"] for f in frames] + [it["y"] + it["th"] for it in items] + [0])

        def place(f, group, start_y):
            cols = max(1, int((f["w"] - 32) // CELL_W))
            for k, r in enumerate(group):
                tw, th = _tile(r["width"], r["height"], r["orientation"])
                x = f["x"] + 16 + (k % cols) * CELL_W + (150 - tw) // 2
                y = start_y + (k // cols) * CELL_H + (105 - th) // 2
                c.execute("INSERT OR IGNORE INTO series_items(series_id,photo_id,x,y,ord) VALUES(?,?,?,?,NULL)", (sid, r["id"], x, y))
                items.append({"id": r["id"], "x": x, "y": y, "tw": tw, "th": th})
            rows_n = (len(group) + cols - 1) // cols
            return start_y + rows_n * CELL_H

        def new_frame(label, n):
            cols = min(8, max(5, int((n * 1.5) ** 0.5) + 1))
            rows_n = (n + cols - 1) // cols
            f = {"label": label, "x": 40, "y": bottom_of_all() + 40 if (frames or items) else 40,
                 "w": 32 + cols * CELL_W, "h": 50 + rows_n * CELL_H, "maybe": 0}
            f["id"] = c.execute("INSERT INTO series_frames(series_id,label,x,y,w,h,maybe) VALUES(?,?,?,?,?,?,0)",
                                (sid, f["label"], f["x"], f["y"], f["w"], f["h"])).lastrowid
            frames.append(f)
            return f

        def next_label():
            nums = [int(f["label"]) for f in frames if not f["maybe"] and str(f["label"]).isdigit()]
            return str((max(nums) if nums else 0) + 1).zfill(2)

        if target.get("frame"):
            f = next((x for x in frames if x["id"] == int(target["frame"])), None)
            if not f:
                raise HTTPException(400, "that frame no longer exists")
            old_bottom = f["y"] + f["h"]
            mine = [it for it in items if inside(it, f)]
            start = max([f["y"] + 40] + [it["y"] + it["th"] + 14 for it in mine])
            others_below = [it for it in items if not inside(it, f) and it["y"] >= old_bottom - 1]
            frames_below = [x for x in frames if x is not f and x["y"] >= old_bottom - 1]
            end = place(f, rows, start)
            grow = end + 10 - old_bottom
            if grow > 0:
                f["h"] += grow
                c.execute("UPDATE series_frames SET h=? WHERE id=?", (f["h"], f["id"]))
                for x in frames_below:
                    x["y"] += grow
                    c.execute("UPDATE series_frames SET y=? WHERE id=?", (x["y"], x["id"]))
                for it in others_below:
                    c.execute("UPDATE series_items SET y=? WHERE series_id=? AND photo_id=?", (it["y"] + grow, sid, it["id"]))
        elif target.get("per_folder"):
            groups: Dict[str, list] = {}
            for r in rows:
                groups.setdefault(r["folder"], []).append(r)
            for folder, group in groups.items():
                f = new_frame(folder.rsplit("/", 1)[-1] or folder or "Root", len(group))
                place(f, group, f["y"] + 40)
        else:
            f = new_frame(str(target.get("label") or "").strip() or next_label(), len(rows))
            place(f, rows, f["y"] + 40)
        c.commit()
    db.set_setting(_add_criteria_key(sid), json.dumps({"filters": filters, "target": target}))
    ids = [r["id"] for r in rows]
    series_mod.after_add(sid, ids)
    if config.write_series_tags:
        set_meta({"ids": ids, "attach": [series_mod.tag_of(s)]})
    return {"added": len(ids)}


# ---------------------------------------------------------------- agents + jobs (hand-off to darktable)
from . import transfers  # noqa: E402  batches of photos sent to a device: totals, Stop, Resume (see transfers.py)
from . import sendplace  # noqa: E402  R21: where a photo was sent from (see sendplace.py)
from . import identity  # noqa: E402  device names, renames from LPL, one computer under two ids (see identity.py)
from . import shared  # noqa: E402  shared darktable styles, presets and module layouts (R11, see shared.py)
from . import luts  # noqa: E402  the LUT folder: lut 3D files carried between devices (R19, see luts.py)

app.include_router(transfers.router)
app.include_router(identity.router)
app.include_router(shared.router)
from . import sameness  # noqa: E402  same result on every device (sameness.py)
app.include_router(sameness.router)
app.include_router(luts.router)
app.include_router(tokens.router)  # per-device tokens (R7)
from . import hosting  # noqa: E402  a PC hosting its own folders for its other devices (docs/host-from-pc.md)
app.include_router(hosting.router)
from . import nasworker  # noqa: E402  the NAS as a worker: darktable's engine in the container (docs/nas-worker.md)
app.include_router(nasworker.router)
from . import download  # noqa: E402  photo downloads, one or a zip (8 Dec 2026)
app.include_router(download.router)
from . import autorender  # noqa: E402
app.include_router(autorender.router)
from . import notices  # noqa: E402
app.include_router(notices.router)
from . import selfupdate  # noqa: E402  update LPL from the app: pull the new image, swap the container (docs/self-update.md)
app.include_router(selfupdate.router)


def list_agents() -> List[dict]:
    """Every agent, in a stable order that does not change with heartbeats: by name (case-insensitive), then id.
    (Ordered by last_seen, two devices swapped places on every refresh.)"""
    out = []
    t = time.time()
    rows = db.conn().execute("SELECT * FROM agents").fetchall()
    for r in sorted(rows, key=lambda r: ((r["name"] or r["id"] or "").casefold(), r["id"])):
        d = dict(r)
        d["state"] = json.loads(d["state"] or "{}")
        d["online"] = (t - (d["last_seen"] or 0)) < AGENT_ONLINE_SECONDS
        if not d["online"]:  # a device that stopped reporting is not downloading or syncing anything any more
            for it in d["state"].get("working_set") or []:
                if isinstance(it, dict):
                    it.pop("step", None)
                    it.pop("progress", None)
        out.append(d)
    transfers.decorate(out)  # caps, transfer, stopped, failed, folded
    identity.decorate(out)   # same_machine, renaming, merged_from
    tokens.access_of(db.conn(), out)  # own key / shared password / key revoked (R7)
    return out


def _clean_progress(ws) -> None:
    """Working-set items may carry step ("downloading", "sending edit", "rendering preview", "sending preview")
    and progress (0 to 1) while a device copies or syncs a photo. Kept with the item as sent; a progress that is
    not a number is dropped, one outside 0..1 is clamped. Items without them are left as they are."""
    if not isinstance(ws, list):
        return
    for it in ws:
        if not isinstance(it, dict):
            continue
        if "step" in it and not (isinstance(it["step"], str) and it["step"].strip()):
            it.pop("step")
        elif "step" in it:
            it["step"] = it["step"].strip()[:40]
        if "version" in it and (isinstance(it["version"], bool) or not isinstance(it["version"], int) or it["version"] < 0):
            it.pop("version")  # R17: the version of the photo that is checked out (0 = the original)
        if "progress" in it:
            p = it["progress"]
            if isinstance(p, bool) or not isinstance(p, (int, float)) or p != p:
                it.pop("progress")
            else:
                it["progress"] = max(0.0, min(1.0, float(p)))


@app.get("/api/agents")
def agents():
    return {"agents": list_agents(), "server_time": time.time()}


@app.delete("/api/agents/{aid}")
def agent_forget(aid: str):
    with db.write_lock:
        db.conn().execute("DELETE FROM agents WHERE id=?", (aid,))
        db.conn().commit()
    return {"ok": True}


@app.post("/api/agents/heartbeat")
def heartbeat(request: Request, body: Dict[str, Any] = Body(...)):
    aid = str(body.get("id") or "")[:80]
    if not aid:
        raise HTTPException(400, "agent id required")
    dev = getattr(request.state, "device", None)
    if dev is not None and dev["agent"] != aid:
        raise HTTPException(403, "this key belongs to another device")
    state = body.get("state") or {}
    if isinstance(state, dict):
        _clean_progress(state.get("working_set"))
    with db.write_lock:
        c = db.conn()
        was_new = c.execute("SELECT 1 FROM agents WHERE id=?", (aid,)).fetchone() is None
        name, said = identity.name_for(c, aid, body)  # a rename given in LPL wins until the device has taken it
        c.execute("INSERT INTO agents(id,name,os,last_seen,state) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                  "name=excluded.name, os=excluded.os, last_seen=excluded.last_seen, state=excluded.state",
                  (aid, name, body.get("os"), time.time(), json.dumps(state)))
        identity.after_heartbeat(c, aid, body, was_new, time.time())  # the same computer under an old id: merged
        # an Android agent (the darktable phone app) only takes jobs addressed to it, never ones meant for any PC
        anyone = "" if body.get("os") == "android" else " OR agent_id IS NULL"
        now = time.time()
        _render_jobs_on_heartbeat(c, aid, state if isinstance(state, dict) else {}, now)
        shared.auto_update(c, aid, transfers.clean_caps(body.get("caps")) or transfers.caps_of(c, aid), now)
        jobs = c.execute("SELECT * FROM jobs WHERE status='queued' AND (agent_id=?%s) ORDER BY id" % anyone, (aid,)).fetchall()
        if config.job_retry_seconds > 0:
            # taken by this agent long ago and never reported done (the app died, or the report got lost): again
            # (attempts is 0 for jobs taken before LPL counted them: those are left alone, they may be weeks old)
            jobs += c.execute("SELECT * FROM jobs WHERE status='taken' AND agent_id=? AND taken<? AND attempts BETWEEN 1 AND ? ORDER BY id",
                              (aid, now - config.job_retry_seconds, JOB_MAX_HANDOUTS - 1)).fetchall()
        out = []
        for j in jobs:
            if config.host and aid == config.host_agent and j["kind"] not in ("render", "export"):
                # an unaddressed job taken by the hosting PC's own agent: its photos are already there, so darktable
                # opens the originals in place; no copy of the host's photos onto the host
                c.execute("UPDATE jobs SET status='done', taken=?, ended=?, agent_id=? WHERE id=?", (now, now, aid, j["id"]))
                transfers.on_done(c, j["id"], {"status": "done"})
                hosting.in_place(j["kind"], json.loads(j["payload"] or "{}"))
                continue
            c.execute("UPDATE jobs SET status='taken', taken=?, agent_id=?, attempts=COALESCE(attempts,0)+1 WHERE id=?",
                      (now, aid, j["id"]))
            payload = json.loads(j["payload"] or "{}")
            # the caps of THIS heartbeat count (they are stored only after the jobs are handed out): a job waiting for a phone
            # that announces `place` for the first time (app updated, or a new device row) must keep its place (P9e)
            if "place" in payload and "place" not in (transfers.clean_caps(body.get("caps")) or transfers.caps_of(c, aid)):
                payload = {k: v for k, v in payload.items() if k != "place"}  # R21: only for an app that announced the cap
            if j["kind"] == "render" and (j["attempts"] or 0) > 0:
                payload = _render_left(c, j, payload)  # handed out again: not the photos rendered since it was made
            out.append({"id": j["id"], "kind": j["kind"], "payload": payload})
        extra = transfers.on_heartbeat(c, aid, body, out, now)  # nothing for a device that announces no caps
        stop_render = [r[0] for r in c.execute("SELECT id FROM jobs WHERE agent_id=? AND kind='render' AND status='stopping'", (aid,))]
        rs = (state if isinstance(state, dict) else {}).get("render")
        if isinstance(rs, dict) and rs.get("ended") is None and isinstance(rs.get("job"), int) and rs["job"] not in stop_render:
            st = c.execute("SELECT status FROM jobs WHERE id=?", (rs["job"],)).fetchone()
            if st and st[0] in ("stopped", "done", "failed"):  # stopped while the PC was away, and it is still at it
                stop_render.append(rs["job"])
        if stop_render:  # render jobs to stop (POST /api/previews/render/{jid}/stop), said until the job is done
            extra = {**extra, "stop_render": stop_render}
        if transfers.caps_of(c, aid):  # R18: what this server can do, for a device that announces caps (others: no new key)
            extra = {**extra, "server_caps": exports.SERVER_CAPS + shared.SERVER_CAPS + luts.SERVER_CAPS
                                    + tokens.SERVER_CAPS + sendplace.SERVER_CAPS + nasworker.SERVER_CAPS}
        c.commit()
    return {"jobs": out, "server_time": time.time(), **extra, **said}


@app.post("/api/jobs")
def job_create(body: Dict[str, Any] = Body(...)):
    kind = body.get("kind")
    if kind not in ("edit", "sync", "release", "open", "forget", "render"):
        raise HTTPException(400, "unknown job")
    pl = body.get("payload")
    if isinstance(pl, dict) and isinstance(pl.get("ids"), list):  # a copy on a board (db.COPY) is its photo
        pl["ids"] = list(dict.fromkeys(db.pid_of(int(i)) for i in pl["ids"] if str(i).lstrip("-").isdigit()))
    if config.local:
        if kind not in ("edit", "open"):
            return {"id": 0, "agent_id": "local", "message": "Nothing to sync: local photos are edited in place."}
        from . import localedit
        try:
            return {"id": 0, "agent_id": "local", "message": localedit.open_photos((body.get("payload") or {}).get("ids") or [])}
        except Exception as e:
            raise HTTPException(500, str(e))
    if isinstance(body.get("payload"), dict) and "place" in body["payload"]:
        body = {**body, "payload": {**body["payload"], "place": sendplace.clean_place(body["payload"]["place"])}}
        if not body["payload"]["place"]:
            del body["payload"]["place"]
    agent_id = body.get("agent_id")
    if not agent_id:
        # never pick a phone by itself, nor the NAS's own worker (it takes only render and processing jobs)
        online = [a for a in list_agents() if a["online"] and a["os"] not in ("android", "nas")]
        agent_id = online[0]["id"] if len(online) == 1 else None
    if config.host and agent_id and agent_id == config.host_agent and kind != "render":
        return {"id": 0, "agent_id": agent_id, "message": hosting.in_place(kind, body.get("payload") or {})}
    with db.write_lock:
        c = db.conn()
        cur = c.execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                        (agent_id, kind, json.dumps(body.get("payload") or {}), time.time()))
        if kind == "edit":
            transfers.register(c, cur.lastrowid, agent_id, body.get("payload") or {})
        c.commit()
    return {"id": cur.lastrowid, "agent_id": agent_id}


# ---------------------------------------------------------------- previews that show the edit (darktable-cli on a PC)
# The NAS has no darktable, so a photo's preview is the camera's JPEG until a PC sends darktable's rendering: the bridge
# when you leave a photo in darkroom, the agent itself (darktable-cli) after any other sync, or a "render" job for
# photos already on the NAS. A preview is stale when the photo has darktable edits and the preview is not a rendering
# from after the XMP's last change.
STALE_SQL = query.STALE_PREVIEW.replace("p.", "")  # the library filter "preview not updated" uses the same rule


def _render_agents(c):
    from . import transfers
    return [a for a in list_agents() if a["online"] and a["os"] != "android" and "render" in transfers.caps_of(c, a["id"])]


def _why_no_render(c) -> str:
    """The 409's message: for each PC that is online, why it cannot render (darktable-cli missing, or an agent from
    before rendering); or that none is online."""
    from . import transfers
    pcs = [a for a in list_agents() if a["online"] and a["os"] != "android"]
    if not pcs:
        return "No PC is online. Start the agent on a PC with darktable, then try again."
    why = []
    for a in pcs:
        r = (a.get("state") or {}).get("render_unavailable")
        if r:
            why.append("%s: %s" % (a["name"] or a["id"], r))
        elif "render" not in transfers.caps_of(c, a["id"]):
            why.append("%s: its agent is from before preview rendering, update it" % (a["name"] or a["id"]))
    return "No PC can render with darktable right now. " + "; ".join(why) + "."


def _render_ids(c, body) -> list:
    """Which photos a render request means. ids: those (the edited ones among them). stale: every out-of-date one.
    series / series_folder (with its subfolders, their series and the photos on its board) / folder (a library folder
    with its subfolders): the edited photos there whose preview is out of date, or all edited ones with all=true."""
    if body.get("stale"):
        return [r[0] for r in c.execute("SELECT id FROM photos WHERE " + STALE_SQL + " ORDER BY id")]
    if body.get("ids") is not None:
        want = [int(i) for i in body.get("ids") or [] if str(i).isdigit()][:5000]
        if not want:
            return []
        q = ",".join("?" * len(want))
        have = {r[0] for r in c.execute("SELECT id FROM photos WHERE edited=1 AND id IN (%s)" % q, want)}
        return [i for i in want if i in have]
    cond = "edited=1" if body.get("all") else STALE_SQL
    if body.get("series") is not None:
        rows = c.execute("SELECT p.id FROM series_items si JOIN photos p ON p.id=si.photo_id % 1000000000 WHERE si.series_id=? AND "
                         + cond + " ORDER BY si.ord NULLS LAST, p.id", (int(body["series"]),)).fetchall()
        return list(dict.fromkeys(r[0] for r in rows))  # a photo in it twice (a copy) once
    if body.get("series_folder") is not None:
        from . import series as series_mod
        fids = series_mod.folder_ids(c, int(body["series_folder"]))
        if not fids:
            return []
        q = ",".join("?" * len(fids))
        rows = c.execute("SELECT DISTINCT p.id FROM photos p WHERE " + cond + " AND (p.id IN (SELECT si.photo_id %% 1000000000 FROM "
                         "series_items si JOIN series s ON s.id=si.series_id WHERE s.folder_id IN (%s)) OR p.id IN "
                         "(SELECT photo_id %% 1000000000 FROM folder_items WHERE folder_id IN (%s))) ORDER BY p.id" % (q, q), fids + fids).fetchall()
        return [r[0] for r in rows]
    if isinstance(body.get("folder"), str):
        f = body["folder"].strip("/")
        like = f.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"
        rows = c.execute("SELECT id FROM photos WHERE " + cond + " AND (folder=? OR folder LIKE ? ESCAPE '\\') ORDER BY relpath",
                         (f, like)).fetchall()
        return [r[0] for r in rows]
    return []


def _render_jobs_on_heartbeat(c, aid: str, state: dict, now: float) -> None:
    """Render jobs and a PC that sleeps or restarts. While the agent reports a render job running, the job counts as
    freshly taken (a long job is never handed out a second time beside itself). When the agent started after it took a
    render job that it no longer reports running (the PC was restarted, or the agent), the job is queued again at once,
    within the hand-out limit; one being stopped is simply stopped."""
    r = state.get("render") if isinstance(state.get("render"), dict) else None
    running = r.get("job") if r and r.get("ended") is None and isinstance(r.get("job"), int) else None
    if running is not None:
        c.execute("UPDATE jobs SET taken=? WHERE id=? AND agent_id=? AND kind='render' AND status IN ('taken','stopping')",
                  (now, running, aid))
    started = state.get("agent_started")
    if isinstance(started, (int, float)):
        c.execute("UPDATE jobs SET status='stopped' WHERE agent_id=? AND kind='render' AND status='stopping' AND taken<? "
                  "AND id IS NOT ?", (aid, started, running))
        c.execute("UPDATE jobs SET status='queued' WHERE agent_id=? AND kind='render' AND status='taken' AND taken<? "
                  "AND id IS NOT ? AND COALESCE(attempts,0)<?", (aid, started, running, JOB_MAX_HANDOUTS))


def _render_left(c, job, payload: dict) -> dict:
    """A render job handed out again: leave out the photos whose preview arrived after the job was made."""
    ids = [i for i in payload.get("ids") or [] if isinstance(i, int)]
    if not ids:
        return payload
    q = ",".join("?" * len(ids))
    done = {r[0] for r in c.execute("SELECT id FROM photos WHERE id IN (%s) AND preview_src='rendered' AND preview_ts>=?" % q,
                                    ids + [job["created"] or 0])}
    return {**payload, "ids": [i for i in ids if i not in done]}


@app.post("/api/previews/count")
def previews_count(body: Dict[str, Any] = Body(...)):
    """How many photos a render request would cover (same body as /api/previews/render), for the menus' labels."""
    return {"count": len(_render_ids(db.conn(), body))}


@app.post("/api/previews/render/{jid}/stop")
def previews_render_stop(jid: int):
    """Stop a render job: one not handed out yet never starts; a running one stops after the batch in hand. When its
    PC is offline (asleep, shut down) the job is stopped at once: it is not handed out again when the PC is back, and
    if the PC comes back still running it, the heartbeat tells it to stop."""
    with db.write_lock:
        c = db.conn()
        j = c.execute("SELECT status, kind, agent_id FROM jobs WHERE id=?", (jid,)).fetchone()
        if not j or j["kind"] not in BAR_KINDS:
            raise HTTPException(404, "no such render job")
        online = any(a["id"] == j["agent_id"] and a["online"] for a in list_agents())
        if j["status"] == "queued" or (j["status"] in ("taken", "stopping") and not online):
            c.execute("UPDATE jobs SET status='stopped', ended=? WHERE id=?", (time.time(), jid))
        elif j["status"] == "taken":
            c.execute("UPDATE jobs SET status='stopping' WHERE id=?", (jid,))
        c.commit()
    return {"ok": True}


@app.post("/api/previews/render/{jid}/clear")
def previews_render_clear(jid: int):
    """Take a render job off the bar at the top (stopping it first if it has not ended)."""
    with db.write_lock:
        c = db.conn()
        j = c.execute("SELECT status, kind FROM jobs WHERE id=?", (jid,)).fetchone()
        if not j or j["kind"] not in BAR_KINDS:
            raise HTTPException(404, "no such render job")
    if j["status"] in ("queued", "taken", "stopping"):
        previews_render_stop(jid)
    with db.write_lock:
        db.conn().execute("UPDATE jobs SET hidden=1 WHERE id=?", (jid,))
        db.conn().commit()
    return {"ok": True}


RENDER_SHOW_ENDED = 60  # seconds an ended render job stays on the bar
# the bar shows the PCs' render jobs and the NAS worker's jobs (render, AI, export, its benchmark: nasworker.py)
BAR_KINDS = ("render", "rawdenoise", "denoise", "upscale", "export", "bench")


@app.get("/api/previews/jobs")
def previews_jobs():
    """The bar at the top: render jobs not cleared that are waiting, running, being stopped, or ended in the last
    minute; with their PC, its last progress report for that job (if any) and whether it is online."""
    c = db.conn()
    agents = {a["id"]: a for a in list_agents()}
    out = []
    for j in c.execute("SELECT * FROM jobs WHERE kind IN (%s) AND COALESCE(hidden,0)=0 AND (status IN "
                       "('queued','taken','stopping') OR ended>?) ORDER BY id" % ",".join("?" * len(BAR_KINDS)),
                       BAR_KINDS + (time.time() - RENDER_SHOW_ENDED,)):
        a = agents.get(j["agent_id"]) or {}
        r = (a.get("state") or {}).get("render")
        prog = r if isinstance(r, dict) and r.get("job") == j["id"] else None
        try:
            total = len(json.loads(j["payload"] or "{}").get("ids") or [])
        except ValueError:
            total = 0
        out.append({"id": j["id"], "kind": j["kind"], "status": j["status"], "agent_id": j["agent_id"],
                    "agent_name": a.get("name") or j["agent_id"], "online": bool(a.get("online")), "total": total,
                    "created": j["created"], "ended": j["ended"], "progress": prog})
    return {"jobs": out}


@app.get("/api/previews/stale")
def previews_stale():
    """How many edited photos still show a preview from before their edit, and which PCs can render them now."""
    c = db.conn()
    n = c.execute("SELECT COUNT(*) FROM photos WHERE " + STALE_SQL).fetchone()[0]
    agents = _render_agents(c)
    def with_(a):
        w = (a.get("state") or {}).get("render_with")
        return w.get("version") if isinstance(w, dict) else None
    return {"count": n, "agents": [{"id": a["id"], "name": a["name"], "darktable": with_(a)} for a in agents],
            **({} if agents else {"why": _why_no_render(c)})}


@app.post("/api/previews/render")
def previews_render(body: Dict[str, Any] = Body(...)):
    """Which photos: see _render_ids. agent_ids (or agent_id): the PCs to render on, the photos split between them in
    runs; none given: the first online PC that can render. One "render" job per PC; the PC downloads each photo and
    its XMP, renders with darktable-cli and posts the JPEG to /api/photos/{id}/preview."""
    c = db.conn()
    ids = _render_ids(c, body)
    if not ids:
        return {"id": None, "count": 0, "agent_id": None}
    agents = _render_agents(c)
    want = body.get("agent_ids") or ([body["agent_id"]] if body.get("agent_id") else [])
    chosen = [a for a in agents if a["id"] in want] if want else agents[:1]
    if not chosen:
        raise HTTPException(409, _why_no_render(c))
    # split among the chosen PCs in runs of photos next to each other (a series' order stays together per PC)
    k = len(chosen)
    size = -(-len(ids) // k)
    parts = [ids[i * size:(i + 1) * size] for i in range(k)]
    jobs = []
    with db.write_lock:
        c = db.conn()
        for a, part in zip(chosen, parts):
            if not part:
                continue
            jid = c.execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                            (a["id"], "render", json.dumps({"ids": part}), time.time())).lastrowid
            jobs.append({"id": jid, "agent_id": a["id"], "agent_name": a["name"], "count": len(part)})
        c.commit()
    first = jobs[0]
    return {"id": first["id"], "count": len(ids), "agent_id": first["agent_id"],
            "agent_name": " and ".join(j["agent_name"] for j in jobs), "jobs": jobs}


@app.get("/api/jobs")
def jobs_list():
    rows = db.conn().execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 50").fetchall()
    return {"jobs": [dict(r, payload=json.loads(r["payload"] or "{}")) for r in rows]}


@app.post("/api/jobs/{jid}/done")
def job_done(jid: int, body: Dict[str, Any] = Body(default={})):
    with db.write_lock:
        db.conn().execute("UPDATE jobs SET status=?, ended=? WHERE id=?", (body.get("status") or "done", time.time(), jid))
        transfers.on_done(db.conn(), jid, body)
        db.conn().commit()
    return {"ok": True}


_SHA_CACHE: Dict[tuple, str] = {}


def _file_sha256(p) -> tuple:
    """(sha256 hex, size) of a file, hashed once per path + mtime + size (RAWs are 20 MB and more)."""
    st = p.stat()
    key = (str(p), st.st_mtime_ns, st.st_size)
    h = _SHA_CACHE.get(key)
    if h is None:
        d = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                d.update(chunk)
        h = d.hexdigest()
        if len(_SHA_CACHE) >= 4096:
            _SHA_CACHE.clear()
        _SHA_CACHE[key] = h
    return h, st.st_size


@app.get("/api/photos/{pid}/checkout")
def checkout(pid: int, agent: str = ""):
    """What an agent needs to take a photo. With agent=<id> whose heartbeat caps contain "versions" the answer also
    lists the versions (R17). Any agent's answer also names the series the photo is in (`series_places`)."""
    r = photo_row(pid)
    out = {"id": pid, "relpath": r["relpath"], "filename": r["filename"], "size": r["size"], "mtime": r["mtime"],
           "meta_mtime": r["meta_mtime"], "server_time": time.time()}
    p = scanner.abs_of(r["relpath"])
    try:
        out["sha256"], out["size"] = _file_sha256(p)   # of the file on disk, so a download can be checked
    except OSError:
        pass   # file missing: the old answer (the app finds out at /original)
    if agent:
        out["series_places"] = sendplace.series_places(db.conn(), [pid])[pid]
    if agent and "versions" in transfers.caps_of(db.conn(), agent[:80]):
        vs = [{"n": v["n"], "name": v["name"], "mtime": v["mtime"], "size": v["size"], "has_file": v["has_file"]}
              for v in versions.list_versions(pid)]
        out["versions"] = vs
        out["cover"] = versions.cover_of(pid)
        out["next"] = versions.next_n(pid)
        versions.record_checkout(agent[:80], pid, [v["n"] for v in vs])
    return out


@app.post("/api/photos/series-places")
def photos_series_places(body: Dict[str, Any] = Body(...)):
    """{"ids": [...]} -> {"places": {"<id>": [[name, ...], ...]}}: the series each photo is in now, for an app that holds
    the photos and files them by series (at most 2000 ids)."""
    ids = body.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) or len(ids) > 2000:
        raise HTTPException(400, "ids must be a list of at most 2000 photo ids")
    return {"places": sendplace.series_places(db.conn(), list(dict.fromkeys(ids)))}


@app.get("/api/photos/{pid}/original")
def original(pid: int):
    r = photo_row(pid)
    p = scanner.abs_of(r["relpath"])
    if not p.is_file():
        raise HTTPException(404, "file missing on NAS")
    return FileResponse(p, media_type="application/octet-stream", filename=r["filename"])


@app.get("/api/photos/{pid}/xmp")
def get_xmp(pid: int, version: Optional[int] = None):
    n = _version_arg(version)
    r = photo_row(pid)
    sc = versions.version_path(scanner.abs_of(r["relpath"]), n)
    if sc.is_file():
        data = sc.read_bytes()
    elif n:
        raise HTTPException(404, "no such version")
    else:
        m = versions.meta_of(pid, 0) if versions.has_rows(pid) else {"rating": r["rating"], "labels": db.photo_labels(pid), "tags": db.photo_tags(pid)}
        data = xmp.apply_meta(None, rating=m["rating"], labels=m["labels"],
                              tags=[t for t in m["tags"] if not t.startswith("darktable|")],
                              category_tags=category_tags())
    return Response(data, media_type="application/rdf+xml")


@app.delete("/api/photos/{pid}/xmp")
def delete_xmp(pid: int, version: Optional[int] = None):
    """Delete a version (R17): LPL moves its sidecar to the backup folder, it does not erase it. Version 0 is never
    deleted this way."""
    n = _version_arg(version)
    if n == 0:
        raise HTTPException(400, "version 0 cannot be deleted")
    r = photo_row(pid)
    with db.write_lock:
        if not versions.row_of(pid, n) and not versions.version_path(scanner.abs_of(r["relpath"]), n).is_file():
            raise HTTPException(404, "no such version")
        dest = versions.delete(pid, n, scanner.abs_of(r["relpath"]), r["relpath"])
        db.conn().commit()
    autotag.mark([pid])
    return {"ok": True, "moved_to": str(dest) if dest else None, "cover": versions.cover_of(pid), "versions": versions.list_versions(pid)}


def _posting_agent(pid: int, agent: str) -> Optional[str]:
    """The agent that posted an XMP: the one it names (agent=<id>), else, for agents that do not send it yet,
    the only device that has the photo in its working set; None when that is not exactly one."""
    if agent:
        return agent[:80]
    having = [a["id"] for a in list_agents()
              if any(isinstance(w, dict) and w.get("id") == pid for w in (a["state"].get("working_set") or []))]
    return having[0] if len(having) == 1 else None


def _record_post(pid: int, sc: Path, new_hist: list, source: str, agent_id: Optional[str], version: int = 0) -> None:
    """Before the posted XMP replaces sc: record it as an edit event, compared with the file it replaces.
    If that file had changed since LPL last recorded it (darktable on a PC that wrote to the NAS directly),
    that change is recorded first, as edited outside LPL. Caller holds db.write_lock."""
    old = None
    if sc.is_file():
        try:
            old = xmp.parse(sc.read_bytes())["history"]
            old_mtime = sc.stat().st_mtime
        except Exception:
            old = None
    base = edits.baseline(pid, version)
    if old is not None and base is not None and old_mtime > base["mtime"] + 0.001 \
            and edits.signature(old) != edits.signature(base["history"]):
        edits.record(pid, old, base["history"], "outside", ts=old_mtime, mtime=old_mtime, version=version)
    prev = old if old is not None else (base["history"] if base else None)
    edits.record(pid, new_hist, prev, source, agent_id=agent_id, version=version)


@app.post("/api/photos/{pid}/xmp")
async def put_xmp(pid: int, request: Request, checkout_ts: float = 0, agent: str = "", version: Optional[int] = None):
    """Sync-back from the agent. darktable's edit always wins; for rating/labels/tags the LPL values win
    if they were changed in LPL after the checkout. agent = the posting agent's id (recorded as who edited).
    version = which sidecar (R17; absent = 0). A version that already exists and was not in this agent's checkout
    is a number two devices made at the same time: 409 {"error":"version_exists","next":n}, nothing is overwritten."""
    n = _version_arg(version)
    data = await request.body()
    try:
        xmp.parse(data)
    except Exception:
        raise HTTPException(400, "not a valid XMP file")
    r = photo_row(pid)
    agent_id = _posting_agent(pid, agent)
    img = scanner.abs_of(r["relpath"])
    sc = versions.version_path(img, n)
    if n and (versions.row_of(pid, n) is not None or sc.is_file()) and not versions.in_checkout(agent_id or "", pid, n):
        return JSONResponse({"error": "version_exists", "next": versions.next_n(pid)}, status_code=409)
    data = xmp.set_derived_from(data, r["filename"])
    merged = False
    lpl_meta_ts = r["meta_mtime"] or 0
    if n or versions.has_rows(pid):
        lpl_meta_ts = versions.meta_mtime(pid, n, lpl_meta_ts)
    if lpl_meta_ts > checkout_ts > 0:
        m = versions.meta_of(pid, n)
        if m is not None:
            data = xmp.apply_meta(data, rating=m["rating"], labels=m["labels"], tags=m["tags"],
                                  category_tags=category_tags())
            merged = True
    with db.write_lock:
        x = xmp.parse(data)
        try:
            _record_post(pid, sc, x["history"], "agent", agent_id, n)
        except Exception:  # the record must never cost the edit
            log.exception("could not record the edit of photo %s", pid)
        try:
            xmp.atomic_write(sc, data, config.backup_dir, versions.rel_of_version(r["relpath"], n))
        except Exception:
            db.conn().rollback()  # no record of an edit that was not stored
            raise
        x["mtime"] = sc.stat().st_mtime
        scanner.apply_xmp_to_db(pid, x, touch=False, version=n)
        if n:
            db.conn().execute("UPDATE photo_versions SET size=? WHERE photo_id=? AND n=?", (len(data), pid, n))
        edits.set_baseline(pid, x["history"], x["mtime"], n)
        if n:
            versions.add_known(agent_id or "", pid, n)  # this agent knows the number now
        if n == versions.cover_of(pid):
            autotag.xmp_arrived(pid)
        db.conn().commit()
    autotag.mark([pid])
    if config.host:
        hosting.reload_in_darktable(img)  # the hosting PC's darktable may have this photo open: re-read the sidecar
    return Response(data, media_type="application/rdf+xml", headers={"X-LPL-Merged": "1" if merged else "0"})


@app.post("/api/photos/{pid}/preview")
async def put_preview(pid: int, request: Request, version: Optional[int] = None, oriented: Optional[int] = None):
    """darktable's rendered JPEG replaces the embedded-preview thumbnails. version (R17): the rendering of that
    version; LPL keeps one per version and shows the cover's on the tile. A JPEG's own EXIF orientation tag is applied
    (darktable's exports carry 1: already turned). oriented=0: the uploader says its render did NOT apply the camera's
    orientation, so LPL turns it by the photo's orientation; absent or 1: stored as it comes (docs/phone-fixes-1.md)."""
    n = _version_arg(version)
    photo_row(pid)
    data = await request.body()
    store_preview(pid, data, n, oriented)
    return {"ok": True}


def store_preview(pid: int, data: bytes, n: int = 0, oriented: Optional[int] = None) -> None:
    """A rendered JPEG of version n becomes the photo's preview (put_preview; the NAS worker's render jobs)."""
    import io
    from PIL import Image
    r = photo_row(pid)
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        img = media.upright(img)  # a JPEG that still carries an orientation tag: turned here (previews keep no EXIF)
        if oriented == 0:
            img = media._rotate(img, r["orientation"])  # the uploader rendered without the camera's orientation
        media.save_previews(img.convert("RGB"), pid, n)
    except Exception as e:
        raise HTTPException(400, "bad image: %s" % e)
    cover = versions.cover_of(pid)
    with db.write_lock:
        c = db.conn()
        if n == cover:  # the tile's picture
            c.execute("UPDATE photos SET preview_ver=preview_ver+1, preview_state=1 WHERE id=?", (pid,))
            autotag.preview_changed(pid, rendered=True)
        elif n == 0:
            c.execute("UPDATE photos SET preview_state=1 WHERE id=?", (pid,))
        if n and versions.row_of(pid, n):
            c.execute("UPDATE photo_versions SET preview_ver=preview_ver+1 WHERE photo_id=? AND n=?", (pid, n))
        c.commit()
    if n == cover:
        autotag.mark([pid])


# ---------------------------------------------------------------- exports (R18, docs/exports-r18.md)
@app.post("/api/photos/{pid}/exports")
async def put_export(pid: int, request: Request, agent: str = "", version: Optional[int] = None, name: str = "",
                     size: Optional[int] = None, upload_id: Optional[str] = None):
    """A file the darktable app exported: streamed to disk (never held in memory), stored under the exports folder in
    the photo's folder path, a name that is taken gets ' (2)'. size (optional) = the bytes the sender means to send.
    upload_id (optional, R20): the sender's id of this upload; a repeat of a stored (agent, upload_id) answers the same
    export with "repeat": true and stores nothing."""
    if config.local:
        raise HTTPException(400, "this is a local library, not the NAS")
    n = _version_arg(version)
    r = photo_row(pid)
    if upload_id is not None and not exports.UPLOAD_ID_RE.match(upload_id):
        raise HTTPException(400, "bad upload_id")
    try:
        name = exports.clean_name(name or request.headers.get("x-file-name", ""))
        d = exports.target_dir(r["relpath"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    ag = agent[:80] if agent else None
    if not upload_id:
        return await _store_export(request, pid, n, name, d, size, ag, None)
    async with _upload_lock(ag, upload_id):  # two requests with one pair at once: the second waits, then is a repeat
        with db.write_lock:
            old = exports.by_upload_id(ag, upload_id)
            if old is not None and not exports.path_of(old["path"]).is_file():
                exports.forget_upload_id(old["id"])  # its file was deleted: store it again as new
                db.conn().commit()
                old = None
        if old is None:
            return await _store_export(request, pid, n, name, d, size, ag, upload_id)
        if old["photo_id"] != pid or (size is not None and size != old["size"]):
            return JSONResponse({"error": "upload_id_conflict"}, status_code=409)
        total = 0
        async for chunk in request.stream():  # drain the body, write nothing
            total += len(chunk)
        if size is None and total != old["size"]:
            return JSONResponse({"error": "upload_id_conflict"}, status_code=409)
        log.info("export %d: repeated upload from %s answered again", old["id"], ag or "?")
        return {"export_id": old["id"], "path": old["path"], "repeat": True}


_upload_locks: Dict[Any, Any] = {}


class _upload_lock:
    """One asyncio lock per (agent, upload_id) while an upload with that pair runs; dropped when nobody holds it."""
    def __init__(self, agent: Optional[str], upload_id: str):
        self.key = (agent or "", upload_id)

    async def __aenter__(self):
        import asyncio
        ent = _upload_locks.setdefault(self.key, [asyncio.Lock(), 0])
        ent[1] += 1
        await ent[0].acquire()

    async def __aexit__(self, *exc):
        ent = _upload_locks[self.key]
        ent[0].release()
        ent[1] -= 1
        if ent[1] == 0:
            del _upload_locks[self.key]


async def _store_export(request: Request, pid: int, n: int, name: str, d: Path, size: Optional[int], agent: Optional[str],
                        upload_id: Optional[str]):
    fmt = exports.FORMATS[name.rsplit(".", 1)[-1].lower()]
    d.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".lpl-export-", dir=str(d))
    total = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                if total == 0 and chunk and not exports.sniff_ok(chunk[:16], fmt):
                    raise HTTPException(400, "the file is not a %s" % fmt)
                total += len(chunk)
                if total > exports.MAX_BYTES:
                    raise HTTPException(413, "export too large")
                f.write(chunk)
        if total == 0:
            raise HTTPException(400, "empty upload")
        if size is not None and total != size:
            raise HTTPException(400, "upload incomplete (%d of %d bytes)" % (total, size))
        with db.write_lock:
            if upload_id and exports.by_upload_id(agent, upload_id) is not None:  # belt and braces: the unique index
                old = exports.by_upload_id(agent, upload_id)
                if old["photo_id"] == pid and old["size"] == total:
                    return {"export_id": old["id"], "path": old["path"], "repeat": True}
                return JSONResponse({"error": "upload_id_conflict"}, status_code=409)
            out = exports.add(pid, n, Path(tmp), d, name, total, agent, upload_id)
            db.conn().commit()
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return out


@app.get("/api/photos/{pid}/exports")
def list_exports(pid: int):
    photo_row(pid)
    return {"id": pid, "exports": exports.list_for(pid)}


@app.get("/api/photos/{pid}/exports/{eid}/file")
def export_file(pid: int, eid: int):
    r = exports.get(pid, eid)
    p = exports.path_of(r["path"]) if r else None
    if not r or not p.is_file():
        raise HTTPException(404, "no such export")
    return FileResponse(p, filename=r["name"])


@app.delete("/api/photos/{pid}/exports/{eid}")
def delete_export(pid: int, eid: int):
    """The file is moved to the backup folder, as other deletes do; it is not erased."""
    with db.write_lock:
        r = exports.get(pid, eid)
        if not r:
            raise HTTPException(404, "no such export")
        dest = exports.delete(r)
        db.conn().commit()
    return {"ok": True, "moved_to": str(dest) if dest else None, "exports": exports.list_for(pid)}


# ---------------------------------------------------------------- import (photos sent from a PC's local library)
def _dest(dest: str) -> Path:
    """A relative destination inside the photo folder, e.g. '2026/2026-12-03_Lisbon/DSCF0001.RAF'."""
    d = (dest or "").replace("\\", "/").strip("/")
    parts = d.split("/")
    if not d or any(p in ("", ".", "..") for p in parts):
        raise HTTPException(400, "bad destination")
    ext = parts[-1].rsplit(".", 1)[-1].lower() if "." in parts[-1] else ""
    from .config import SUPPORTED_EXTS
    if ext not in SUPPORTED_EXTS:
        raise HTTPException(400, "not a photo file: %s" % parts[-1])
    try:
        return scanner.abs_of(d)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@app.post("/api/import/plan")
def import_plan(body: Dict[str, Any] = Body(...)):
    """For each {dest, size}: 'new', 'same' (already there, same size; sha256 included) or 'conflict'."""
    if config.local:
        raise HTTPException(400, "this is a local library, not the NAS")
    out = []
    for it in body.get("items") or []:
        p = _dest(it.get("dest"))
        if not p.exists():
            out.append({"dest": it["dest"], "status": "new"})
        elif p.stat().st_size == int(it.get("size") or -1):
            out.append({"dest": it["dest"], "status": "same", "sha256": _sha256(p)})
        else:
            out.append({"dest": it["dest"], "status": "conflict"})
    return {"items": out}


@app.put("/api/import/file")
async def import_file(request: Request, dest: str, size: int):
    if config.local:
        raise HTTPException(400, "this is a local library, not the NAS")
    p = _dest(dest)
    if p.exists():
        if p.stat().st_size == size:
            return {"status": "same", "sha256": _sha256(p)}
        raise HTTPException(409, "a different file with this name already exists: %s" % dest)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(".lpl-upload-" + p.name)
    h = hashlib.sha256()
    n = 0
    try:
        with open(tmp, "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
                h.update(chunk)
                n += len(chunk)
        if n != size:
            raise HTTPException(400, "upload incomplete (%d of %d bytes)" % (n, size))
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            tmp.unlink()
    return {"status": "stored", "sha256": h.hexdigest()}


@app.put("/api/import/xmp")
async def import_xmp(request: Request, dest: str, version: Optional[int] = None):
    """The sidecar for an image sent earlier (or right before). darktable's latest edit wins."""
    if config.local:
        raise HTTPException(400, "this is a local library, not the NAS")
    img = _dest(dest)
    data = await request.body()
    try:
        data = xmp.set_derived_from(data, img.name)
        x = xmp.parse(data)
    except Exception:
        raise HTTPException(400, "not a valid XMP file")
    n = _version_arg(version)
    sc = versions.version_path(img, n)
    sc.parent.mkdir(parents=True, exist_ok=True)
    if n:  # a version (R17): written beside the photo and listed under it, now if the photo is known, else by import/index
        with db.write_lock:
            xmp.atomic_write(sc, data, config.backup_dir, versions.rel_of_version(scanner.rel_of(img), n))
            row = db.conn().execute("SELECT id FROM photos WHERE relpath=?", (scanner.rel_of(img),)).fetchone()
        if row:
            versions.adopt(row["id"], img, edits)
        return {"ok": True}
    with db.write_lock:
        row = db.conn().execute("SELECT id FROM photos WHERE relpath=?", (scanner.rel_of(img),)).fetchone()
        if row:
            try:  # an edit sent from a PC's local library: recorded when its modules differ from what was here
                old = xmp.parse(sc.read_bytes())["history"] if sc.is_file() else None
                base = edits.baseline(row["id"])
                prev = old if old is not None else (base["history"] if base else None)
                if prev is not None and edits.signature(prev) != edits.signature(x["history"]):
                    edits.record(row["id"], x["history"], prev, "import")
            except Exception:
                log.exception("could not record the edit of %s", dest)
        try:
            xmp.atomic_write(sc, data, config.backup_dir, scanner.rel_of(img))
        except Exception:
            db.conn().rollback()
            raise
        if row:
            x["mtime"] = sc.stat().st_mtime
            scanner.apply_xmp_to_db(row["id"], x, touch=False)
            edits.set_baseline(row["id"], x["history"], x["mtime"])
            db.conn().commit()
    return {"ok": True}


@app.post("/api/import/index")
def import_index(body: Dict[str, Any] = Body(...)):
    """Index the received files now, and merge the series that came with them (with their board layout)."""
    if config.local:
        raise HTTPException(400, "this is a local library, not the NAS")
    paths = [_dest(d) for d in body.get("dests") or []]
    ids = scanner.index_paths(paths)
    for pth in paths:  # versions that came with the photos (R17)
        pid = ids.get(scanner.rel_of(pth))
        if pid:
            versions.adopt(pid, pth, edits)
    by_dest = {d: ids.get(scanner.rel_of(_dest(d))) for d in body.get("dests") or []}
    merged = []
    added_by_series: Dict[str, list] = {}
    for se in body.get("series") or []:
        name = (se.get("name") or "").strip().replace("|", "/")
        if not name:
            continue
        with db.write_lock:
            c = db.conn()
            r = c.execute("SELECT id FROM series WHERE name=?", (name,)).fetchone()
            created = r is None
            if created:
                sid = c.execute("INSERT INTO series(name, created) VALUES(?,?)", (name, time.time())).lastrowid
                series_mod.import_place(c, sid, se)  # its folder, colour and link state, when the sender has them
                for f in se.get("frames") or []:
                    c.execute("INSERT INTO series_frames(series_id,label,x,y,w,h,maybe,color,border) VALUES(?,?,?,?,?,?,?,?,?)",
                              (sid, f.get("label") or "", float(f["x"]), float(f["y"]), float(f["w"]), float(f["h"]), int(bool(f.get("maybe"))),
                               str(f.get("color") or "")[:20], str(f.get("border") or "")[:10]))
            else:
                sid = r["id"]
            new_ids = []
            for it in se.get("items") or []:
                pid = by_dest.get(it.get("dest")) or ids.get(scanner.rel_of(_dest(it.get("dest"))))
                if not pid:
                    continue
                cur = c.execute("INSERT OR IGNORE INTO series_items(series_id,photo_id,x,y,ord) VALUES(?,?,?,?,?)",
                                (sid, pid, float(it.get("x") or 0), float(it.get("y") or 0), it.get("ord")))
                if cur.rowcount:
                    new_ids.append(pid)
            shapes = se.get("shapes") or []
            has = c.execute("SELECT data FROM series_shapes WHERE series_id=?", (sid,)).fetchone()
            if shapes and (created or not has or has["data"] in ("", "[]")):
                for sh in shapes:
                    for end in ("a", "b"):
                        e = sh.get(end)
                        if isinstance(e, dict) and e.get("dest"):
                            pid = by_dest.get(e.pop("dest"))
                            if pid:
                                e["photo"] = pid
                c.execute("INSERT INTO series_shapes(series_id,data) VALUES(?,?) ON CONFLICT(series_id) DO UPDATE SET data=excluded.data",
                          (sid, json.dumps(shapes, ensure_ascii=False)))
            c.commit()
        if new_ids and config.write_series_tags:
            set_meta({"ids": new_ids, "attach": [series_mod.tag_of(_series(sid))]})
        merged.append({"name": name, "created": created, "added": len(new_ids)})
        added_by_series[name] = new_ids
    series_mod.import_boards(body.get("series_folders"), lambda d: by_dest.get(d) if d else None, added_by_series)
    return {"indexed": len(ids), "ids": by_dest, "series": merged}


# ---------------------------------------------------------------- local library (LPL running on a PC)
def _local_only():
    if not config.local:
        raise HTTPException(400, "only in a PC's local library")


def _pc_admin(request: Request):
    """Which folders of a PC are in its library: local mode, or host mode from that PC itself only (a phone or another
    PC on the network must not browse the host's disks or add folders, even with the password)."""
    if config.local:
        return
    if config.host and hosting.is_loopback(request):
        return
    raise HTTPException(403 if config.host else 400,
                        "only on the PC that hosts the library" if config.host else "only in a PC's local library")


@app.get("/api/library/folders")
def library_folders(request: Request):
    _pc_admin(request)
    c = db.conn()
    out = []
    for name, root in scanner.roots():
        n = c.execute("SELECT COUNT(*) n FROM photos WHERE missing=0 AND (relpath LIKE ? ESCAPE '\\')",
                      (name.replace("%", "\\%").replace("_", "\\_") + "/%",)).fetchone()["n"]
        out.append({"name": name, "path": str(root), "online": root.is_dir(), "count": n})
    return {"folders": out}


@app.post("/api/library/folders")
def library_add(request: Request, body: Dict[str, Any] = Body(...)):
    _pc_admin(request)
    try:
        name = scanner.add_root(body.get("path") or "")
    except ValueError as e:
        raise HTTPException(409 if "already" in str(e) else 400, str(e))
    import threading
    threading.Thread(target=scanner.scan, daemon=True).start()
    return {"name": name}


@app.post("/api/library/folders/remove")
def library_remove(request: Request, body: Dict[str, Any] = Body(...)):
    """Forget a folder (the photos on disk are not touched)."""
    _pc_admin(request)
    name = body.get("name")
    items = [r for r in json.loads(db.get_setting("roots", "[]")) if r["name"] != name]
    db.set_setting("roots", json.dumps(items))
    with db.write_lock:
        c = db.conn()
        ids = [r["id"] for r in c.execute("SELECT id FROM photos WHERE relpath LIKE ? ESCAPE '\\'",
                                          (name.replace("%", "\\%").replace("_", "\\_") + "/%",)).fetchall()]
        for pid in ids:
            for t in ("photo_labels", "photo_tags", "series_items", "folder_items", "sent"):
                c.execute("DELETE FROM %s WHERE photo_id=?" % t, (pid,))
            c.execute("DELETE FROM photos WHERE id=?", (pid,))
        db.drop_orphan_copies(c)
        c.commit()
    return {"removed": len(ids)}


@app.get("/api/fs/list")
def fs_list(request: Request, path: str = ""):
    """Folder picker for 'add folder' (local library, or the hosting PC itself)."""
    _pc_admin(request)
    if not path:
        if os.name == "nt":
            import string
            drives = ["%s:\\" % d for d in string.ascii_uppercase if os.path.exists("%s:\\" % d)]
            return {"path": "", "parent": None, "dirs": drives}
        path = str(Path.home())
    p = Path(path)
    try:
        dirs = sorted((d.name for d in p.iterdir() if d.is_dir() and not d.name.startswith((".", "$"))), key=str.lower)
    except OSError as e:
        raise HTTPException(400, str(e))
    parent = str(p.parent) if p.parent != p else ""
    return {"path": str(p), "parent": parent, "dirs": [str(p / d) for d in dirs]}


@app.get("/api/send/overview")
def send_overview():
    _local_only()
    from . import transfer
    return dict(transfer.overview(), nas=transfer.nas_status(), delete_after=db.get_setting("send_delete_after", "0") == "1")


@app.get("/api/send/nas-folders")
def send_nas_folders(year: str = ""):
    _local_only()
    from . import transfer
    try:
        paths = transfer.nas_folders()
    except Exception as e:
        raise HTTPException(502, "NAS not reachable: %s" % e)
    return {"folders": paths, "suggested_parent": transfer.suggest_parent(paths, year or time.strftime("%Y"))}


def _send_ids(body) -> List[int]:
    if body.get("ids"):
        return [int(i) for i in body["ids"]]
    where, args, join = query.build_where({"folder": body.get("folder") or "", "subfolders": True})
    return [r["id"] for r in db.conn().execute("SELECT p.id FROM photos p%s WHERE %s" % (join, where), args).fetchall()]


@app.post("/api/send/plan")
def send_plan(body: Dict[str, Any] = Body(...)):
    _local_only()
    from . import transfer
    items = transfer.plan(_send_ids(body), body.get("parent") or "", body.get("descriptor") or "", bool(body.get("split_by_day", True)))
    folders = {}
    for it in items:
        f = it["dest"].rsplit("/", 1)[0]
        folders[f] = folders.get(f, 0) + 1
    return {"count": len(items), "bytes": sum(i["size"] or 0 for i in items if not i["already_sent"]),
            "already_sent": sum(1 for i in items if i["already_sent"]),
            "folders": [{"path": k, "count": v} for k, v in sorted(folders.items())]}


@app.post("/api/send/start")
def send_start(body: Dict[str, Any] = Body(...)):
    _local_only()
    from . import transfer
    db.set_setting("send_delete_after", "1" if body.get("delete_after") else "0")
    try:
        return transfer.start(_send_ids(body), body.get("parent") or "", body.get("descriptor") or "",
                              bool(body.get("split_by_day", True)), bool(body.get("delete_after")))
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@app.get("/api/send/status")
def send_status():
    _local_only()
    from . import transfer
    return transfer.state


# ---------------------------------------------------------------- web UI
class SPAStatic(StaticFiles):
    async def get_response(self, path, scope):
        try:
            resp = await super().get_response(path, scope)
        except Exception:
            resp = None
        if resp is None or resp.status_code == 404:
            return await super().get_response("index.html", scope)
        return resp


def mount_web() -> None:
    if config.web_dir.is_dir():
        app.mount("/", SPAStatic(directory=str(config.web_dir), html=True), name="web")
    else:
        @app.get("/")
        def no_web():
            return {"message": "LightPhotoLibrary API is running. Web UI not built (missing %s)." % config.web_dir}


# series folders, the strip and the board link: their routes and the rules for membership and order (series.py)
from . import series as series_mod  # noqa: E402

# auto-tagging (Settings > Auto-tagging): its routes, the B&W rule (autotag.py)
from . import autotag  # noqa: E402

app.include_router(autotag.router)

# Import from Miro (Series view): a Miro board becomes a series laid out the same way (miro.py)
from . import miro  # noqa: E402

app.include_router(miro.router)
