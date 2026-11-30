# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-device tokens (R7, docs/device-tokens-upload-id.md): pair, use, revoke, wrong agent, no password, shared password
still works, the token list needs the password or the web login."""
import logging

import pytest

from lpl import api, db, tokens
from lpl.config import config

PW = "s3cret-test"
H = {"x-lpl-token": PW}


@pytest.fixture()
def pw(client, monkeypatch):
    monkeypatch.setattr(config, "password", PW)
    monkeypatch.setattr(tokens, "_last_write", {})
    client.cookies.clear()
    with db.write_lock:
        db.conn().execute("DELETE FROM device_tokens")
        db.conn().execute("DELETE FROM agents")
        db.conn().commit()
    yield client
    client.cookies.clear()


def pair(c, agent="phone-1", name="Pixel", headers=H):
    return c.post("/api/agents/pair", json={"agent": agent, "name": name}, headers=headers)


def beat(c, tok, aid="phone-1"):
    return c.post("/api/agents/heartbeat", json={"id": aid, "name": "Pixel", "os": "android", "caps": ["exports"]},
                  headers={"x-lpl-token": tok})


def test_pair_and_use(pw, caplog):
    caplog.set_level(logging.INFO)
    r = pair(pw)
    assert r.status_code == 200, r.text
    tok, tid = r.json()["token"], r.json()["token_id"]
    assert len(tok) >= 43 and isinstance(tid, int)
    row = db.conn().execute("SELECT * FROM device_tokens WHERE id=?", (tid,)).fetchone()
    assert row["hash"] == tokens.digest(tok) and tok not in tuple(str(v) for v in row)  # only the hash is kept
    assert tok not in caplog.text and ("token %d" % tid) in caplog.text  # the log names the id, never the token
    b = beat(pw, tok)
    assert b.status_code == 200 and "device_tokens" in b.json()["server_caps"]
    k = pw.get("/api/auth/token", headers={"x-lpl-token": tok}).json()
    assert (k["ok"], k["kind"], k["token_id"]) == (True, "device", tid)
    assert pw.get("/api/photos/1/exports", headers={"x-lpl-token": tok}).status_code in (200, 404)
    assert db.conn().execute("SELECT last_used FROM device_tokens WHERE id=?", (tid,)).fetchone()[0]


def test_last_used_written_at_most_once_a_minute(pw, monkeypatch):
    tok = pair(pw).json()["token"]
    beat(pw, tok)
    first = db.conn().execute("SELECT last_used FROM device_tokens").fetchone()[0]
    beat(pw, tok)
    assert db.conn().execute("SELECT last_used FROM device_tokens").fetchone()[0] == first
    monkeypatch.setattr(tokens, "LAST_USED_EVERY", 0.0)
    beat(pw, tok)
    assert db.conn().execute("SELECT last_used FROM device_tokens").fetchone()[0] > first


def test_revoke(pw):
    j = pair(pw).json()
    assert beat(pw, j["token"]).status_code == 200
    assert pw.delete("/api/agents/tokens/%d" % j["token_id"], headers=H).json() == {"ok": True}
    assert beat(pw, j["token"]).status_code == 401
    assert pw.get("/api/auth/token", headers={"x-lpl-token": j["token"]}).status_code == 401
    ag = [a for a in pw.get("/api/agents", headers=H).json()["agents"] if a["id"] == "phone-1"][0]
    assert ag["access"]["kind"] == "revoked" and ag["access"]["refused"]
    assert pw.delete("/api/agents/tokens/99999", headers=H).status_code == 404


def test_pair_again_revokes_older(pw):
    a = pair(pw).json()
    b = pair(pw).json()
    assert beat(pw, a["token"]).status_code == 401
    assert beat(pw, b["token"]).status_code == 200
    other = pair(pw, agent="phone-2").json()  # another device keeps its own
    assert beat(pw, other["token"], aid="phone-2").status_code == 200
    assert beat(pw, b["token"]).status_code == 200


def test_wrong_agent_403(pw):
    tok = pair(pw).json()["token"]
    assert beat(pw, tok, aid="someone-else").status_code == 403
    r = pw.post("/api/photos/1/exports", params={"agent": "someone-else", "name": "x.jpg"}, content=b"\xff\xd8\xff",
                headers={"x-lpl-token": tok})
    assert r.status_code == 403


def test_no_password(client, monkeypatch):
    monkeypatch.setattr(config, "password", "")
    r = client.post("/api/agents/pair", json={"agent": "x"})
    assert r.status_code == 400 and r.json() == {"error": "no_password"}
    assert client.get("/api/auth/token").json() == {"required": False, "ok": True}


def test_shared_password_still_works(pw):
    pair(pw)
    assert beat(pw, PW).status_code == 200
    assert pw.get("/api/auth/token", headers=H).json()["kind"] == "password"
    assert beat(pw, "nonsense").status_code == 401


def test_list_and_revoke_need_login(pw):
    j = pair(pw).json()
    dev = {"x-lpl-token": j["token"]}
    assert pw.get("/api/agents/tokens", headers=dev).status_code == 403
    assert pw.delete("/api/agents/tokens/%d" % j["token_id"], headers=dev).status_code == 403
    assert pair(pw, headers=dev).status_code == 403  # a device key cannot pair (needs the password or the web login)
    assert pw.get("/api/agents/tokens").status_code == 401
    lst = pw.get("/api/agents/tokens", headers=H).json()["tokens"]
    assert [(t["id"], t["agent"], t["name"]) for t in lst] == [(j["token_id"], "phone-1", "Pixel")]
    assert "hash" not in lst[0] and "token" not in lst[0]
    assert pw.post("/api/login", json={"password": PW}).status_code == 200  # web login cookie
    assert pw.get("/api/agents/tokens").status_code == 200
    assert pair(pw, agent="phone-3", headers={}).status_code == 200


def test_devices_page_access(pw):
    beat(pw, PW, aid="pc-1")
    j = pair(pw).json()
    beat(pw, j["token"])
    ags = {a["id"]: a["access"] for a in pw.get("/api/agents", headers=H).json()["agents"]}
    assert ags["pc-1"] == {"kind": "password"}
    assert ags["phone-1"]["kind"] == "device" and ags["phone-1"]["token_id"] == j["token_id"] and ags["phone-1"]["since"]


def test_pair_needs_agent(pw):
    assert pw.post("/api/agents/pair", json={"name": "x"}, headers=H).status_code == 400
