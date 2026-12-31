# SPDX-License-Identifier: GPL-3.0-or-later
"""The PC agent keeps photos sent together in a folder named after the series (docs/edit-series.md)."""
from pathlib import Path

import pytest

from test_pc_agent import agent_mod, base_url  # noqa: F401  (fixtures)


@pytest.fixture()
def agent(clean, base_url, agent_mod, monkeypatch):  # noqa: F811
    a = agent_mod.Agent({"id": "pc-place", "name": "Desktop", "server": base_url, "password": "", "auto_sync_seconds": 0})
    a.opened = []
    monkeypatch.setattr(a, "open_paths", a.opened.append)
    monkeypatch.setattr(agent_mod, "darktable_running", lambda: False)
    monkeypatch.setattr(agent_mod, "poke_darktable", lambda: None)
    return a


def job(ids, place=None):
    return {"id": 1, "payload": {"ids": ids, **({"place": place} if place else {})}}


def files(m):
    return sorted(str(p.relative_to(m.WORK)) for p in m.WORK.rglob("*") if p.is_file() and p.suffix != ".xmp")


def test_place_folder(agent_mod):  # noqa: F811
    f, w = agent_mod.place_folder, agent_mod.WORK
    assert f(None) == f([]) == f(["..", " . "]) == w
    assert f(["Grecia", "a/b", "02"]) == w / "Grecia" / "a_b" / "02"
    assert f(["CON"]) == w / "_CON"
    assert len(str(f(["x" * 80] * 12).relative_to(w))) <= agent_mod.MAX_PLACE


def test_series_lies_in_one_folder(agent, agent_mod):  # noqa: F811
    agent.edit(["1"], job([1]))
    assert "/" not in files(agent_mod)[0]
    agent.edit(["1", "2"], job([1, 2], ["Lake walk"]))  # darktable closed: the agent moves the one that was here
    assert len(files(agent_mod)) == 2 and all(f.startswith("Lake walk/") for f in files(agent_mod))
    assert all(p.is_file() and Path(str(p) + ".xmp").is_file() for p in agent.opened[-1])
    agent.edit(["2"], job([2], ["2026", "Trip"]))  # one photo opened again stays in its series
    assert agent.opened[-1][0].parent.name == "Lake walk"
    for i in ("1", "2"):
        agent.release(i)
    assert not agent.items and not list(agent_mod.WORK.iterdir())


def test_running_darktable_moves_it(agent, agent_mod, monkeypatch):  # noqa: F811
    agent.edit(["1"], job([1]))
    old = Path(agent.items["1"]["local_path"])
    monkeypatch.setattr(agent_mod, "darktable_running", lambda: True)
    monkeypatch.setattr(agent_mod, "bridge_alive", lambda: False)
    agent.edit(["1", "2"], job([1, 2], ["S"]))
    assert agent.opened[-1][0] == old and old.is_file()  # no bridge: it stays
    monkeypatch.setattr(agent_mod, "bridge_alive", lambda: True)
    agent.edit(["1", "2"], job([1, 2], ["S"]))
    new = agent_mod.WORK / "S" / old.name
    assert "move\t%s\t%s" % (old, new) in agent.bridge.pending and agent.opened[-1][0] == new
    agent.watch()
    assert agent.items["1"]["local_path"] == str(old)  # not moved yet
    old.rename(new)  # darktable moves the photo, then its XMP
    Path(str(old) + ".xmp").rename(str(new) + ".xmp")
    agent.watch()
    assert agent.items["1"]["local_path"] == str(new) and "move_to" not in agent.items["1"]
