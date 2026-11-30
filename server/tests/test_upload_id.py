# SPDX-License-Identifier: GPL-3.0-or-later
"""Repeat-safe export upload (R20, docs/device-tokens-upload-id.md): an (agent, upload_id) pair stores one file at most."""
import threading
import time

from lpl import db
from lpl.config import config
from test_exports import PHONE, jpeg, lib, post  # noqa: F401  (lib is a fixture)


def files(lib_id):
    return sorted(p.name for p in (config.photo_root / "exports" / "exp-lib" / "2026" / "trip").glob("*") if p.is_file())


def test_repeat_answers_the_same_export(client, lib):
    a = post(client, lib, upload_id="u-1", size=len(jpeg()))
    assert a.status_code == 200 and "repeat" not in a.json()
    b = post(client, lib, upload_id="u-1", size=len(jpeg()))
    assert b.status_code == 200, b.text
    assert b.json() == {"export_id": a.json()["export_id"], "path": a.json()["path"], "repeat": True}
    c = post(client, lib, upload_id="u-1")  # no size: the bytes received are compared
    assert c.json()["repeat"] is True and c.json()["export_id"] == a.json()["export_id"]
    assert files(lib) == ["out.jpg"]
    assert len(client.get("/api/photos/%d/exports" % lib).json()["exports"]) == 1


def test_conflict(client, lib):
    post(client, lib, upload_id="u-2")
    other = jpeg((80, 60))
    r = post(client, lib, upload_id="u-2", size=len(other), body=other)
    assert r.status_code == 409 and r.json() == {"error": "upload_id_conflict"}
    r = post(client, lib, upload_id="u-2", body=other)  # no size, other bytes
    assert r.status_code == 409
    pid2 = db.conn().execute("SELECT id FROM photos WHERE id<>? LIMIT 1", (lib,)).fetchone()["id"]
    r = post(client, pid2, upload_id="u-2")  # same pair, another photo
    assert r.status_code == 409 and r.json()["error"] == "upload_id_conflict"
    assert files(lib) == ["out.jpg"]


def test_same_id_other_agent_is_another_upload(client, lib):
    post(client, lib, upload_id="u-3")
    r = client.post("/api/photos/%d/exports" % lib, params=dict(agent="other-phone", name="out.jpg", upload_id="u-3"),
                    content=jpeg())
    assert r.status_code == 200 and "repeat" not in r.json()
    assert files(lib) == ["out (2).jpg", "out.jpg"]


def test_deleted_then_again(client, lib):
    a = post(client, lib, upload_id="u-4").json()
    client.delete("/api/photos/%d/exports/%d" % (lib, a["export_id"]))  # web UI delete: row gone
    b = post(client, lib, upload_id="u-4").json()
    assert "repeat" not in b  # (the id may be reused: SQLite numbers after the highest row left)
    (config.photo_root / b["path"]).unlink()  # file removed by hand: row stays, file gone
    c = post(client, lib, upload_id="u-4").json()
    assert "repeat" not in c and c["export_id"] != b["export_id"]
    assert files(lib) == ["out.jpg"]
    rows = db.conn().execute("SELECT id, upload_id FROM photo_exports WHERE photo_id=? ORDER BY id", (lib,)).fetchall()
    assert [(r[0], r[1]) for r in rows] == [(b["export_id"], None), (c["export_id"], "u-4")]


def test_no_upload_id_unchanged(client, lib):
    post(client, lib)
    post(client, lib)
    assert files(lib) == ["out (2).jpg", "out.jpg"]


def test_bad_upload_id(client, lib):
    for bad in ("", "a" * 65, "a b", "ä", "x/y"):
        r = post(client, lib, upload_id=bad)
        assert r.status_code == 400, bad
    assert post(client, lib, upload_id="A-z_9" + "x" * 59).status_code == 200


def test_parallel_same_pair_stores_one_file(client, lib):
    body = jpeg()

    def slow():
        yield body[:10]
        time.sleep(0.4)
        yield body[10:]

    out = []

    def go():
        out.append(client.post("/api/photos/%d/exports" % lib, content=slow(),
                               params=dict(agent=PHONE["id"], name="out.jpg", upload_id="u-par", size=len(body))))

    ts = [threading.Thread(target=go) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert [r.status_code for r in out] == [200, 200, 200]
    assert len({r.json()["export_id"] for r in out}) == 1
    assert sorted(bool(r.json().get("repeat")) for r in out) == [False, True, True]
    assert files(lib) == ["out.jpg"]


def test_unique_index(client, lib):
    """The database itself refuses a second row with one pair (the last line of defence)."""
    import sqlite3
    import pytest
    post(client, lib, upload_id="u-idx")
    with pytest.raises(sqlite3.IntegrityError):
        db.conn().execute("INSERT INTO photo_exports(photo_id,version,path,name,size,format,created,agent,upload_id) "
                          "VALUES(?,0,'x','x',1,'jpeg',0,?,'u-idx')", (lib, PHONE["id"]))
    db.conn().rollback()


def test_cap(client, lib):
    r = client.post("/api/agents/heartbeat", json=dict(PHONE, caps=["exports"])).json()
    assert "upload_id" in r["server_caps"]
