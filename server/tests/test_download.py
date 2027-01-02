# SPDX-License-Identifier: GPL-3.0-or-later
"""Downloads from the browser (8 Dec 2026): zip of originals with sidecars, zip of JPEGs, name clashes, MISSING.txt,
the form post, one photo's JPEG."""
import io
import json
import time
import zipfile

from lpl import db, media, scanner


def _ids():
    rows = db.conn().execute("SELECT id, relpath, filename FROM photos WHERE relpath LIKE '2024/%' ORDER BY relpath").fetchall()
    return [dict(r) for r in rows]


def _zip(r):
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    return zipfile.ZipFile(io.BytesIO(r.content))


def test_zip_of_originals_with_sidecar(client):
    rows = _ids()
    a = rows[0]
    img = scanner.abs_of(a["relpath"])
    side = img.with_name(img.name + ".xmp")
    side.write_text("<x/>")
    try:
        z = _zip(client.get("/api/download", params={"ids": ",".join(str(r["id"]) for r in rows), "kind": "original"}))
        names = z.namelist()
        assert a["filename"] in names and a["filename"] + ".xmp" in names
        assert z.read(a["filename"]) == img.read_bytes()
        assert len([n for n in names if n.endswith(".jpg")]) == len(rows)
        assert "MISSING.txt" not in names
    finally:
        side.unlink()


def test_name_clash_and_missing(client):
    rows = _ids()
    a, b = rows[0], rows[1]
    with db.write_lock:  # two photos with the same name in different folders
        db.conn().execute("UPDATE photos SET filename=? WHERE id=?", (a["filename"], b["id"]))
        db.conn().commit()
    try:
        # b's preview may or may not exist; the JPEG zip lists the ones without one
        z = _zip(client.post("/api/download", data={"ids": "%d,%d,999999" % (a["id"], b["id"]), "kind": "original"}))
        assert sorted(z.namelist())[:2] == sorted([a["filename"], a["filename"].replace(".jpg", " (2).jpg")])
    finally:
        with db.write_lock:
            db.conn().execute("UPDATE photos SET filename=? WHERE id=?", (b["filename"], b["id"]))
            db.conn().commit()


def test_zip_of_jpegs_and_one_jpeg(client):
    rows = _ids()
    a, b = rows[0], rows[1]
    _, la = media.preview_paths(a["id"], 0)
    la.parent.mkdir(parents=True, exist_ok=True)
    la.write_bytes(b"\xff\xd8fakejpeg")
    _, lb = media.preview_paths(b["id"], 0)
    had_b = lb.is_file()
    if had_b:
        keep = lb.read_bytes(); lb.unlink()
    try:
        z = _zip(client.get("/api/download", params={"ids": "%d,%d" % (a["id"], b["id"]), "kind": "jpeg"}))
        assert z.read(a["filename"].rsplit(".", 1)[0] + ".jpg") == b"\xff\xd8fakejpeg"
        assert b["relpath"] in z.read("MISSING.txt").decode()
        r = client.get("/api/photos/%d/jpeg" % a["id"])
        assert r.status_code == 200 and r.content == b"\xff\xd8fakejpeg" and "attachment" in r.headers["content-disposition"]
        assert client.get("/api/photos/%d/jpeg" % b["id"]).status_code == 404
    finally:
        if had_b:
            lb.write_bytes(keep)


def test_series_zip_numbered_in_given_order(client):
    """A series' download (19 Dec 2026): the files are numbered in the order the ids came (the series' order) and the
    zip carries the series' name."""
    rows = _ids()
    a, b, c = rows[0], rows[1], rows[2]
    r = client.post("/api/download", data={"ids": "%d,%d,%d" % (c["id"], a["id"], b["id"]), "kind": "original",
                                           "name": "Grecia (originals)", "numbered": "1"})
    z = _zip(r)
    names = [n for n in z.namelist() if not n.endswith(".xmp")]
    assert names == ["01 " + c["filename"], "02 " + a["filename"], "03 " + b["filename"]]
    assert "Grecia%20%28originals%29.zip" in r.headers["content-disposition"]
    plain = _zip(client.post("/api/download", data={"ids": "%d,%d" % (a["id"], b["id"]), "kind": "original"}))
    assert a["filename"] in plain.namelist()


def test_bad_requests(client):
    assert client.get("/api/download", params={"ids": "", "kind": "original"}).status_code == 400
    assert client.get("/api/download", params={"ids": "1", "kind": "tiff"}).status_code == 400
    assert client.get("/api/download", params={"ids": "999999"}).status_code == 404


# ---------------------------------------------------------------- full resolution, rendered by the NAS (fake engine)
from test_nas_worker import nas, originals, run_next  # noqa: E402,F401  the fake-engine fixture


def test_full_size_jpeg_rendered_then_downloaded(nas):
    client, nasworker, log = nas
    ids = originals()[:2]
    # nothing rendered yet: a NAS export job is queued for both, and the zip has only MISSING.txt
    r = client.post("/api/download/full", json={"ids": ids})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ready"] == [] and j["job"] and len(j["jobs"]) == 1
    assert client.get("/api/download", params={"ids": ",".join(map(str, ids)), "kind": "full"}).status_code == 404
    run_next(nasworker)
    assert nasworker.job_state(j["job"]["id"])["status"] == "done"
    # now both are ready: no new job, a zip of two JPEGs; one photo alone is its file
    j2 = client.post("/api/download/full", json={"ids": ids}).json()
    assert sorted(j2["ready"]) == sorted(ids) and j2["job"] is None
    z = _zip(client.get("/api/download", params={"ids": ",".join(map(str, ids)), "kind": "full"}))
    assert len([n for n in z.namelist() if n.endswith(".jpg")]) == 2 and "MISSING.txt" not in z.namelist()
    one = client.get("/api/download", params={"ids": str(ids[0]), "kind": "full"})
    assert one.status_code == 200 and one.headers["content-type"] == "image/jpeg"
    # a newer edit makes the render stale: it is rendered again
    from lpl import db
    with db.write_lock:
        db.conn().execute("UPDATE photos SET xmp_mtime=? WHERE id=?", (time.time() + 60, ids[0]))
        db.conn().execute("UPDATE photo_versions SET mtime=? WHERE photo_id=?", (time.time() + 60, ids[0]))
        db.conn().commit()
    j3 = client.post("/api/download/full", json={"ids": ids}).json()
    assert j3["ready"] == [ids[1]] and j3["job"]
    run_next(nasworker)
    req = [json.loads(x) for x in log.read_text().splitlines()][-1]["req"]
    assert req["options"]["format"] == "jpeg" and "max_width" not in req["options"]  # full size
    assert [it["id"] for it in req["items"]] == [ids[0]]


def test_full_size_refused_without_engine(clean, monkeypatch):
    monkeypatch.setenv("LPL_ENGINE_CMD", "")
    monkeypatch.setenv("LPL_ENGINE_DIR", "/nonexistent")
    from lpl import db
    pid = db.conn().execute("SELECT id FROM photos LIMIT 1").fetchone()[0]
    r = clean.post("/api/download/full", json={"ids": [pid]})
    assert r.status_code == 409 and r.json()["message"]


def test_download_link_is_a_plain_get(client):
    """19 Dec 2026: Android's download manager fetches the URL again as a GET, so a zip comes from a link."""
    rows = _ids()
    a, b = rows[0], rows[1]
    r = client.post("/api/download/link", json={"ids": [b["id"], a["id"]], "kind": "original", "name": "Berlin BW - 01 (originals)", "numbered": True})
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert url.startswith("/api/download/t/") and url.endswith("Berlin%20BW%20-%2001%20%28originals%29.zip")
    for _ in range(2):  # can be fetched again (a retry)
        z = _zip(client.get(url))
        assert [n for n in z.namelist() if not n.endswith(".xmp")] == ["01 " + b["filename"], "02 " + a["filename"]]
    assert client.get("/api/download/t/nope/x.zip").status_code == 404
    assert client.post("/api/download/link", json={"ids": [], "kind": "original"}).status_code == 400


def test_download_link_needs_no_cookie_but_making_one_does(client, monkeypatch):
    from lpl.config import config
    rows = _ids()
    url = client.post("/api/download/link", json={"ids": [rows[0]["id"]], "kind": "original"}).json()["url"]
    monkeypatch.setattr(config, "password", "secret-pw")
    client.cookies.clear()
    assert client.post("/api/download/link", json={"ids": [rows[0]["id"]], "kind": "original"}).status_code == 401
    assert client.get(url).status_code == 200


def test_zip_is_prepared_then_has_a_size_resumes_and_reads_as_a_stream(client):
    """2 Jan 2027: on Tom's phone a series zip showed no progress, came in pieces and a 1 GB zip showed one photo.
    Now the link prepares the zip (CRCs, with progress), the download has Content-Length, ETag and ranges, and every
    local header carries size and CRC (no data descriptor, which streaming readers refuse for stored entries)."""
    import struct
    rows = _ids()
    ids = [r["id"] for r in rows]
    r = client.post("/api/download/link", json={"ids": ids, "kind": "original", "name": "Grecia (originals)", "numbered": True}).json()
    tok = r["token"]
    for _ in range(100):
        st = client.get("/api/download/prep/%s" % tok).json()
        if st["state"] != "preparing":
            break
        time.sleep(0.05)
    assert st["state"] == "ready" and st["files_done"] == st["files"] == len(rows) and st["bytes_done"] == st["bytes"]
    full = client.get(r["url"])
    assert full.status_code == 200 and int(full.headers["content-length"]) == len(full.content) == st["size"]
    assert full.headers["accept-ranges"] == "bytes" and full.headers["etag"]
    data = full.content
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.testzip() is None and [n.split(" ", 1)[0] for n in z.namelist()] == ["%02d" % i for i in range(1, len(rows) + 1)]
    for info in z.infolist():   # local header: no data-descriptor flag, real CRC and size
        flags, crc, csize, usize = struct.unpack("<6xH6xIII", data[info.header_offset:info.header_offset + 26])
        assert not flags & 8 and crc == info.CRC and usize == csize == info.file_size
    # a dropped download resumes where it stopped
    part = client.get(r["url"], headers={"Range": "bytes=1000-", "If-Range": full.headers["etag"]})
    assert part.status_code == 206 and part.content == data[1000:]
    assert part.headers["content-range"] == "bytes 1000-%d/%d" % (len(data) - 1, len(data))
    # a stale If-Range gets the whole file; a range past the end is refused
    assert client.get(r["url"], headers={"Range": "bytes=1000-", "If-Range": '"old"'}).status_code == 200
    assert client.get(r["url"], headers={"Range": "bytes=%d-" % len(data)}).status_code == 416
    h = client.head(r["url"])
    assert h.status_code == 200 and int(h.headers["content-length"]) == len(data)
    assert client.post("/api/download/prep/%s/stop" % tok).json()["ok"]
    assert client.get("/api/download/prep/nope").status_code == 404
