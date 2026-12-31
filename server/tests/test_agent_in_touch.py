# SPDX-License-Identifier: GPL-3.0-or-later
"""The PC agent is in touch with LPL only while darktable is open (docs/only-with-darktable.md)."""
import importlib.util
import threading
import time
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[2] / "agent" / "lpl_agent.py"


@pytest.fixture()
def pc(tmp_path, monkeypatch):
    for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(k, str(tmp_path / k))
    spec = importlib.util.spec_from_file_location("lpl_agent_touch", AGENT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    dt = {"open": False, "bridge": False}
    monkeypatch.setattr(m, "darktable_running", lambda: dt["open"])
    monkeypatch.setattr(m, "bridge_alive", lambda: dt["bridge"])
    monkeypatch.setattr(m, "render_unavailable", lambda cfg: "no darktable-cli here")
    monkeypatch.setattr(m.Agent, "CLOSE_WAIT", 0.5)
    monkeypatch.setattr(m.Agent, "OPEN_WAIT", 1.0)

    def make(**cfg):
        a = m.Agent(dict(m.load_config(), poll_seconds=0.05, local_library=False, **cfg))
        a.beats = []
        monkeypatch.setattr(a.srv, "json", lambda method, path, body=None, timeout=30: (a.beats.append(time.time()), {"jobs": []})[1])
        return a
    return m, dt, make


@pytest.fixture()
def running():
    going = []

    def go(a):
        t = threading.Thread(target=a.run, daemon=True)
        t.start()
        going.append((a, t))
    yield go
    for a, t in going:
        a.quit.set()
        t.join(5)
        assert not t.is_alive()


def quiet(a, secs=0.4):
    n = len(a.beats)
    time.sleep(secs)
    return len(a.beats) == n


def until(cond, secs=4):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_quiet_until_darktable_opens_and_after_it_closes(pc, running):
    m, dt, make = pc
    a = make()
    running(a)
    assert quiet(a) and not a.beats
    dt.update(open=True)
    assert quiet(a, 0.3)                 # the bridge is not up yet: photos are not handed to a darktable that starts
    dt.update(bridge=True)
    assert until(lambda: len(a.beats) > 3)
    dt.update(open=False, bridge=False)
    assert not quiet(a, 0.3)             # a moment longer, for the last edits
    time.sleep(0.6)
    assert quiet(a)


def test_a_darktable_without_the_bridge_counts_too(pc, running):
    m, dt, make = pc
    a = make()
    running(a)
    dt.update(open=True)
    assert until(lambda: a.beats)


def test_unfinished_work_keeps_it_in_touch(pc):
    m, dt, make = pc
    a = make()
    dt.update(open=True, bridge=True)
    assert a.in_touch()
    dt.update(open=False, bridge=False)
    for start, end in ((lambda: a.items.update({"1": {"status": "dirty"}}), lambda: a.items.clear()),
                       (lambda: a.batches.update({5: {}}), lambda: a.batches.clear()),
                       (lambda: a.shared.data.update(job={"id": 1}), lambda: a.shared.data.update(job=None))):
        start()
        a.dt_closed = time.time() - 60
        assert a.in_touch()
        end()
    a.cfg["auto_sync_seconds"] = 0       # edits are sent by hand: they don't keep the PC online for ever
    a.items["1"] = {"status": "dirty"}
    assert not a.in_touch()


def test_hosting_or_switched_off_is_always_in_touch(pc):
    m, dt, make = pc
    assert make(only_with_darktable=False).in_touch()
    a = make()
    a.cfg["host"] = True
    assert a.in_touch()
