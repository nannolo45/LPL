# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh one folder (POST /api/scan with folder): a rating changed outside LPL is picked up, only that folder is
looked at, and photos elsewhere are never marked missing by it."""
import shutil
import time

import pytest
from PIL import Image

from lpl import db, scanner, xmp


def rating_of(pid):
    return db.conn().execute("SELECT rating FROM photos WHERE id=?", (pid,)).fetchone()["rating"]


def wait_idle(client, after):
    for _ in range(200):
        r = client.get("/api/status").json()["scan"]
        if r["state"] != "scanning" and (r.get("last_result") or {}).get("ended", 0) >= after:
            return r["last_result"]
        time.sleep(0.05)
    raise AssertionError("scan did not end")


@pytest.fixture()
def two(client):
    from conftest import PHOTOS
    dirs = [PHOTOS / "refresh" / "a", PHOTOS / "refresh" / "b"]
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        Image.new("RGB", (40, 30), (10, 20, 30)).save(d / "P.jpg", quality=90)
        (d / "P.jpg.xmp").write_bytes(xmp.apply_meta(None, rating=1))
    scanner.scan()
    ids = [db.conn().execute("SELECT id FROM photos WHERE relpath=?", ("refresh/%s/P.jpg" % n,)).fetchone()["id"] for n in "ab"]
    yield dirs, ids
    shutil.rmtree(PHOTOS / "refresh", ignore_errors=True)
    scanner.scan()


def bump(path, rating):
    path.write_bytes(xmp.apply_meta(path.read_bytes(), rating=rating))
    t = time.time() + 5  # a later mtime than the one recorded, whatever the file system's clock resolution
    import os
    os.utime(path, (t, t))


def test_folder_refresh_reads_new_rating_only_there(client, two):
    dirs, (a, b) = two
    bump(dirs[0] / "P.jpg.xmp", 4)
    bump(dirs[1] / "P.jpg.xmp", 5)
    t = time.time()
    r = client.post("/api/scan", json={"folder": "refresh/a"}).json()
    assert r["ok"] and not r["busy"]
    res = wait_idle(client, t)
    assert res["folder"] == "refresh/a" and res["photos"] == 1 and res["xmp_changed"] == 1
    assert rating_of(a) == 4
    assert rating_of(b) == 1  # not looked at
    others = db.conn().execute("SELECT COUNT(*) n FROM photos WHERE missing=1 AND relpath NOT LIKE 'refresh/%'").fetchone()["n"]
    assert others == 0


def test_folder_refresh_marks_gone_photos_in_that_folder(client, two):
    dirs, (a, b) = two
    (dirs[0] / "P.jpg").unlink()
    assert scanner.scan(folder="refresh") is True
    assert db.conn().execute("SELECT missing FROM photos WHERE id=?", (a,)).fetchone()["missing"] == 1
    assert db.conn().execute("SELECT missing FROM photos WHERE id=?", (b,)).fetchone()["missing"] == 0


def test_whole_library_still_works_and_bad_folder_is_refused(client, two):
    dirs, (a, b) = two
    bump(dirs[1] / "P.jpg.xmp", 3)
    assert scanner.scan() is True
    assert rating_of(b) == 3
    assert client.post("/api/scan", json={"folder": "../etc"}).status_code == 400


def test_busy_scan_is_reported(client, two):
    scanner._scan_lock.acquire()
    try:
        assert client.post("/api/scan", json={"folder": "refresh/a"}).json()["busy"] is True
        assert scanner.scan(folder="refresh/a") is False
    finally:
        scanner._scan_lock.release()
