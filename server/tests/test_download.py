# SPDX-License-Identifier: GPL-3.0-or-later
"""Downloads from the browser (8 Dec 2026): zip of originals with sidecars, zip of JPEGs, name clashes, MISSING.txt,
the form post, one photo's JPEG."""
import io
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


def test_bad_requests(client):
    assert client.get("/api/download", params={"ids": "", "kind": "original"}).status_code == 400
    assert client.get("/api/download", params={"ids": "1", "kind": "tiff"}).status_code == 400
    assert client.get("/api/download", params={"ids": "999999"}).status_code == 404
