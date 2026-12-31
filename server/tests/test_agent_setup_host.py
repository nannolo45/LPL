# SPDX-License-Identifier: GPL-3.0-or-later
"""Setup: from hosting back to the NAS; updates when the computer's own certificate store fails the check."""
import importlib.util
import json
import shutil
import ssl
import subprocess
import threading
import http.server
import urllib.error
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[2] / "agent" / "lpl_agent.py"


@pytest.fixture()
def mod(tmp_path, monkeypatch):
    for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(k, str(tmp_path / k))
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    spec = importlib.util.spec_from_file_location("lpl_agent_setup", AGENT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.data_dir().mkdir(parents=True)
    return m


def answers(monkeypatch, *given):
    left = list(given)
    asked = []
    monkeypatch.setattr("builtins.input", lambda q="": (asked.append(q), left.pop(0))[1])
    return left, asked


def test_hosting_off_goes_back_to_the_nas(mod, monkeypatch):
    cfg = dict(mod.load_config(), host=True, host_password="pw", server="http://127.0.0.1:8080", token="t", token_id=1,
               local_library=False, name="Desktop")
    mod.STATE_FILE.with_name("shared.json").write_text(json.dumps({"items": {"k": {"id": 7}}}))
    left, _ = answers(monkeypatch, "n", "", "127.0.0.1:9", "", "", "", "")  # an empty address is asked again
    mod.setup(cfg)
    saved = json.loads(mod.config_path().read_text())
    assert not left and saved["host"] is False and saved["server"] == "http://127.0.0.1:9"
    assert not saved.get("token") and not saved.get("password") and saved["id"] == cfg["id"] and saved["name"] == "Desktop"
    assert not mod.STATE_FILE.with_name("shared.json").exists() and mod.STATE_FILE.with_name("shared.old").is_file()


def test_the_nas_address_is_remembered_while_hosting(mod, monkeypatch):
    cfg = dict(mod.load_config(), host=True, host_password="pw", server="http://127.0.0.1:9", password="")
    mod.apply_host(cfg)
    assert cfg["server"] == "http://127.0.0.1:8080"
    answers(monkeypatch, "n", "", "", "", "", "")
    mod.setup(cfg)
    assert cfg["server"] == "http://127.0.0.1:9" and not cfg.get("password")


def test_setup_again_without_hosting_keeps_everything(mod, monkeypatch):
    cfg = dict(mod.load_config(), server="http://127.0.0.1:9", token="t")
    mod.STATE_FILE.with_name("shared.json").write_text("{}")
    answers(monkeypatch, "", "", "", "", "", "")
    mod.setup(cfg)
    assert cfg["server"] == "http://127.0.0.1:9" and cfg["token"] == "t"
    assert mod.STATE_FILE.with_name("shared.json").is_file()


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_updates_with_the_agents_own_certificates(mod, tmp_path, monkeypatch):
    certifi = pytest.importorskip("certifi")
    key, crt = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(crt), "-days", "2",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"], check=True, capture_output=True)
    (tmp_path / "www").mkdir()
    (tmp_path / "www" / "x").write_text("hello")

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a):
            super().__init__(*a, directory=str(tmp_path / "www"))

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "https://localhost:%d/x" % srv.server_port
    try:
        with pytest.raises(urllib.error.URLError):  # not trusted by certifi either: still refused
            mod.open_https(url, 5)
        monkeypatch.setattr(certifi, "where", lambda: str(crt))
        with mod.open_https(url, 5) as r:
            assert r.read() == b"hello"
    finally:
        srv.shutdown()
