# SPDX-License-Identifier: GPL-3.0-or-later
"""Updating LPL from the app (lpl/selfupdate.py, lpl/dockerself.py; docs/self-update.md), against a fake Docker API
on a unix socket. The swap itself was also tried against a real Docker daemon (see the docs)."""
import json
import os
import socketserver
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest

from lpl import db, dockerself, selfupdate

OLD = "sha256:" + "1" * 64
NEW = "sha256:" + "2" * 64
CID = "c" * 64
REF = "ghcr.io/nannolo45/lpl:latest"


class FakeDocker:
    def __init__(self):
        self.remote = "sha256:" + "d" * 64
        self.tag_points_to = OLD
        self.created = []
        self.started = []
        self.slow_pull = False
        self.pull_closed = threading.Event()
        self.container = {
            "Id": CID, "Name": "/lightphotolibrary", "Image": OLD,
            "Config": {"Image": REF, "User": "1000:10", "Hostname": CID[:12],
                       "Env": ["TZ=Europe/Berlin", "LPL_PASSWORD=x", "PATH=/usr/bin", "LPL_GIT_SHA=old"],
                       "Cmd": ["python", "-m", "lpl.main"], "Labels": {"com.docker.compose.project": "lpl", "org.opencontainers.image.revision": "aaaaaaa"}},
            "HostConfig": {"Binds": ["/volume1/Photos:/photos", "/volume1/docker/lpl/data:/data", "/var/run/docker.sock:/var/run/docker.sock"],
                           "GroupAdd": ["999"], "RestartPolicy": {"Name": "unless-stopped"}, "NetworkMode": "lpl_default",
                           "PortBindings": {"8080/tcp": [{"HostPort": "8080"}]}},
            "NetworkSettings": {"Networks": {"lpl_default": {"Aliases": ["lightphotolibrary", CID[:12]]}, "other": {}}},
            "Mounts": [{"Type": "bind", "Destination": "/data"}, {"Type": "volume", "Name": "anon1", "Destination": "/cache", "RW": True}],
        }
        self.images = {
            OLD: {"Id": OLD, "RepoDigests": ["ghcr.io/nannolo45/lpl@sha256:" + "e" * 64],
                  "Config": {"Env": ["PATH=/usr/bin", "LPL_GIT_SHA=old"], "Cmd": ["python", "-m", "lpl.main"],
                             "Labels": {"org.opencontainers.image.revision": "aaaaaaa"}}},
            NEW: {"Id": NEW, "RepoDigests": ["ghcr.io/nannolo45/lpl@" + self.remote],
                  "Config": {"Labels": {"org.opencontainers.image.revision": "bbbbbbbcccc", "org.opencontainers.image.created": "2026-12-21T10:00:00Z"}}},
        }

    def handle(self, h: BaseHTTPRequestHandler):
        p = h.path
        def send(code, obj=None):
            b = b"" if obj is None else json.dumps(obj).encode()
            h.send_response(code)
            h.send_header("Content-Type", "application/json")
            h.send_header("Content-Length", str(len(b)))
            h.end_headers()
            h.wfile.write(b)
        n = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(n)) if n else None
        if p.startswith("/containers/") and p.endswith("/json"):
            ref = p.split("/")[2]
            return send(200, self.container) if ref in (CID, "lightphotolibrary") else send(404, {"message": "No such container"})
        if p.startswith("/images/") and p.endswith("/json"):
            ref = p[len("/images/"):-len("/json")].replace("%2F", "/").replace("%3A", ":")
            img = self.images.get(self.tag_points_to if ref == REF else ref)
            return send(200, img) if img else send(404, {"message": "No such image"})
        if p.startswith("/distribution/"):
            return send(200, {"Descriptor": {"digest": self.remote}})
        if p.startswith("/images/create"):
            h.send_response(200)
            h.send_header("Content-Type", "application/json")
            h.end_headers()
            for i in range(1, 5):
                h.wfile.write((json.dumps({"id": "l1", "status": "Downloading", "progressDetail": {"current": i * 25, "total": 100}}) + "\n").encode())
                h.wfile.flush()
                if self.slow_pull:
                    try:
                        time.sleep(0.3)
                        h.wfile.write(b"\n")
                        h.wfile.flush()
                        time.sleep(5)
                    except OSError:
                        self.pull_closed.set()
                        return
            self.tag_points_to = NEW
            h.wfile.write(b'{"status":"Status: Downloaded newer image"}\n')
            return
        if p.startswith("/containers/create"):
            self.created.append((p, body))
            return send(201, {"Id": "h" * 64})
        if p.endswith("/start"):
            self.started.append(p)
            return send(204)
        if h.command == "DELETE":
            return send(404, {"message": "No such container"})
        return send(404, {"message": "unknown " + p})


@pytest.fixture()
def fake(client, monkeypatch):
    d = FakeDocker()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            d.handle(self)
        do_POST = do_DELETE = do_GET

        def log_message(self, *a):
            pass

    path = os.path.join(tempfile.mkdtemp(prefix="lpl-dock-"), "docker.sock")
    srv = socketserver.ThreadingUnixStreamServer(path, H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("LPL_DOCKER_SOCK", path)
    monkeypatch.setenv("LPL_CONTAINER", "lightphotolibrary")
    selfupdate._state.update(phase="idle", error=None, update=None, progress=None)
    db.set_setting("update_notified", "")
    yield d
    srv.shutdown()
    srv.server_close()


def test_no_socket_says_how(client, monkeypatch):
    monkeypatch.setenv("LPL_DOCKER_SOCK", "/nonexistent/docker.sock")
    monkeypatch.setenv("LPL_CONTAINER", "lightphotolibrary")
    r = client.get("/api/update").json()
    assert r["available"] is False and r["reason"] == "no_socket"
    assert client.post("/api/update/start").status_code == 409
    monkeypatch.setenv("LPL_SELF_UPDATE", "0")
    assert client.get("/api/update").json()["reason"] == "off"


def test_check_finds_newer_build_and_notifies_once(fake, client):
    r = client.post("/api/update/check").json()
    assert r["available"] and r["update"] is True and r["downloaded"] is False and r["container"] == "lightphotolibrary"
    selfupdate.check()
    selfupdate.check()
    texts = [i["text"] for i in client.get("/api/notices").json()["items"] if i["kind"] == "update"]
    assert len([t for t in texts if "new version of LPL" in t]) == 1
    fake.remote = "sha256:" + "e" * 64  # the running image is the registry's
    assert client.post("/api/update/check").json()["update"] is False


def _wait(pred, t=10):
    end = time.time() + t
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_update_pulls_then_starts_the_helper(fake, client):
    assert client.post("/api/update/start").json()["phase"] == "pulling"
    assert _wait(lambda: selfupdate._state["phase"] == "restarting")
    assert selfupdate._state["to"]["sha"] == "bbbbbbb"
    url, body = fake.created[-1]
    assert "name=lightphotolibrary-updater" in url
    assert body["Image"] == NEW and body["Cmd"] == ["swap", CID] and body["User"] == "1000:10"
    hc = body["HostConfig"]
    assert hc["AutoRemove"] and hc["NetworkMode"] == "none" and hc["GroupAdd"] == ["999"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in hc["Binds"]
    assert fake.started and client.post("/api/update/start").status_code == 409
    assert client.post("/api/update/stop").status_code == 409  # the swap can't be stopped


def test_stop_during_download(fake, client):
    fake.slow_pull = True
    client.post("/api/update/start")
    assert _wait(lambda: (selfupdate._state.get("progress") or {}).get("done") == 25)
    r = client.post("/api/update/stop").json()
    assert r["phase"] == "idle" and r["stopped"] and not fake.created
    assert fake.pull_closed.wait(8)  # Docker sees the connection closed, which stops its pull


def test_new_container_body_keeps_settings_drops_image_ones():
    d = FakeDocker()
    b = dockerself.new_container_body(d.container, d.images[OLD])
    assert b["Image"] == REF
    assert b["Env"] == ["TZ=Europe/Berlin", "LPL_PASSWORD=x"]  # the image's PATH and old LPL_GIT_SHA go
    assert "Cmd" not in b and "Hostname" not in b and b["User"] == "1000:10"
    assert b["Labels"] == {"com.docker.compose.project": "lpl"}
    assert b["HostConfig"]["RestartPolicy"] == {"Name": "unless-stopped"} and b["HostConfig"]["GroupAdd"] == ["999"]
    assert "anon1:/cache" in b["HostConfig"]["Binds"] and "/volume1/Photos:/photos" in b["HostConfig"]["Binds"]
    assert b["NetworkingConfig"] == {"EndpointsConfig": {"lpl_default": {"Aliases": ["lightphotolibrary"]}}}
    assert [n for n, _ in dockerself.extra_networks(d.container)] == ["other"]


def test_progress_and_refs():
    layers = {}
    assert selfupdate._progress({"id": "a", "status": "Downloading", "progressDetail": {"current": 5, "total": 10}}, layers) == {"done": 5, "total": 10}
    assert selfupdate._progress({"id": "b", "status": "Downloading", "progressDetail": {"current": 0, "total": 30}}, layers) == {"done": 5, "total": 40}
    assert selfupdate._progress({"id": "a", "status": "Pull complete"}, layers) == {"done": 10, "total": 40}
    assert dockerself.split_ref("ghcr.io/nannolo45/lpl:latest") == ("ghcr.io/nannolo45/lpl", "latest")
    assert dockerself.split_ref("localhost:5000/lpl") == ("localhost:5000/lpl", "latest")
    assert dockerself.demux(b"\x01\0\0\0\0\0\0\x03abc\x02\0\0\0\0\0\0\x02de") == "abcde"


def test_last_result_reported_once(client):
    from lpl.config import config
    dockerself.write_result(str(config.data_dir), {"ok": False, "error": "the new container stopped (exit code 3)"})
    selfupdate.report_last()
    selfupdate.report_last()
    texts = [i["text"] for i in client.get("/api/notices").json()["items"] if i["kind"] == "update"]
    assert len([t for t in texts if "did not work" in t]) == 1
    assert client.get("/api/update").json()["last"]["reported"] is True
    os.remove(config.data_dir / dockerself.RESULT_FILE)


def test_short_error_keeps_hosts_only():
    e = 'failed to do request: Get "https://pkg-containers.githubusercontent.com/blobs/sha256:abc?sig=xyz&se=1": Forbidden'
    assert selfupdate.short_error(e) == "failed to do request: Get pkg-containers.githubusercontent.com: Forbidden"
    assert len(selfupdate.short_error("x" * 900)) == 301
