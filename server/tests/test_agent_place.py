# SPDX-License-Identifier: GPL-3.0-or-later
"""The PC agent keeps photos sent together in a folder named after the series (docs/edit-series.md)."""
import os
import time
from pathlib import Path

import pytest

from lpl import db, scanner, xmp

from test_pc_agent import DATA, agent_mod, base_url  # noqa: F401  (fixtures)


@pytest.fixture()
def agent(clean, base_url, agent_mod, monkeypatch):  # noqa: F811
    a = agent_mod.Agent({"id": "pc-place", "name": "Desktop", "server": base_url, "password": "", "auto_sync_seconds": 0})
    a.opened = []
    monkeypatch.setattr(a, "open_paths", a.opened.append)
    monkeypatch.setattr(agent_mod, "darktable_running", lambda: False)
    monkeypatch.setattr(agent_mod, "poke_darktable", lambda: None)
    monkeypatch.setattr(agent_mod, "darktable_version", lambda cfg: "this is darktable 5.8.0")
    yield a
    for i in (1, 2):  # the test photos as they were, for the other tests
        for v in clean.get("/api/photos/%d/versions" % i).json()["versions"]:
            if v["n"]:
                clean.delete("/api/photos/%d/xmp?version=%d" % (i, v["n"]))
        r = db.conn().execute("SELECT relpath FROM photos WHERE id=?", (i,)).fetchone()
        xmp.sidecar_path(scanner.abs_of(r["relpath"])).unlink(missing_ok=True)
    with db.write_lock:
        db.conn().execute("UPDATE photos SET edited=0, xmp_mtime=NULL WHERE id IN (1, 2)")
        db.conn().commit()


def job(ids, place=None):
    return {"id": 1, "payload": {"ids": ids, **({"place": place} if place else {})}}


def files(m, folder):
    return sorted(p.name for p in (m.WORK / folder).iterdir() if p.suffix != ".xmp")


def test_place_folder(agent_mod):  # noqa: F811
    f, w = agent_mod.place_folder, agent_mod.WORK
    assert f(None) == f([]) == f(["..", " . "]) == w
    assert f(["Grecia", "a/b", "02"]) == w / "Grecia" / "a_b" / "02"
    assert f(["CON"]) == w / "_CON"
    assert len(str(f(["x" * 80] * 12).relative_to(w))) <= agent_mod.MAX_PLACE


def edit_xmp(p, name="exposure.xmp"):
    """darktable saves an edit of this copy"""
    x = Path(str(p) + ".xmp")
    x.write_bytes((DATA / name).read_bytes())
    os.utime(x, (time.time() + edit_xmp.n, time.time() + edit_xmp.n))
    edit_xmp.n += 5


edit_xmp.n = 5
sidecar = lambda p: Path(str(p) + ".xmp").read_bytes()  # noqa: E731


def test_a_photo_of_two_series_lies_in_both(agent, agent_mod):  # noqa: F811
    W = agent_mod.WORK
    agent.edit(["1", "2"], job([1, 2], ["Lake"]))
    agent.edit(["2", "1"], job([2, 1], ["Best", "02"]))
    lake, best = files(agent_mod, "Lake"), files(agent_mod, "Best/02")
    assert len(lake) == 2 and lake == best and [p.parent for p in agent.opened[-1]] == [W / "Best" / "02"] * 2
    agent.edit(["2"], job([2], ["2026", "Trip"]))  # one photo opened again gets no new copy
    assert not (W / "2026").exists()
    one = job([2], ["Solo"])
    one["payload"]["in_series"] = True  # but one photo sent from a series does
    agent.edit(["2"], one)
    assert agent.opened[-1][0].parent == W / "Solo" and (W / "Lake" / agent.opened[-1][0].name).is_file()
    agent.edit(["2"], job([2], ["Best", "02"]))
    assert agent.opened[-1][0].parent == W / "Best" / "02"

    # an edit in the second folder reaches LPL and the first folder
    one = agent.items["1"]
    a, b = agent.places(one)
    edit_xmp(b)
    agent.sync("1")
    assert one["status"] == "synced", one
    assert agent_mod.edit_signature(sidecar(a)) == agent_mod.edit_signature(sidecar(b))
    assert b"exposure" in agent.srv._req("GET", "/api/photos/1/xmp").read()
    assert "refresh\t%s\t0" % a in agent.bridge.pending

    # darktable writing the same edit again (new time stamps only) is no edit
    agent.bridge.pending = []
    x = Path(str(a) + ".xmp")
    x.write_bytes(x.read_bytes().replace(b"<rdf:Description", b'<rdf:Description xmlns:dtq="http://darktable.sf.net/" dtq:change_timestamp="9"', 1))
    before = sidecar(b)
    agent.mirror("1")
    assert sidecar(b) == before and not agent.bridge.pending

    for i in ("1", "2"):
        agent.release(i)
    assert not agent.items and not list(W.iterdir())


def test_edits_in_both_copies_are_both_kept(agent, agent_mod):  # noqa: F811
    agent.edit(["1"], job([1]))
    agent.edit(["1", "2"], job([1, 2], ["Lake"]))
    it = agent.items["1"]
    a, b = agent.places(it)
    agent.mirror("1")
    edit_xmp(b)                                   # the older edit
    older = agent_mod.edit_signature(sidecar(b))
    x = Path(str(a) + ".xmp")
    x.write_bytes((DATA / "exposure.xmp").read_bytes().replace(b"exposure", b"sharpen"))
    os.utime(x, (time.time() + 500, time.time() + 500))
    newer = agent_mod.edit_signature(sidecar(a))
    agent.mirror("1")
    agent.mirror("1")
    for p in (a, b):
        assert agent_mod.edit_signature(sidecar(p)) == newer
        n, f = max(agent_mod.local_versions(p).items())
        assert agent_mod.edit_signature(f.read_bytes()) == older

    # one folder deleted by hand: the other copy goes on
    a.unlink()
    agent.mirror("1")
    assert agent.places(it) == [b]
    agent.forget("1", "discard")
    assert not b.exists() and not Path(str(b) + ".xmp").exists()


def test_no_copies_before_darktable_5_8(agent, agent_mod, monkeypatch):  # noqa: F811
    monkeypatch.setattr(agent_mod, "darktable_version", lambda cfg: "this is darktable 5.4.1")
    agent.edit(["1", "2"], job([1, 2], ["Lake"]))
    agent.edit(["1", "2"], job([1, 2], ["Best"]))
    assert [p.parent.name for p in agent.opened[-1]] == ["Lake", "Lake"] and "5.8" in agent.message
    monkeypatch.setattr(agent_mod, "darktable_version", lambda cfg: None)
    assert not agent.can_share()
    (agent_mod.BRIDGE / "darktable-version.txt").write_text("5.10.0")
    assert agent.can_share()


def test_an_edit_right_after_a_sync_is_sent(agent, agent_mod):  # noqa: F811
    """Fast machines: the edit taken over from another copy is as new as the last sync."""
    agent.edit(["1", "2"], job([1, 2], ["Lake"]))
    agent.edit(["1", "2"], job([1, 2], ["Best"]))
    one = agent.items["1"]
    edit_xmp(agent.places(one)[1])
    agent.mirror("1")
    x = Path(one["local_path"] + ".xmp")
    if one["synced_mtime"] > 0:
        one["synced_mtime"] = x.stat().st_mtime  # what a clock that has not moved on gives
    agent.sync("1")
    assert b"exposure" in agent.srv._req("GET", "/api/photos/1/xmp").read()


def test_the_bridge_gets_a_list_of_every_copy(agent, agent_mod):  # noqa: F811
    listed = lambda: (agent_mod.BRIDGE / "photos.txt").read_text(encoding="utf-8").splitlines()  # noqa: E731
    agent.edit(["1", "2"], job([1, 2], ["Città"]))
    agent.edit(["2", "1"], job([2, 1], ["Best"]))
    agent.watch()
    assert sorted(listed()) == sorted(str(agent_mod.WORK / d / f) for d in ("Città", "Best") for f in files(agent_mod, "Best"))
    for i in ("1", "2"):
        agent.release(i)
    agent.watch()
    assert not listed()
