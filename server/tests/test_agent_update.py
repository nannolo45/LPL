# SPDX-License-Identifier: GPL-3.0-or-later
"""The PC agent updates itself (docs/agent-self-update.md): a real agent process in a home folder of its own, with a
local web server in place of the GitHub release."""
import functools
import http.server
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[2] / "agent"
SOURCE = (AGENT / "lpl_agent.py").read_text(encoding="utf-8")


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture()
def release(tmp_path):
    d = tmp_path / "release"
    d.mkdir()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(d)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield d, "http://127.0.0.1:%d/" % srv.server_port
    srv.shutdown()


def variant(url, version, extra=""):
    s = SOURCE.replace('VERSION = "%s"' % current(), 'VERSION = "%s"' % version, 1)
    s = s.replace("https://github.com/nannolo45/LPL/releases/download/agent-latest/", url).replace("UPDATE_FIRST = 30 ", "UPDATE_FIRST = 0 ")
    return s.replace('if __name__ == "__main__":', extra + '\nif __name__ == "__main__":')


def current():
    return SOURCE.split('VERSION = "', 1)[1].split('"', 1)[0]


def publish(tmp_path, d, agent_text, lua, commit="c1"):
    src = tmp_path / ("src-" + commit)
    (src / "darktable").mkdir(parents=True)
    for f in (AGENT / "darktable").glob("*.json"):
        (src / "darktable" / f.name).write_bytes(f.read_bytes())
    (src / "lpl_agent.py").write_bytes(agent_text.replace("\n", "\r\n").encode())  # as checked out on Windows
    (src / "darktable" / "lpl_bridge.lua").write_text(lua)
    win = d / "lpl-agent-windows.zip"
    with zipfile.ZipFile(win, "w") as z:
        z.writestr("dist/lpl-agent.exe", "new console exe")
        z.writestr("dist/lpl-agentw.exe", "new window exe")
        for f in (src / "darktable").iterdir():
            z.write(f, "darktable/" + f.name)
    (src / "make-update.py").write_bytes((AGENT / "make-update.py").read_bytes())
    return load(src / "make-update.py", "make_update_" + commit).main(commit, str(win), d)


class Pc:
    """A Linux PC with the agent installed and running, and the bridge script in darktable's config folder."""

    def __init__(self, home, text):
        self.data = home / "data" / "lightphotolibrary"
        self.agent = self.data / "agent"
        self.lua = home / "config" / "darktable" / "lua" / "lightphotolibrary" / "lpl_bridge.lua"
        (self.agent / "darktable").mkdir(parents=True)
        self.lua.parent.mkdir(parents=True)
        (home / "config" / "lightphotolibrary").mkdir(parents=True)
        (home / "config" / "lightphotolibrary" / "agent.json").write_text(json.dumps(
            {"server": "http://127.0.0.1:9", "local_library": False, "poll_seconds": 0.2}))
        (self.agent / "lpl_agent.py").write_text(text)
        for f in (AGENT / "darktable").glob("*.json"):
            (self.agent / "darktable" / f.name).write_bytes(f.read_bytes())
        for p in (self.lua, self.agent / "darktable" / "lpl_bridge.lua"):
            p.write_text("-- old bridge\n")
        env = dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(home / "data"), XDG_CONFIG_HOME=str(home / "config"),
                   no_proxy="127.0.0.1")
        self.p = subprocess.Popen([sys.executable, str(self.agent / "lpl_agent.py")], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def update(self):
        try:
            return json.loads((self.data / "update.json").read_text())
        except (OSError, ValueError):
            return {}

    def wait(self, cond, what, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            if cond():
                return
            time.sleep(0.1)
        log = self.data / "agent.log"
        pytest.fail("%s\n%s\n%s" % (what, self.update(), log.read_text() if log.is_file() else "no log"))


@pytest.fixture()
def pc(tmp_path):
    made = []

    def make(text):
        made.append(Pc(tmp_path / "home", text))
        return made[-1]
    yield make
    for x in made:
        x.p.kill()
        x.p.wait()


linux = pytest.mark.skipif(sys.platform != "linux", reason="Linux only")


@linux
def test_updates_itself_and_the_darktable_script(tmp_path, release, pc):
    d, url = release
    publish(tmp_path, d, variant(url, "99.1.0"), "-- new bridge\n")
    c = pc(variant(url, "0.4.0"))
    c.wait(lambda: c.update().get("last"), "no update")
    last = c.update()["last"]
    assert (last["from"], last["to"]) == ("0.4.0", "99.1.0")
    assert c.p.poll() is None  # still the same process: systemd saw nothing
    assert c.lua.read_text() == "-- new bridge\n"
    assert 'VERSION = "99.1.0"' in (c.agent / "lpl_agent.py").read_text()
    assert not (c.data / "update").exists()


@linux
def test_only_the_darktable_script_changed(tmp_path, release, pc):
    d, url = release
    text = variant(url, "0.4.0")
    publish(tmp_path, d, text, "-- newer bridge\n")
    c = pc(text)
    c.wait(lambda: c.lua.read_text() == "-- newer bridge\n" and c.update().get("last"), "script not updated")


@linux
def test_a_version_that_crashes_is_undone(tmp_path, release, pc):
    d, url = release
    bad = variant(url, "99.1.0", "def recover(self):\n    raise RuntimeError('boom')\nAgent.recover = recover\n")
    publish(tmp_path, d, bad, "-- bad bridge\n")
    c = pc(variant(url, "0.4.0"))
    c.wait(lambda: c.update().get("bad") == ["c1"] and 'VERSION = "0.4.0"' in (c.agent / "lpl_agent.py").read_text()
           and c.lua.read_text() == "-- old bridge\n", "not undone")
    assert "boom" in c.update()["error"] and c.p.poll() is None
    time.sleep(2)  # the build is out there still, and is left alone
    assert c.update().get("bad") == ["c1"] and "trial" not in c.update() and c.p.poll() is None


@linux
def test_a_version_that_does_not_start_is_not_put_in(tmp_path, release, pc):
    d, url = release
    publish(tmp_path, d, variant(url, "99.1.0") .replace("import argparse\n", "import argparse\nimport no_such_module\n", 1), "-- bad\n")
    c = pc(variant(url, "0.4.0"))
    c.wait(lambda: c.update().get("bad") == ["c1"], "not rejected")
    assert "no_such_module" in c.update()["error"] and c.lua.read_text() == "-- old bridge\n"


@pytest.fixture()
def mod(tmp_path, monkeypatch, release):
    m = load(AGENT / "lpl_agent.py", "lpl_agent_update")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(m, "UPDATE_URL", release[1])
    for k, v in {"UPDATE_FILE": "update.json", "UPDATE_DIR": "update", "INSTALL_DIR": "agent"}.items():
        monkeypatch.setattr(m, k, tmp_path / v)
    (tmp_path / "agent" / "darktable").mkdir(parents=True)
    return m


def test_windows_exe(tmp_path, release, mod, monkeypatch):
    """The .exe build: both programs and the darktable files come out of the Windows zip, and go back on an undo."""
    m = publish(tmp_path, release[0], variant(release[1], "99.1.0"), "-- new\n")
    monkeypatch.setattr(mod, "FROZEN", True)
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw["env"])) or subprocess.CompletedProcess(cmd, 0, "99.1.0\r\n", ""))
    inst = mod.INSTALL_DIR
    for n in ("lpl-agent.exe", "lpl-agentw.exe", "darktable/lpl_bridge.lua"):
        (inst / n).write_text("old")
    assert mod.update_wanted(m) == "agent"
    names = mod.stage_update(m, "agent")
    assert calls[0][0][-1] == "--version" and calls[0][1]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    mod.install_update(m, names)
    assert (inst / "lpl-agentw.exe").read_text() == "new window exe" and not (inst / "lpl_agent.py").exists()
    assert (inst / "darktable" / "lpl_bridge.lua").read_text() == "-- new\n"
    assert mod.undo_update("test")
    assert [(inst / n).read_text() for n in ("lpl-agent.exe", "lpl-agentw.exe", "darktable/lpl_bridge.lua")] == ["old"] * 3


def test_wrong_download_is_refused_and_older_versions_ignored(tmp_path, release, mod):
    m = publish(tmp_path, release[0], variant(release[1], "99.1.0"), "-- new\n")
    assert mod.update_wanted(dict(m, version="0.0.1")) == ""
    m["files_zip"]["sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="checksum"):
        mod.stage_update(m, "agent")
    assert not mod.installed_agent()  # this checkout never updates itself
