# SPDX-License-Identifier: GPL-3.0-or-later
"""The PC agent and per-device keys (R7): with a password and a server that can give keys it pairs, keeps the key and
deletes the password from its config; a revoked key stops a service with a clear message, or asks for the password in
a terminal and pairs again. The key is never logged."""
import json
import logging

import pytest

from lpl import db, tokens
from lpl.config import config
from test_pc_agent import agent_mod, base_url  # noqa: F401  (fixtures)

PW = "s3cret-agent"


@pytest.fixture()
def setup(client, base_url, agent_mod, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "password", PW)
    monkeypatch.setattr(tokens, "_last_write", {})
    with db.write_lock:
        db.conn().execute("DELETE FROM device_tokens")
        db.conn().commit()
    cfgfile = tmp_path / "agent.json"
    monkeypatch.setattr(agent_mod, "config_path", lambda: cfgfile)
    cfg = {"id": "pc-key-test", "name": "Desktop", "server": base_url, "password": PW, "auto_sync_seconds": 0}
    agent_mod.save_config(cfg)
    return agent_mod, cfg, cfgfile


def test_pairs_and_forgets_the_password(setup, caplog):
    m, cfg, cfgfile = setup
    caplog.set_level(logging.INFO)
    a = m.Agent(dict(cfg))
    a.run(once=True)
    saved = json.loads(cfgfile.read_text())
    assert saved.get("token") and "password" not in saved and saved["token_id"]
    assert a.srv.headers == {"x-lpl-token": saved["token"]}
    assert saved["token"] not in caplog.text and "token %s" % saved["token_id"] in caplog.text
    row = db.conn().execute("SELECT agent, name, revoked FROM device_tokens WHERE id=?", (saved["token_id"],)).fetchone()
    assert tuple(row) == ("pc-key-test", "Desktop", None)
    # the next start uses the key; nothing pairs again
    b = m.Agent(m.load_config())
    b.run(once=True)
    assert db.conn().execute("SELECT COUNT(*) FROM device_tokens").fetchone()[0] == 1
    assert db.conn().execute("SELECT last_used FROM device_tokens").fetchone()[0]


def test_older_server_keeps_the_password(setup):
    m, cfg, cfgfile = setup
    a = m.Agent(dict(cfg))
    a.server_caps = ["exports"]  # as a server before R7 answers
    assert a.pair_if_due() is False
    assert json.loads(cfgfile.read_text())["password"] == PW


def test_revoked_key_stops_the_service(setup, monkeypatch):
    m, cfg, cfgfile = setup
    a = m.Agent(dict(cfg))
    a.run(once=True)
    tid = json.loads(cfgfile.read_text())["token_id"]
    with db.write_lock:
        db.conn().execute("UPDATE device_tokens SET revoked=1 WHERE id=?", (tid,))
        db.conn().commit()
    monkeypatch.setattr(m.sys, "stdin", None)  # a service: no terminal
    b = m.Agent(m.load_config())
    b.run(once=True)
    assert b.quit.is_set() and "revoked" in b.message and "--setup" in b.message
    assert "token" not in json.loads(cfgfile.read_text())
    assert db.conn().execute("SELECT refused FROM device_tokens WHERE id=?", (tid,)).fetchone()[0]  # the Devices page says so


def test_revoked_key_in_a_terminal_asks_and_pairs_again(setup, monkeypatch):
    m, cfg, cfgfile = setup
    a = m.Agent(dict(cfg))
    a.run(once=True)
    old = json.loads(cfgfile.read_text())["token_id"]
    with db.write_lock:
        db.conn().execute("UPDATE device_tokens SET revoked=1 WHERE id=?", (old,))
        db.conn().commit()

    class Tty:
        def isatty(self):
            return True
    monkeypatch.setattr(m.sys, "stdin", Tty())
    import getpass
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": PW)
    b = m.Agent(m.load_config())
    b.run(once=True)
    saved = json.loads(cfgfile.read_text())
    assert not b.quit.is_set() and saved["token_id"] != old and "password" not in saved
