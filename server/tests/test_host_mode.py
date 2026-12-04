# SPDX-License-Identifier: GPL-3.0-or-later
"""Host mode (docs/host-from-pc.md): a PC hosts its own folders for its other devices.

Runs a real host-mode server in a subprocess (the session's server in conftest is in NAS mode): two photo folders,
a password, the hosting PC's agent id, and a stand-in darktable that writes down how it was started."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures" / "xmp"
PW = "test-host-pw"


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _env(tmp: Path, **kw) -> dict:
    env = dict(os.environ)
    env.update(LPL_MODE="host", DATA_DIR=str(tmp / "data"), PHOTO_ROOT=str(tmp / "data"), WEB_DIR=str(tmp / "no-web"),
               SCAN_INTERVAL="0", PREVIEW_WORKERS="1", LPL_NO_SCAN="0", LPL_LOW_PRIORITY="1", LOG_LEVEL="WARNING")
    env.update(kw)
    return env


def test_check_bind():
    sys.path.insert(0, str(SERVER))
    from lpl.hosting import check_bind
    with pytest.raises(SystemExit):
        check_bind("0.0.0.0", "")
    with pytest.raises(SystemExit):
        check_bind("192.168.1.5", "  ")
    check_bind("127.0.0.1", "")
    check_bind("::1", "")
    check_bind("0.0.0.0", "pw")


def test_network_bind_refused_without_password(tmp_path):
    env = _env(tmp_path, HOST="0.0.0.0", PORT=str(_free_port()), LPL_PASSWORD="")
    r = subprocess.run([sys.executable, "-m", "lpl.main"], cwd=SERVER, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0
    assert "password is required" in r.stderr


@pytest.fixture(scope="module")
def host(tmp_path_factory):
    from PIL import Image
    tmp = tmp_path_factory.mktemp("host")
    for folder, names in (("Pictures/2025-03-01 Park", ["A1.jpg", "A2.jpg"]), ("Camera/Trip", ["B1.jpg"])):
        d = tmp / folder
        d.mkdir(parents=True)
        for n in names:
            Image.new("RGB", (64, 48), (120, 80, 40)).save(d / n, quality=90)
    fake = tmp / "fake-darktable"
    fake.write_text("#!/bin/sh\necho \"$@\" >> %s\n" % (tmp / "darktable-calls.txt"))
    fake.chmod(0o755)
    port = _free_port()
    env = _env(tmp, HOST="127.0.0.1", PORT=str(port), LPL_PASSWORD=PW, LPL_HOST_AGENT="host-pc",
               LPL_ROOTS=os.pathsep.join([str(tmp / "Pictures"), str(tmp / "Camera")]), LPL_DARKTABLE=str(fake),
               LPL_DT_LIBRARY="default", LPL_BRIDGE_DIR=str(tmp / "bridge"))
    proc = subprocess.Popen([sys.executable, "-m", "lpl.main"], cwd=SERVER, env=env,
                            stdout=subprocess.DEVNULL, stderr=open(tmp / "server.log", "w"))
    base = "http://127.0.0.1:%d" % port

    def call(method, path, body=None, headers=None, raw=False):
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
        h = {"x-lpl-token": PW, "content-type": "application/json", **(headers or {})}
        req = urllib.request.Request(base + path, data=data, method=method, headers=h)
        with urllib.request.urlopen(req, timeout=10) as r:
            b = r.read()
            return b if raw else json.loads(b or b"null")

    for _ in range(100):
        try:
            if call("GET", "/api/status")["photos"] == 3:
                break
        except Exception:
            pass
        time.sleep(0.2)
    else:
        proc.kill()
        raise AssertionError("host server did not come up: %s" % (tmp / "server.log").read_text()[-2000:])
    yield {"call": call, "tmp": tmp, "base": base}
    proc.kill()


def _ids(call):
    rows = call("POST", "/api/photos/query", {"filters": {}, "sort": [{"field": "filename", "dir": "asc"}], "limit": 50})
    rows = rows.get("photos") or rows.get("items") or rows
    return {r["filename"]: r["id"] for r in rows}


def test_needs_password(host):
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(host["base"] + "/api/status", timeout=5)
    assert e.value.code == 401


def test_status_and_folders(host):
    call = host["call"]
    st = call("GET", "/api/status")
    assert st["mode"] == "host" and st["host_agent"] == "host-pc"
    folders = call("GET", "/api/library/folders")["folders"]
    assert sorted(f["name"] for f in folders) == ["Camera", "Pictures"]
    info = call("GET", "/api/host")
    assert info["hosting"] and info["bind"] == "127.0.0.1" and info["password"] and info["on_this_pc"]


def test_folder_settings_only_on_the_pc_itself(host):
    call = host["call"]
    for path, body in (("/api/library/folders", None), ("/api/fs/list", None)):
        with pytest.raises(urllib.error.HTTPError) as e:
            call("GET", path, headers={"X-Forwarded-For": "100.101.102.103"})
        assert e.value.code == 403
    with pytest.raises(urllib.error.HTTPError) as e:
        call("POST", "/api/library/folders", {"path": str(host["tmp"])}, headers={"Tailscale-User-Login": "x"})
    assert e.value.code == 403


def test_phone_agent_protocol(host):
    """The darktable phone app against a hosted library: job, checkout, original, XMP post written next to the
    original on the PC."""
    call, tmp = host["call"], host["tmp"]
    pid = _ids(call)["B1.jpg"]
    call("POST", "/api/agents/heartbeat", {"id": "phone-1", "name": "Phone", "os": "android", "state": {}})
    j = call("POST", "/api/jobs", {"kind": "edit", "agent_id": "phone-1", "payload": {"ids": [pid]}})
    assert j["id"] > 0
    hb = call("POST", "/api/agents/heartbeat", {"id": "phone-1", "name": "Phone", "os": "android", "state": {}})
    assert [x["id"] for x in hb["jobs"]] == [j["id"]]
    co = call("GET", "/api/photos/%d/checkout" % pid)
    assert co["relpath"] == "Camera/Trip/B1.jpg"
    orig = call("GET", "/api/photos/%d/original" % pid, raw=True)
    assert orig == (tmp / "Camera/Trip/B1.jpg").read_bytes()
    r = call("POST", "/api/photos/%d/xmp?agent=phone-1&checkout_ts=%f" % (pid, co["server_time"]),
             (FIX / "exposure.xmp").read_bytes(), headers={"content-type": "application/rdf+xml"}, raw=True)
    assert b"darktable:history" in r
    assert (tmp / "Camera/Trip/B1.jpg.xmp").is_file()  # in place, next to the original on the PC
    ev = call("GET", "/api/photos/%d/edits" % pid)
    ev = ev.get("edits") if isinstance(ev, dict) else ev
    assert ev[0]["agent_id"] == "phone-1"


def test_host_pc_edits_in_place(host):
    """An edit sent to the hosting PC opens the original in darktable (its own library), no job, no copy."""
    call, tmp = host["call"], host["tmp"]
    pid = _ids(call)["A1.jpg"]
    call("POST", "/api/agents/heartbeat", {"id": "host-pc", "name": "Desktop", "os": "windows", "state": {}})
    j = call("POST", "/api/jobs", {"kind": "edit", "agent_id": "host-pc", "payload": {"ids": [pid]}})
    assert j["id"] == 0 and j["agent_id"] == "host-pc"
    calls = tmp / "darktable-calls.txt"
    for _ in range(50):
        if calls.is_file():
            break
        time.sleep(0.1)
    line = calls.read_text().strip().splitlines()[-1]
    assert line.endswith(str(tmp / "Pictures/2025-03-01 Park/A1.jpg")) and "--library" not in line
    hb = call("POST", "/api/agents/heartbeat", {"id": "host-pc", "name": "Desktop", "os": "windows", "state": {}})
    assert hb["jobs"] == []


def test_unaddressed_job_not_copied_to_host(host):
    """Two PCs online: the job stays unaddressed. Taken by the hosting PC it is done in place, never handed out."""
    call = host["call"]
    pid = _ids(call)["A2.jpg"]
    for aid in ("host-pc", "laptop"):
        call("POST", "/api/agents/heartbeat", {"id": aid, "name": aid, "os": "windows", "state": {}})
    j = call("POST", "/api/jobs", {"kind": "edit", "payload": {"ids": [pid]}})
    assert j["id"] > 0 and j["agent_id"] is None
    hb = call("POST", "/api/agents/heartbeat", {"id": "host-pc", "name": "host-pc", "os": "windows", "state": {}})
    assert hb["jobs"] == []
    hb = call("POST", "/api/agents/heartbeat", {"id": "laptop", "name": "laptop", "os": "windows", "state": {}})
    assert hb["jobs"] == []  # already done by the host
    # a job addressed to the laptop is handed out as on a NAS
    j = call("POST", "/api/jobs", {"kind": "edit", "agent_id": "laptop", "payload": {"ids": [pid]}})
    hb = call("POST", "/api/agents/heartbeat", {"id": "laptop", "name": "laptop", "os": "windows", "state": {}})
    assert [x["id"] for x in hb["jobs"]] == [j["id"]]


def test_darktable_edit_on_host_recorded_as_that_pc(host):
    call, tmp = host["call"], host["tmp"]
    pid = _ids(call)["A2.jpg"]
    sc = tmp / "Pictures/2025-03-01 Park/A2.jpg.xmp"
    sc.write_bytes((FIX / "nop.xmp").read_bytes())
    call("POST", "/api/scan", {})
    time.sleep(1.5)
    sc.write_bytes((FIX / "exposure.xmp").read_bytes())
    t = time.time() + 2
    os.utime(sc, (t, t))
    for _ in range(40):
        call("POST", "/api/scan", {})
        time.sleep(0.5)
        ev = call("GET", "/api/photos/%d/edits" % pid)
        ev = ev.get("edits") if isinstance(ev, dict) else ev
        if ev:
            break
    assert ev and ev[0]["source"] == "agent" and ev[0]["agent_id"] == "host-pc"


# ---------------------------------------------------------------- the PC agent's side
def _agent(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("lpl_agent_host_test", SERVER.parent / "agent" / "lpl_agent.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "config_path", lambda: tmp_path / "agent.json")
    return m


def test_agent_never_hosts_without_password(tmp_path, monkeypatch):
    m = _agent(tmp_path, monkeypatch)
    before = os.environ.get("LPL_MODE")
    cfg = {"id": "x", "host": True, "host_password": " ", "host_port": 8080, "host_folders": [str(tmp_path)]}
    assert m.start_host_library(cfg) is False
    assert "password is required" in m.HOST["error"]
    assert os.environ.get("LPL_MODE") == before  # nothing was started or configured
    assert m.start_host_library({"id": "x", "host": False}) is False


def test_agent_talks_to_its_own_hosted_library(tmp_path, monkeypatch):
    m = _agent(tmp_path, monkeypatch)
    cfg = {"id": "x", "server": "http://nas:8080", "password": "old", "token": "nas-key", "token_id": 3,
           "host": True, "host_port": 8123, "host_password": "pw"}
    m.apply_host(cfg)
    assert cfg["server"] == "http://127.0.0.1:8123" and cfg["password"] == "pw"
    assert "token" not in cfg and "token_id" not in cfg  # the NAS's key would be refused by the host
    assert json.loads((tmp_path / "agent.json").read_text())["server"] == "http://127.0.0.1:8123"
    cfg.update(token="host-key", token_id=1)
    cfg.pop("password")  # paired: the agent keeps its key, the password is gone from its config
    m.apply_host(cfg)
    assert cfg["token"] == "host-key" and "password" not in cfg  # kept across restarts
    cfg2 = {"id": "x", "server": "http://nas:8080", "host": False}
    m.apply_host(cfg2)
    assert cfg2["server"] == "http://nas:8080"


def test_addresses_and_qr():
    sys.path.insert(0, str(SERVER))
    from lpl import hosting
    svg = hosting.qr_svg("http://192.0.2.4:8080")
    assert svg is None or svg.startswith("<svg")  # None only where segno is not installed
    for a in hosting.addresses(8080):
        assert a["kind"] in ("lan", "tailscale") and a["url"].endswith(":8080")
        assert "127.0.0.1" not in a["url"]
