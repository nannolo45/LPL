# SPDX-License-Identifier: GPL-3.0-or-later
"""The notification center (lpl/notices.py) and the folders looked at every minute (scanner.touch / hot_folders)."""
import json
import os
import shutil
import time

from PIL import Image

from lpl import db, notices, scanner, xmp


def test_render_jobs_and_notes_listed_then_cleared(client):
    with db.write_lock:
        db.conn().execute("DELETE FROM jobs")
        db.conn().execute("DELETE FROM notices")
        db.conn().commit()
    db.set_setting("notices_cleared", "0")
    ids = [r[0] for r in db.conn().execute("SELECT id FROM photos WHERE missing=0 ORDER BY id LIMIT 2")]
    client.post("/api/agents/heartbeat", json={"id": "pc-n", "name": "Desktop", "os": "linux", "state": {}, "caps": ["render"]})
    with db.write_lock:
        c = db.conn()
        c.execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES('pc-n','render',?,?)", (json.dumps({"ids": ids, "auto": True}), time.time()))
        c.execute("INSERT INTO jobs(agent_id,kind,payload,created,status,ended) VALUES('pc-n','render',?,?,'done',?)",
                  (json.dumps({"ids": ids[:1]}), time.time() - 100, time.time() - 50))
        c.commit()
    notices.add("scan", "Found 1 photo with new ratings or edits in 2024")
    items = client.get("/api/notices").json()["items"]
    assert items[0]["active"] and items[0]["text"].startswith("Waiting for Desktop to render 2 previews") and items[0]["why"] == "new edits"
    texts = [i["text"] for i in items]
    assert "Found 1 photo with new ratings or edits in 2024" in texts
    ended = next(i for i in items if i["kind"] == "job:render" and not i["active"])
    assert ended["level"] == "error" and "0 of 1 previews arrived" in ended["text"]  # no preview came back
    assert client.post("/api/notices/clear").json()["ok"]
    after = client.get("/api/notices").json()["items"]
    assert [i["active"] for i in after] == [True]  # only the job still going
    with db.write_lock:
        db.conn().execute("DELETE FROM jobs")
        db.conn().execute("DELETE FROM agents WHERE id='pc-n'")
        db.conn().commit()


def test_open_folder_is_hot_and_changed_folder_too(client):
    scanner._hot.clear()
    client.post("/api/photos/query", json={"filters": {"folder": "2024/2024-05-01 Walk"}, "sort": [], "limit": 1})
    assert scanner.hot_folders() == ["2024/2024-05-01 Walk"]
    scanner.touch("2024")
    assert scanner.hot_folders() == ["2024"]  # one scan of 2024 covers the folder inside it
    assert scanner.hot_folders(now=time.time() + scanner.HOT_OPEN + 5) == []
    from conftest import PHOTOS
    d = PHOTOS / "hot"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir()
    Image.new("RGB", (30, 20)).save(d / "H.jpg")
    scanner.scan()
    (d / "H.jpg.xmp").write_bytes(xmp.apply_meta(None, rating=2))
    t = time.time() + 5
    os.utime(d / "H.jpg.xmp", (t, t))
    scanner._hot.clear()
    scanner.scan()
    assert "hot" in scanner.hot_folders()
    assert any("new ratings or edits in the library" in i["text"] for i in client.get("/api/notices").json()["items"])
    shutil.rmtree(d)
    scanner.scan()
    scanner._hot.clear()
