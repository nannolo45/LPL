# SPDX-License-Identifier: GPL-3.0-or-later
"""Download photos from the browser (8 Dec 2026): one photo or many, as the original files or as JPEGs.

GET  /api/photos/{pid}/jpeg          the photo as LPL shows it (its large preview: the cover version, with its edits)
GET  /api/download?ids=1,2&kind=...  a zip; POST takes the same fields as a form, for selections too long for a URL

kind: "original" (the file on the NAS, with its darktable sidecars .xmp), "jpeg" (the large previews) or "full" (the
edit at full resolution, exported by the NAS worker: POST /api/download/full first renders the photos that have no
up-to-date one, then the client downloads when that job ends). The zip is
laid out in advance (zipper.py, 2 Jan 2027: each file's CRC first, with progress, then a download with an exact size
that can be resumed; stored, not compressed: photos do not compress); nothing is staged on the NAS. Photos whose
file or preview is missing are listed in a MISSING.txt in the zip."""
import json
import logging
import secrets
import threading
import time
from typing import Iterator, List, Optional, Tuple
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from . import db, media, scanner, versions, zipper
from .config import config

router = APIRouter()
log = logging.getLogger(__name__)
CHUNK = 1 << 20
MAX_IDS = 20000


def _row(pid: int):
    return db.conn().execute("SELECT id, relpath, filename FROM photos WHERE id=?", (pid,)).fetchone()


def jpeg_path(pid: int) -> Optional[Path]:
    """The large preview of the photo's cover version (the original's when that version has none yet)."""
    n = versions.cover_of(pid)
    _, l = media.preview_paths(pid, n)
    if n and not l.is_file():
        _, l = media.preview_paths(pid, 0)
    return l if l.is_file() else None


def jpeg_name(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    return stem + ".jpg"


# ---------------------------------------------------------------- full resolution (the NAS worker's export)
FULL_OPTIONS = {"format": "jpeg", "quality": 95, "for_download": True}


def _edit_mtime(pid: int, n: int) -> float:
    """When the version's edit last changed (its sidecar's mtime; 0 without one)."""
    for v in versions.list_versions(pid):
        if int(v["n"]) == n:
            return float(v.get("mtime") or 0)
    return 0.0


def full_path(pid: int) -> Optional[Path]:
    """The newest full-size JPEG the NAS exported for download of the photo's cover version, if it is not older
    than that version's edit and still on disk."""
    n = versions.cover_of(pid)
    since = _edit_mtime(pid, n)
    rows = db.conn().execute(
        "SELECT r.out_path, r.ended, j.payload FROM nas_results r JOIN jobs j ON j.id=r.job_id "
        "WHERE r.photo_id=? AND r.state='done' AND j.kind='export' ORDER BY r.ended DESC LIMIT 50", (pid,)).fetchall()
    for r in rows:
        try:
            pl = json.loads(r["payload"] or "{}")
        except ValueError:
            continue
        o = pl.get("options") or {}
        if not o.get("for_download") or int(pl.get("cover", 0)) != n or (r["ended"] or 0) < since:
            continue
        p = Path(r["out_path"] or "")
        if p.is_file():
            return p
    return None


PC_CAP = "full"  # a PC agent that renders full-size JPEGs for downloads (agent/lpl_agent.py full_job)


def full_devices() -> List[dict]:
    """Who can render full-size JPEGs for a download: the NAS (when its engine is on) and each online PC agent
    that announces `full`. [{id, name, online}]"""
    from . import api, nasworker, transfers
    c = db.conn()
    out = []
    for a in api.list_agents():
        if a["id"] == nasworker.NAS_ID:
            if "export" in (a.get("caps") or []):
                out.append({"id": a["id"], "name": a["name"] or "NAS", "online": True, "nas": True})
        elif a["online"] and PC_CAP in transfers.caps_of(c, a["id"]):
            out.append({"id": a["id"], "name": a["name"] or a["id"], "online": True, "nas": False})
    return out


def _prepare_on_pc(todo: List[int], device: str, out: dict) -> dict:
    """Full-size JPEGs rendered by a PC agent (19 Dec 2026: Tom's desktop is much faster than the NAS): one job per
    cover version; the PC fetches each original and that version's XMP, renders it with darktable-cli and posts the
    JPEG to /api/jobs/{jid}/full/{pid}. The result is found by full_path like the NAS's."""
    dev = next((d for d in full_devices() if d["id"] == device), None)
    if dev is None:
        out["refused"] = "%s is not online, or its LPL agent cannot render full-size JPEGs (update it)" % device
        return out
    by_cover: dict = {}
    for i in todo:
        by_cover.setdefault(versions.cover_of(i), []).append(i)
    with db.write_lock:
        c = db.conn()
        for n, group in sorted(by_cover.items()):
            cur = c.execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                            (device, "export", json.dumps({"ids": group, "options": dict(FULL_OPTIONS), "cover": n}), time.time()))
            out["jobs"].append(cur.lastrowid)
        c.commit()
    out["job"] = {"id": out["jobs"][0], "estimate": {"text": "on %s" % dev["name"]}}
    return out


def prepare_full(ids: List[int], device: Optional[str] = None) -> dict:
    """{ready: [ids], job: {id, estimate} | None, refused: message | None}. The photos without an up-to-date
    full-size JPEG get one export job per cover version (the version's own edit is sent with it), on the NAS or,
    when `device` names one, on that PC."""
    from . import nasworker
    ready = [i for i in ids if _row(i) and full_path(i) is not None]
    todo = [i for i in ids if _row(i) and i not in ready]
    out = {"ready": ready, "job": None, "jobs": [], "refused": None}
    if not todo:
        return out
    if device and device != nasworker.NAS_ID:
        return _prepare_on_pc(todo, device, out)
    est = nasworker.check_job("export", todo, dict(FULL_OPTIONS))
    if est.get("refuse"):
        out["refused"] = est["refuse"]
        return out
    by_cover: dict = {}
    for i in todo:
        by_cover.setdefault(versions.cover_of(i), []).append(i)
    for n, group in sorted(by_cover.items()):
        xmps = {}
        if n:
            for i in group:
                sc = versions.version_path(scanner.abs_of(_row(i)["relpath"]), n)
                if sc.is_file():
                    xmps[i] = sc.read_text(encoding="utf-8", errors="replace")
        jid = nasworker.create_job("export", group, {"options": dict(FULL_OPTIONS), "cover": n}, xmps or None)
        out["jobs"].append(jid)
    out["job"] = {"id": out["jobs"][0], "estimate": est}
    return out


def _sidecars(pid: int, img: Path) -> List[Path]:
    ns = {0} | {int(v["n"]) for v in versions.list_versions(pid)}
    return [p for p in (versions.version_path(img, n) for n in sorted(ns)) if p.is_file()]


def _files(ids: List[int], kind: str, numbered: bool = False) -> Tuple[List[Tuple[Path, str]], List[str]]:
    """[(path on disk, name in the zip)], [missing lines]. Names are unique: a clash gets " (2)" before the extension.
    numbered: each name starts with the photo's place in `ids` ("01 IMG_1234.jpg"), so a series keeps its order in
    any file manager (19 Dec 2026)."""
    out: List[Tuple[Path, str]] = []
    missing: List[str] = []
    used = set()

    def unique(name: str) -> str:
        if name.lower() not in used:
            used.add(name.lower())
            return name
        stem, dot, ext = name.partition(".")
        i = 2
        while True:
            cand = "%s (%d)%s%s" % (stem, i, dot, ext)
            if cand.lower() not in used:
                used.add(cand.lower())
                return cand
            i += 1

    width = max(2, len(str(len(ids))))
    for place, pid in enumerate(ids, 1):
        r = _row(pid)
        if not r:
            continue
        if numbered:
            r = {"relpath": r["relpath"], "filename": "%0*d %s" % (width, place, r["filename"])}
        if kind == "full":
            p = full_path(pid)
            if p is None:
                missing.append("%s: no full-size JPEG of the current edit (render it again)" % r["relpath"])
                continue
            out.append((p, unique(jpeg_name(r["filename"]))))
            continue
        if kind == "jpeg":
            p = jpeg_path(pid)
            if p is None:
                missing.append("%s: no preview yet" % r["relpath"])
                scanner.prioritize([pid])
                continue
            out.append((p, unique(jpeg_name(r["filename"]))))
            continue
        img = scanner.abs_of(r["relpath"])
        if not img.is_file():
            missing.append("%s: file missing on the NAS" % r["relpath"])
            continue
        name = unique(r["filename"])
        out.append((img, name))
        for sc in _sidecars(pid, img):
            # keep the sidecar next to its photo under the photo's (possibly renamed) name: IMG.RAF -> IMG.RAF.xmp,
            # IMG_01.RAF.xmp for version 1
            suffix = sc.name[len(img.stem):] if sc.name.startswith(img.stem) else "." + sc.name
            out.append((sc, unique(name.rsplit(".", 1)[0] + suffix if "." in name else name + suffix)))
    return out, missing


def _ids(raw: str) -> List[int]:
    ids: List[int] = []
    seen = set()
    for x in (raw or "").replace(" ", "").split(","):
        n = db.pid_of(int(x)) if x.isdigit() else None  # a copy on a board (db.COPY) is its photo
        if n is not None and n not in seen:
            seen.add(n)
            ids.append(n)
    return ids[:MAX_IDS]


def _entries(files: List[Tuple[Path, str]], missing: List[str]) -> list:
    ents: list = []
    for path, name in files:
        try:
            path.stat()
            ents.append((path, name))
        except OSError as e:
            missing.append("%s: %s" % (name, e.strerror or e))
    if missing:
        ents.append((("These could not be added:\n" + "\n".join(missing) + "\n").encode("utf-8"), "MISSING.txt"))
    return ents


def _range(header: Optional[str], size: int) -> Optional[Tuple[int, int]]:
    """A single "bytes=a-b" / "bytes=a-" / "bytes=-n" range; None: the whole file. ValueError: unsatisfiable."""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    a, _, b = header[6:].strip().partition("-")
    try:
        if a == "":
            n = int(b)
            if n <= 0:
                raise ValueError
            return max(0, size - n), size - 1
        start = int(a)
        end = int(b) if b else size - 1
    except ValueError:
        return None
    if start >= size or start > end:
        raise ValueError("range")
    return start, min(end, size - 1)


def _zip(ids: List[int], kind: str, name: str, numbered: bool = False, request: Optional[Request] = None):
    if kind not in ("original", "jpeg", "full"):
        raise HTTPException(400, "kind must be original, jpeg or full")
    if not ids:
        raise HTTPException(400, "no photos")
    files, missing = _files(ids, kind, numbered)
    if not files:
        raise HTTPException(404, "; ".join(missing[:5]) or "photos not found")
    if kind == "full" and len(ids) == 1:  # one photo: its file, no zip
        return FileResponse(files[0][0], media_type="image/jpeg", filename=files[0][1])
    zname = _zip_name(ids, kind, name)
    from urllib.parse import quote
    try:
        lay = zipper.Layout(_entries(files, missing))   # reads what the preparing step has not (CRCs are cached)
    except OSError as e:
        raise HTTPException(409, "a file changed while the zip was made: start the download again (%s)" % e)
    headers = {"Content-Disposition": "attachment; filename*=UTF-8''%s" % quote(zname), "Cache-Control": "no-store",
               "Accept-Ranges": "bytes", "ETag": lay.etag}
    rng = None
    if request is not None:
        ir = request.headers.get("if-range")
        if not ir or ir == lay.etag:
            try:
                rng = _range(request.headers.get("range"), lay.size)
            except ValueError:
                return Response(status_code=416, headers={"Content-Range": "bytes */%d" % lay.size, **headers})
        if request.method == "HEAD":
            return Response(status_code=200, headers={**headers, "Content-Length": str(lay.size)}, media_type="application/zip")
    if rng is None:
        return StreamingResponse(lay.read(), media_type="application/zip", headers={**headers, "Content-Length": str(lay.size)})
    a, b = rng
    return StreamingResponse(lay.read(a, b), status_code=206, media_type="application/zip",
                             headers={**headers, "Content-Length": str(b - a + 1), "Content-Range": "bytes %d-%d/%d" % (a, b, lay.size)})


@router.get("/api/download")
def download_get(request: Request, ids: str = "", kind: str = "original", name: str = "", numbered: str = ""):
    return _zip(_ids(ids), kind, name, numbered in ("1", "true"), request)


@router.post("/api/download")
async def download_post(request: Request):
    """A plain form post (application/x-www-form-urlencoded), so the browser saves the answer as a file."""
    q = parse_qs((await request.body()).decode("utf-8", "replace"))
    first = lambda k, d="": (q.get(k) or [d])[0]  # noqa: E731
    return _zip(_ids(",".join(q.get("ids") or [])), first("kind", "original"), first("name"), first("numbered") in ("1", "true"),
                request)


# ---------------------------------------------------------------- download links (19 Dec 2026)
# A zip used to come from a form POST. Firefox on Android hands the download to its download manager, which fetches
# the URL again as a plain GET, without the form: "download failed" (LPL saw only a 400). So the page asks for a link
# first and the browser downloads that with a GET. The link's secret is its own authorisation (the download manager
# may not send the login cookie); it lasts a day and can be fetched again (a retry, a resumed download on the phone).
# 2 Jan 2027: a zip's link first prepares it (each file's CRC, prep_of says how far), then the page starts the download.
LINK_TTL = 24 * 3600
_links: dict = {}
_links_lock = threading.Lock()


def make_link(ids: List[int], kind: str, name: str, numbered: bool) -> str:
    tok = secrets.token_urlsafe(24)
    now = time.time()
    with _links_lock:
        for k in [k for k, v in _links.items() if v["until"] < now]:
            del _links[k]
        for k, v in _links.items():   # a new download of the same photos makes the old preparation pointless
            if v.get("ids") == ids and v.get("stop") is not None:
                v["stop"].set()
        link = {"ids": ids, "kind": kind, "name": name, "numbered": numbered, "until": now + LINK_TTL,
                "prep": {"state": "ready"}, "stop": None}
        _links[tok] = link
    if not (kind == "full" and len(ids) == 1) and len(ids) > 0:
        link["stop"] = threading.Event()
        link["prep"] = {"state": "preparing", "files": 0, "files_done": 0, "bytes": 0, "bytes_done": 0}
        threading.Thread(target=_prepare, args=(link,), daemon=True, name="zip-prep").start()
    return tok


def _prepare(link: dict) -> None:
    """Read every file of the zip once for its CRC (zipper caches it), so the download can say its size and start at
    once; link["prep"] says how far it is."""
    pr = link["prep"]
    try:
        files, missing = _files(link["ids"], link["kind"], link["numbered"])
        sizes = []
        for path, _ in files:
            try:
                sizes.append(path.stat().st_size)
            except OSError:
                sizes.append(0)
        pr.update(files=len(files), bytes=sum(sizes))
        for (path, _), sz in zip(files, sizes):
            base = pr["bytes_done"]
            got = [0]

            def tick(n):
                got[0] += n
                pr["bytes_done"] = base + min(got[0], sz)
            try:
                zipper.crc_of(path, tick, link["stop"])
            except InterruptedError:
                pr.update(state="stopped")
                return
            except OSError:
                pass   # it goes in MISSING.txt when the zip is made
            pr["bytes_done"] = base + sz
            pr["files_done"] += 1
        lay = zipper.Layout(_entries(files, missing))
        pr.update(state="ready", size=lay.size)
    except Exception as e:  # noqa: BLE001
        log.exception("zip preparation")
        pr.update(state="failed", error=str(e))


def link_of(tok: str) -> Optional[dict]:
    with _links_lock:
        v = _links.get(tok)
    return v if v and v["until"] >= time.time() else None


def _zip_name(ids: List[int], kind: str, name: str) -> str:
    zname = "".join(c for c in (name or "") if c.isalnum() or c in " -_.()").strip()[:80] or \
        "LPL %d photo%s%s" % (len(ids), "" if len(ids) == 1 else "s", {"jpeg": " (JPEG)", "full": " (full-size JPEG)"}.get(kind, ""))
    return zname if zname.lower().endswith(".zip") else zname + ".zip"


@router.post("/api/download/link")
def download_link(body: dict = Body(...)):
    """{ids, kind, name?, numbered?} -> {url}: a GET link to the zip (or the one file) that needs no login cookie."""
    ids = _ids(",".join(str(i) for i in (body.get("ids") or [])))
    kind = str(body.get("kind") or "original")
    if kind not in ("original", "jpeg", "full"):
        raise HTTPException(400, "kind must be original, jpeg or full")
    if not ids:
        raise HTTPException(400, "no photos")
    name = str(body.get("name") or "")
    tok = make_link(ids, kind, name, bool(body.get("numbered")))
    from urllib.parse import quote
    return {"url": "/api/download/t/%s/%s" % (tok, quote(_zip_name(ids, kind, name))), "token": tok,
            "prep": dict(link_of(tok)["prep"])}


@router.get("/api/download/prep/{tok}")
def download_prep(tok: str):
    """How far the zip behind a link is prepared: {state: preparing|ready|failed|stopped, files, files_done, bytes,
    bytes_done, size (when ready), error}."""
    v = link_of(tok)
    if v is None:
        raise HTTPException(404, "this download has expired: start it again")
    return dict(v["prep"])


@router.post("/api/download/prep/{tok}/stop")
def download_prep_stop(tok: str):
    v = link_of(tok)
    if v is not None and v.get("stop") is not None:
        v["stop"].set()
    return {"ok": True}


@router.api_route("/api/download/t/{tok}/{fname}", methods=["GET", "HEAD"])
def download_by_link(request: Request, tok: str, fname: str = ""):
    v = link_of(tok)
    if v is None:
        raise HTTPException(404, "this download link has expired: start the download again in LPL")
    return _zip(v["ids"], v["kind"], v["name"], v["numbered"], request)


@router.post("/api/download/full")
def download_full_prepare(body: dict = Body(...)):
    """{ids} -> what prepare_full says. 409 {refused} when the NAS cannot export (no engine, too little memory)."""
    ids = _ids(",".join(str(i) for i in (body.get("ids") or [])))
    if not ids:
        raise HTTPException(400, "no photos")
    out = prepare_full(ids, body.get("device") or None)
    if out["refused"]:
        return JSONResponse({"error": "refused", "message": out["refused"], **out}, status_code=409)
    return out


@router.get("/api/photos/{pid}/jpeg")
def photo_jpeg(pid: int):
    r = _row(pid)
    if not r:
        raise HTTPException(404, "photo not found")
    p = jpeg_path(pid)
    if p is None:
        scanner.prioritize([pid])
        raise HTTPException(404, "preview not ready")
    return FileResponse(p, media_type="image/jpeg", filename=jpeg_name(r["filename"]))


@router.get("/api/download/devices")
def download_devices():
    """Who can render full-size JPEGs for a download (the menu's "Render on" list)."""
    return {"devices": full_devices()}


@router.post("/api/jobs/{jid}/full/{pid}")
async def full_from_pc(jid: int, pid: int, request: Request, failed: str = ""):
    """A PC agent's full-size JPEG of one photo of its export job (the body), or `failed`=why it could not."""
    j = db.conn().execute("SELECT agent_id, kind FROM jobs WHERE id=?", (jid,)).fetchone()
    if not j or j["kind"] != "export":
        raise HTTPException(404, "no such export job")
    dev = getattr(request.state, "device", None)
    if dev is not None and dev.get("agent") != j["agent_id"]:
        raise HTTPException(403, "this job belongs to another device")
    out_path, state, error = None, "done", None
    if failed:
        state, error = "failed", failed[:400]
    else:
        data = await request.body()
        if not data.startswith(b"\xff\xd8"):
            raise HTTPException(400, "not a JPEG")
        d = config.data_dir / "full-downloads"
        d.mkdir(parents=True, exist_ok=True)
        p = d / ("%d-%d.jpg" % (jid, pid))
        tmp = p.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(p)
        out_path = str(p)
    with db.write_lock:
        db.conn().execute("INSERT INTO nas_results(job_id,photo_id,state,error,out_path,ended) VALUES(?,?,?,?,?,?) "
                          "ON CONFLICT(job_id,photo_id) DO UPDATE SET state=excluded.state, error=excluded.error, "
                          "out_path=excluded.out_path, ended=excluded.ended", (jid, pid, state, error, out_path, time.time()))
        db.conn().commit()
    return {"ok": True}


@router.get("/api/download/jobs/{jid}")
def download_job(jid: int):
    """How far a full-size job is, on the NAS or a PC: {status, total, done, failed, agent}."""
    c = db.conn()
    j = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not j or j["kind"] != "export":
        raise HTTPException(404, "no such job")
    total = len(json.loads(j["payload"] or "{}").get("ids") or [])
    r = c.execute("SELECT SUM(state='done') d, SUM(state='failed') f FROM nas_results WHERE job_id=?", (jid,)).fetchone()
    return {"id": jid, "status": j["status"], "total": total, "done": r["d"] or 0, "failed": r["f"] or 0, "agent": j["agent_id"]}
