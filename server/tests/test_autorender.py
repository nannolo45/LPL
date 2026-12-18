# SPDX-License-Identifier: GPL-3.0-or-later
"""Render new edits automatically on a chosen device (lpl/autorender.py)."""
import json
import time

import pytest

from lpl import autorender, db

PC = {"id": "pc-auto", "name": "Desktop", "os": "windows", "state": {}, "caps": ["render"]}


@pytest.fixture()
def setup(client):
    with db.write_lock:
        db.conn().execute("DELETE FROM jobs")
        db.conn().commit()
    ids = [r[0] for r in db.conn().execute("SELECT id FROM photos WHERE missing=0 ORDER BY id LIMIT 3")]
    yield client, ids
    autorender.put(None)
    with db.write_lock:
        db.conn().execute("DELETE FROM jobs")
        db.conn().execute("DELETE FROM agents WHERE id=?", (PC["id"],))
        db.conn().execute("UPDATE photos SET edited=0, xmp_mtime=NULL WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
        db.conn().commit()


def stale(ids, mtime):
    with db.write_lock:
        db.conn().executemany("UPDATE photos SET edited=1, preview_src='embedded', xmp_mtime=? WHERE id=?", [(mtime, i) for i in ids])
        db.conn().commit()


def jobs():
    return [(r["agent_id"], json.loads(r["payload"])["ids"]) for r in db.conn().execute("SELECT * FROM jobs WHERE kind='render' ORDER BY id")]


def test_off_by_default_and_choice_listed(setup):
    client, ids = setup
    client.post("/api/agents/heartbeat", json=PC)
    r = client.get("/api/previews/auto").json()
    assert r["device"] is None and any(d["id"] == "pc-auto" and d["online"] and d["can"] for d in r["devices"])
    stale(ids[:1], time.time() - 600)
    assert autorender.tick() == 0 and jobs() == []


def test_renders_new_edits_on_the_chosen_pc_when_online(setup):
    client, ids = setup
    client.post("/api/agents/heartbeat", json=PC)
    assert client.put("/api/previews/auto", json={"device": "pc-auto"}).json()["device"] == "pc-auto"
    since = autorender.get()["since"]
    stale(ids[:1], since - 60)            # before the setting: the old backlog is left alone
    stale(ids[1:2], since + 1)            # after it
    stale(ids[2:3], time.time() + 1000)   # still being written: waits SETTLE
    assert autorender.tick(now=since + 1 + autorender.SETTLE + 5) == 1
    assert jobs() == [("pc-auto", [ids[1]])]
    assert autorender.tick(now=since + 1 + autorender.SETTLE + 5) == 0  # one job at a time, never twice


def test_waits_while_the_device_is_offline(setup):
    client, ids = setup
    client.post("/api/agents/heartbeat", json=PC)
    client.put("/api/previews/auto", json={"device": "pc-auto"})
    since = autorender.get()["since"]
    with db.write_lock:
        db.conn().execute("UPDATE agents SET last_seen=0 WHERE id='pc-auto'")
        db.conn().commit()
    stale(ids[:1], since + 1)
    assert autorender.tick(now=since + 500) == 0 and jobs() == []
    client.post("/api/agents/heartbeat", json=PC)   # back: what it missed is sent
    assert autorender.tick(now=since + 500) == 1


def test_bad_device_refused_and_off_again(setup):
    client, ids = setup
    assert client.put("/api/previews/auto", json={"device": "nope"}).status_code == 404
    client.post("/api/agents/heartbeat", json=PC)
    client.put("/api/previews/auto", json={"device": "pc-auto"})
    assert client.put("/api/previews/auto", json={"device": None}).json()["device"] is None
