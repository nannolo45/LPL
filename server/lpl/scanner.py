"""Indexes the photo folder: new / changed / removed files, XMP changes, previews."""
import itertools
import json
import logging
import os
import queue
import threading
import time
from pathlib import Path
from typing import Optional

from . import db, edits, media, versions, xmp
from .config import SKIP_DIRS, SUPPORTED_EXTS, config

log = logging.getLogger("lpl.scan")

status = {"state": "idle", "phase": "", "done": 0, "total": 0, "last_scan": None, "previews_pending": 0, "error": ""}
_scan_lock = threading.Lock()
_preview_inflight = set()
_inflight_lock = threading.Lock()
# previews are made in priority order: 0 = someone is looking at it right now, 1 = normal (newest photos first)
_pq: "queue.PriorityQueue" = queue.PriorityQueue()
_seq = itertools.count()
_workers_started = False


def excluded_folders() -> list:
    """Folders (relpaths) left out of the library: not scanned, not shown."""
    try:
        return [f for f in json.loads(db.get_setting("excluded_folders", "[]")) if f]
    except ValueError:
        return []


def hidden_folders() -> list:
    """Folders still indexed but hidden from the views unless 'show hidden' is on."""
    try:
        return [f for f in json.loads(db.get_setting("hidden_folders", "[]")) if f]
    except ValueError:
        return []


def _excluded_abs() -> set:
    from . import exports
    out = set() if config.local else exports.skip_dirs()  # R18: received exports are not photos
    for f in excluded_folders():
        try:
            out.add(str(abs_of(f)))
        except ValueError:
            pass
    return out


def _walk(root: Path, skip: set = frozenset(), side: Optional[list] = None):
    """Photos under root, each with the names in its folder (so a sidecar that is not there costs no look at the
    disk). side, when given, collects (directory, name) of the *_nn.EXT.xmp files met on the way (versions)."""
    for dirpath, dirnames, filenames in os.walk(root):
        names = frozenset(filenames)
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS
                       and str(Path(dirpath) / d) not in skip]
        for fn in filenames:
            if fn.startswith("."):
                continue
            ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
            if ext in SUPPORTED_EXTS:
                yield Path(dirpath) / fn, ext, names
            elif side is not None and ext == "xmp" and versions.parse_name(fn):
                side.append((Path(dirpath), fn))


def roots():
    """[(name, folder)]. NAS mode: one unnamed root. Local mode: the folders added in the web app,
    each shown as a top-level folder named after it."""
    if not config.multi_root:
        return [("", config.photo_root)]
    try:
        items = json.loads(db.get_setting("roots", "[]"))
    except ValueError:
        items = []
    return [(r["name"], Path(r["path"]).resolve()) for r in items]


def add_root(path: str) -> str:
    """Add a folder to the library of a PC (local and host mode). Returns its name; ValueError when it is not a
    folder or overlaps one already in."""
    p = Path((path or "").strip().strip('"')).expanduser()
    if not p.is_dir():
        raise ValueError("folder not found: %s" % p)
    p = p.resolve()
    items = json.loads(db.get_setting("roots", "[]"))
    for r in items:
        rp = Path(r["path"]).resolve()
        if rp == p or rp in p.parents or p in rp.parents:
            raise ValueError("already in the library (overlaps %s)" % r["path"])
    base = p.name or str(p).strip(":\\/") or "Photos"
    name, k = base, 2
    names = {r["name"] for r in items}
    while name in names:
        name, k = "%s (%d)" % (base, k), k + 1
    items.append({"name": name, "path": str(p)})
    db.set_setting("roots", json.dumps(items))
    return name


def rel_of(p: Path) -> str:
    for name, root in roots():
        try:
            rel = p.relative_to(root).as_posix()
        except ValueError:
            continue
        return "%s/%s" % (name, rel) if name else rel
    raise ValueError("not inside a library folder: %s" % p)


def abs_of(relpath: str) -> Path:
    if config.multi_root:
        name, _, rest = relpath.partition("/")
        root = dict(roots()).get(name)
        if root is None:
            raise ValueError("unknown library folder: %s" % name)
    else:
        root, rest = config.photo_root, relpath
    root = root.resolve()
    p = (root / rest).resolve()
    if root not in p.parents and p != root:
        raise ValueError("path outside the library folder")
    return p


def apply_xmp_to_db(photo_id: int, x: dict, touch: bool = False, version: int = 0) -> None:
    """What an XMP says, into the database. version: which sidecar it is (R17). The photo's own columns show the
    cover version: they follow this XMP only when it is the cover's."""
    c = db.conn()
    if version or versions.has_rows(photo_id):
        versions.upsert(photo_id, version, x, touch=touch)
        if versions.cover_of(photo_id) != version:
            if version == 0:  # the file's time and stamps still belong to the photo
                c.execute("UPDATE photos SET change_ts=COALESCE(?, change_ts), export_ts=COALESCE(?, export_ts), "
                          "print_ts=COALESCE(?, print_ts), import_ts=COALESCE(?, import_ts), xmp_mtime=? WHERE id=?",
                          (x["change_ts"], x["export_ts"], x["print_ts"], x["import_ts"], x.get("mtime"), photo_id))
            return
        if version:
            versions.mirror_cover(photo_id, touch=touch)
            return
    db.set_photo_meta(photo_id, rating=x["rating"], labels=x["labels"], tags=x["tags"],
                      title=x["title"], description=x["description"], touch=touch)
    c.execute(
        "UPDATE photos SET edited=?, change_ts=COALESCE(?, change_ts), export_ts=COALESCE(?, export_ts), "
        "print_ts=COALESCE(?, print_ts), import_ts=COALESCE(?, import_ts), xmp_mtime=? WHERE id=?",
        (x["edited"], x["change_ts"], x["export_ts"], x["print_ts"], x["import_ts"], x.get("mtime"), photo_id),
    )


def _index(changed, known, progress=False):
    """Read metadata + XMP for (path, ext, relpath, stat) tuples and insert/update them."""
    batch = 200
    for i in range(0, len(changed), batch):
        chunk = changed[i:i + batch]
        meta = media.read_metadata([c[0] for c in chunk])
        with db.write_lock:
            c = db.conn()
            for path, ext, rel, st in chunk:
                m = meta.get(str(path), {})
                folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
                row = known.get(rel)
                fields = (folder, path.name, ext, st.st_size, st.st_mtime, m.get("taken"), m.get("camera"),
                          m.get("lens"), m.get("focal"), m.get("aperture"), m.get("iso"), m.get("exposure"),
                          m.get("width"), m.get("height"), m.get("orientation") or 1)
                if row is None:
                    cur = c.execute(
                        "INSERT INTO photos(folder, filename, ext, size, mtime, taken, camera, lens, focal, aperture, iso, exposure,"
                        " width, height, orientation, relpath, first_seen, import_ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        fields + (rel, time.time(), time.time()))
                    pid = cur.lastrowid
                else:
                    pid = row["id"]
                    c.execute(
                        "UPDATE photos SET folder=?, filename=?, ext=?, size=?, mtime=?, taken=?, camera=?, lens=?, focal=?,"
                        " aperture=?, iso=?, exposure=?, width=?, height=?, orientation=?, missing=0, preview_state=0 WHERE id=?",
                        fields + (pid,))
                x = xmp.read_for_image(path)
                if x:
                    apply_xmp_to_db(pid, x)
                    edits.observe_scan(pid, x)
            c.commit()
        if progress:
            status["done"] = min(len(changed), i + batch)


def index_paths(paths) -> dict:
    """Index specific files right away (used when photos arrive from a PC). Returns {relpath: id}."""
    known = {r["relpath"]: r for r in db.conn().execute("SELECT id, relpath, missing FROM photos").fetchall()}
    items = []
    for p in paths:
        p = Path(p)
        ext = p.name.rsplit(".", 1)[-1].lower() if "." in p.name else ""
        if ext in SUPPORTED_EXTS and p.is_file():
            items.append((p, ext, rel_of(p), p.stat()))
    _index(items, known)
    queue_previews()
    rels = [i[2] for i in items]
    if not rels:
        return {}
    rows = db.conn().execute("SELECT id, relpath FROM photos WHERE relpath IN (%s)" % ",".join("?" * len(rels)), rels).fetchall()
    return {r["relpath"]: r["id"] for r in rows}


# Folders looked at every minute (a quick scan of that folder alone): the ones open in the web app, and the ones where
# an XMP just changed (darktable is working there). {relpath: until}
_hot: dict = {}
HOT_OPEN = 600           # a folder open in the web app: for 10 minutes after the last look at it
HOT_AFTER_CHANGE = 1800  # a folder where an edit changed: for 30 minutes
HOT_EVERY = 60


def touch(folder: str, seconds: int = HOT_OPEN) -> None:
    folder = (folder or "").strip("/")
    if not folder:
        return
    _hot[folder] = max(_hot.get(folder, 0), time.time() + seconds)


def hot_folders(now: Optional[float] = None) -> list:
    """The hot folders, without one inside another hot one (its scan covers it)."""
    now = now or time.time()
    for f in [f for f, t in _hot.items() if t < now]:
        _hot.pop(f, None)
    fs = sorted(_hot)
    return [f for f in fs if not any(f.startswith(o + "/") for o in fs if o != f)]


def _rels_of(xmp_changed, known) -> list:
    by_id = {r["id"]: rel for rel, r in known.items()}
    return [by_id[pid] for pid, _x in xmp_changed if pid in by_id]


def _note_found(folder: str, nx: int, nc: int, full: bool) -> None:
    from . import notices
    bits = []
    if nx:
        bits.append("%d photo%s with new ratings or edits" % (nx, "" if nx == 1 else "s"))
    if nc and not full:
        bits.append("%d new or changed photo%s" % (nc, "" if nc == 1 else "s"))
    if not bits:
        return
    try:
        notices.add("scan", "Found %s in %s" % (" and ".join(bits), folder or "the library"), data={"folder": folder})
    except Exception:  # pragma: no cover
        log.exception("notice")


def scan_busy() -> bool:
    return _scan_lock.locked()


def scan(full: bool = False, folder: str = "", after=None) -> bool:
    """Look for new, changed and gone photos and for changed XMP files (ratings, labels, tags, edits).
    folder: a library folder (relpath, with its subfolders) to look at alone: seconds instead of a walk of the
    whole library, for "Refresh" in the web app. after(result): called with the result before the scan says it is idle
    (Refresh queues preview renders there). False when another scan was already running (nothing done)."""
    folder = (folder or "").strip("/")
    base = abs_of(folder) if folder else None  # ValueError for a folder outside the library: before the lock
    if not _scan_lock.acquire(blocking=False):
        return False
    try:
        t_scan = time.time()
        status.update(state="scanning", phase="listing files", done=0, total=0, error="", started=t_scan, scope=folder)
        rts = roots()
        if not rts:
            status.update(state="idle", phase="", error="No folders yet: add one under 'Send to NAS' → Library folders.")
            return
        missing_roots = [str(r) for _, r in rts if not r.is_dir()]
        if missing_roots and len(missing_roots) == len(rts):
            status.update(state="error", error="photo folder not found: %s" % ", ".join(missing_roots))
            return
        known = {r["relpath"]: r for r in db.conn().execute(
            "SELECT id, relpath, size, mtime, xmp_mtime, missing FROM photos").fetchall()}
        seen = set()
        side = []         # (folder, name) of the version sidecars (IMG_01_02.RAF.xmp) met on the way
        changed = []      # (path, ext, rel, stat)
        xmp_changed = []  # (id, xmp dict)
        skip = _excluded_abs()
        def walk_all():
            if base is not None:
                if base.is_dir() and str(base) not in skip:
                    yield from _walk(base, skip, side)
                return
            for _, r in rts:
                if r.is_dir():
                    yield from _walk(r, skip, side)
        offline = tuple("%s/" % n for n, r in rts if n and not r.is_dir())
        for path, ext, names in walk_all():
            rel = rel_of(path)
            seen.add(rel)
            try:
                st = path.stat()
            except OSError:
                continue
            row = known.get(rel)
            if row is None or full or row["size"] != st.st_size or abs((row["mtime"] or 0) - st.st_mtime) > 1 or row["missing"]:
                changed.append((path, ext, rel, st))
            else:
                sc = xmp.sidecar_path(path)
                alt = xmp.alt_sidecar_path(path)
                xm = None
                for cand in (sc, alt):
                    if cand.name not in names:  # not in the folder: no need to ask the disk (two of three looks, x 67,000)
                        continue
                    try:
                        xm = cand.stat().st_mtime
                        break
                    except OSError:
                        pass
                if xm is not None and abs((row["xmp_mtime"] or 0) - xm) > 1:
                    x = xmp.read_for_image(path)
                    if x:
                        xmp_changed.append((row["id"], x))
        status.update(phase="reading metadata", total=len(changed))
        _index(changed, known, progress=True)
        if xmp_changed:
            status.update(phase="reading changed XMP files")
            with db.write_lock:
                for pid, x in xmp_changed:
                    apply_xmp_to_db(pid, x)
                    edits.observe_scan(pid, x)  # a changed darktable edit that no agent posted: "edited outside LPL"
                db.conn().commit()
            from . import autotag
            autotag.mark([pid for pid, _x in xmp_changed])
        try:
            nv = versions.sync(side, seen, rel_of, edits)  # versions of photos (also those whose photo did not change)
        except Exception:  # pragma: no cover
            log.exception("version scan failed")
            nv = 0
        # photos in a folder that is currently unplugged (e.g. external drive) are kept as they are
        inside = (lambda rel: rel.startswith(folder + "/") and str(base) not in skip) if folder else (lambda rel: True)
        missing = [r["id"] for rel, r in known.items() if rel not in seen and not r["missing"] and inside(rel)
                   and not (offline and rel.startswith(offline))]
        if missing:
            with db.write_lock:
                db.conn().executemany("UPDATE photos SET missing=1 WHERE id=?", [(m,) for m in missing])
                db.conn().commit()
        secs = round(time.time() - t_scan, 1)
        result = {"folder": folder, "seconds": secs, "photos": len(seen), "new_or_changed": len(changed),
                  "xmp_changed": len(xmp_changed), "versions": nv, "missing": len(missing)}
        if after is not None:
            try:
                after(result)
            except Exception:  # pragma: no cover
                log.exception("after scan")
        result["ended"] = time.time()
        status.update(state="idle", phase="", last_result=result)
        if xmp_changed or changed:
            _note_found(folder, len(xmp_changed), len(changed), full)
            # a folder where darktable is writing: looked at every minute for a while
            for rel in {path_rel.rsplit("/", 1)[0] if "/" in path_rel else "" for path_rel in _rels_of(xmp_changed, known)}:
                touch(rel, HOT_AFTER_CHANGE)
        if not folder:  # last_scan / last_seconds: the whole library (shown in Settings and the status log)
            status.update(last_scan=time.time(), last_seconds=secs)
        log.info("scan%s done in %.1f s: %d new/changed, %d xmp changed, %d versions, %d missing",
                 " of %s" % folder if folder else "", secs, len(changed), len(xmp_changed), nv, len(missing))
    except Exception as e:  # pragma: no cover
        log.exception("scan failed")
        status.update(state="error", error=str(e))
    finally:
        _scan_lock.release()
        queue_previews()
    return True


def _do_preview(pid: int, rel: str, ext: str, orient: int) -> None:
    try:
        media.make_previews(pid, abs_of(rel), ext, orient)
        state = 1
    except Exception as e:
        log.warning("preview failed for %s: %s", rel, e)
        state = -1
    from . import autotag
    with db.write_lock:
        c = db.conn()
        c.execute("UPDATE photos SET preview_state=?, preview_ver=preview_ver+1 WHERE id=?", (state, pid))
        if state == 1:
            autotag.preview_changed(pid, rendered=False)
        c.commit()
    if state == 1:
        autotag.mark([pid])


def _low_priority() -> None:
    """Host mode: this preview thread yields to whatever the PC's owner is doing (the first pass can take an hour)."""
    try:
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            k.SetThreadPriority(k.GetCurrentThread(), -1)  # THREAD_PRIORITY_BELOW_NORMAL
        else:
            os.nice(10)  # Linux: per thread
    except Exception:  # pragma: no cover
        pass


def _worker() -> None:
    if config.low_priority:
        _low_priority()
    while True:
        _prio, _n, pid, rel, ext, orient = _pq.get()
        try:
            with _inflight_lock:
                if pid not in _preview_inflight:
                    continue  # already done (it was queued twice: normal + priority)
            _do_preview(pid, rel, ext, orient)
        except Exception:  # pragma: no cover
            log.exception("preview worker")
        finally:
            with _inflight_lock:
                _preview_inflight.discard(pid)
                status["previews_pending"] = len(_preview_inflight)


def _ensure_workers() -> None:
    global _workers_started
    if _workers_started:
        return
    _workers_started = True
    for i in range(max(1, config.preview_workers)):
        threading.Thread(target=_worker, name="preview-%d" % i, daemon=True).start()


def _enqueue(rows, prio: int) -> None:
    _ensure_workers()
    with _inflight_lock:
        for r in rows:
            if prio > 0 and r["id"] in _preview_inflight:
                continue
            _preview_inflight.add(r["id"])
            _pq.put((prio, next(_seq), r["id"], r["relpath"], r["ext"], r["orientation"] or 1))
        status["previews_pending"] = len(_preview_inflight)


def queue_previews() -> None:
    rows = db.conn().execute(
        "SELECT id, relpath, ext, orientation FROM photos WHERE preview_state=0 AND missing=0 ORDER BY taken DESC").fetchall()
    _enqueue(rows, 1)


def prioritize(ids) -> None:
    """Make these previews next (folder covers, photos on screen)."""
    ids = [int(i) for i in ids][:500]
    if not ids:
        return
    rows = db.conn().execute("SELECT id, relpath, ext, orientation FROM photos WHERE preview_state=0 AND missing=0 AND id IN (%s)"
                             % ",".join(map(str, ids))).fetchall()
    _enqueue(rows, 0)


UPRIGHT_KEY = "previews_upright_v2"


def fix_sideways_previews() -> int:
    """Previews stored sideways (docs/phone-fixes-1.md fix 2) are made again from the original: their files go and the
    photo's preview is queued; a version's own sideways preview goes too (the photo's shows until that version is
    rendered again). Only previews that are provably the unturned original (media.unturned_render: the photo's EXIF
    orientation turns it and the preview has exactly the original's ratio, in the original's direction). Nothing is
    rotated in place. Returns how many photos were affected."""
    from PIL import Image
    c = db.conn()
    rows = c.execute("SELECT id, width, height, orientation FROM photos WHERE orientation IN (5,6,7,8) AND width>0 AND height>0").fetchall()
    has_versions = bool(c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='photo_versions'").fetchone())
    fixed = []
    for r in rows:
        ns = [0]
        if has_versions:
            ns += [v["n"] for v in c.execute("SELECT n FROM photo_versions WHERE photo_id=? AND n>0", (r["id"],)).fetchall()]
        bad = []
        for n in ns:
            t, l = media.preview_paths(r["id"], n)
            f = l if l.is_file() else t
            if not f.is_file():
                continue
            try:
                with Image.open(f) as im:
                    size = im.size
            except Exception:
                continue
            if media.unturned_render(size, r["width"], r["height"], r["orientation"]):
                bad.append(n)
        if not bad:
            continue
        for n in bad:
            for f in media.preview_paths(r["id"], n):
                try:
                    f.unlink()
                except OSError:
                    pass
        fixed.append((r["id"], 0 in bad, [n for n in bad if n]))
    if fixed:
        with db.write_lock:
            for pid, main, vs in fixed:
                if main:
                    c.execute("UPDATE photos SET preview_state=0, preview_ver=preview_ver+1 WHERE id=?", (pid,))
                else:
                    c.execute("UPDATE photos SET preview_ver=preview_ver+1 WHERE id=?", (pid,))
                for n in vs:
                    c.execute("UPDATE photo_versions SET preview_ver=preview_ver+1 WHERE photo_id=? AND n=?", (pid, n))
            c.commit()
        log.info("previews: %d photo(s) were shown sideways; made again from the original", len(fixed))
    return len(fixed)


def start_background() -> None:
    def loop():
        if db.get_setting(UPRIGHT_KEY) != "1":  # once per library
            try:
                fix_sideways_previews()
            except Exception:  # pragma: no cover
                log.exception("checking previews for sideways ones failed")
            db.set_setting(UPRIGHT_KEY, "1")
        scan()
        while config.scan_interval > 0:
            time.sleep(config.scan_interval)
            scan()
    threading.Thread(target=loop, name="scanner", daemon=True).start()

    def hot_loop():
        while True:
            time.sleep(HOT_EVERY)
            for f in hot_folders():
                try:
                    scan(folder=f)
                except Exception:  # noqa: BLE001 (a folder that went away, an unplugged drive)
                    _hot.pop(f, None)
    threading.Thread(target=hot_loop, name="scanner-hot", daemon=True).start()
