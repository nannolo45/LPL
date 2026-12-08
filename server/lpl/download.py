# SPDX-License-Identifier: GPL-3.0-or-later
"""Download photos from the browser (8 Dec 2026): one photo or many, as the original files or as JPEGs.

GET  /api/photos/{pid}/jpeg          the photo as LPL shows it (its large preview: the cover version, with its edits)
GET  /api/download?ids=1,2&kind=...  a zip; POST takes the same fields as a form, for selections too long for a URL

kind: "original" (the file on the NAS, with its darktable sidecars .xmp) or "jpeg" (the large previews). The zip is
streamed as it is written (stored, not compressed: photos do not compress), so the download starts at once and
nothing is staged on the NAS. Photos whose file or preview is missing are listed in a MISSING.txt in the zip."""
import time
from typing import Iterator, List, Optional, Tuple
from pathlib import Path
from urllib.parse import parse_qs
import zipfile

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from . import db, media, scanner, versions

router = APIRouter()
CHUNK = 1 << 20
MAX_IDS = 20000


class _Sink:
    """A write-only file for ZipFile: it keeps what was written until the generator takes it."""

    def __init__(self):
        self.buf = bytearray()

    def write(self, b) -> int:
        self.buf += b
        return len(b)

    def flush(self):
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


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


def _sidecars(pid: int, img: Path) -> List[Path]:
    ns = {0} | {int(v["n"]) for v in versions.list_versions(pid)}
    return [p for p in (versions.version_path(img, n) for n in sorted(ns)) if p.is_file()]


def _files(ids: List[int], kind: str) -> Tuple[List[Tuple[Path, str]], List[str]]:
    """[(path on disk, name in the zip)], [missing lines]. Names are unique: a clash gets " (2)" before the extension."""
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

    for pid in ids:
        r = _row(pid)
        if not r:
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


def _stream(files: List[Tuple[Path, str]], missing: List[str]) -> Iterator[bytes]:
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for path, name in files:
            try:
                st = path.stat()
                zi = zipfile.ZipInfo(name, time.localtime(max(st.st_mtime, 315532800))[:6])
                zi.compress_type = zipfile.ZIP_STORED
                with path.open("rb") as src, zf.open(zi, "w", force_zip64=True) as dst:
                    while True:
                        b = src.read(CHUNK)
                        if not b:
                            break
                        dst.write(b)
                        if len(sink.buf) >= CHUNK:
                            yield sink.take()
            except OSError as e:
                missing.append("%s: %s" % (name, e.strerror or e))
            yield sink.take()
        if missing:
            zf.writestr("MISSING.txt", "These could not be added:\n" + "\n".join(missing) + "\n")
    yield sink.take()


def _ids(raw: str) -> List[int]:
    ids: List[int] = []
    seen = set()
    for x in (raw or "").replace(" ", "").split(","):
        if x.isdigit() and int(x) not in seen:
            seen.add(int(x))
            ids.append(int(x))
    return ids[:MAX_IDS]


def _zip(ids: List[int], kind: str, name: str):
    if kind not in ("original", "jpeg"):
        raise HTTPException(400, "kind must be original or jpeg")
    if not ids:
        raise HTTPException(400, "no photos")
    files, missing = _files(ids, kind)
    if not files:
        raise HTTPException(404, "; ".join(missing[:5]) or "photos not found")
    zname = "".join(c for c in (name or "") if c.isalnum() or c in " -_.()").strip()[:80] or \
        "LPL %d photo%s%s" % (len(ids), "" if len(ids) == 1 else "s", " (JPEG)" if kind == "jpeg" else "")
    if not zname.lower().endswith(".zip"):
        zname += ".zip"
    from urllib.parse import quote
    return StreamingResponse(_stream(files, missing), media_type="application/zip",
                             headers={"Content-Disposition": "attachment; filename*=UTF-8''%s" % quote(zname),
                                      "Cache-Control": "no-store"})


@router.get("/api/download")
def download_get(ids: str = "", kind: str = "original", name: str = ""):
    return _zip(_ids(ids), kind, name)


@router.post("/api/download")
async def download_post(request: Request):
    """A plain form post (application/x-www-form-urlencoded), so the browser saves the answer as a file."""
    q = parse_qs((await request.body()).decode("utf-8", "replace"))
    first = lambda k, d="": (q.get(k) or [d])[0]  # noqa: E731
    return _zip(_ids(",".join(q.get("ids") or [])), first("kind", "original"), first("name"))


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
