# SPDX-License-Identifier: GPL-3.0-or-later
"""The NAS as a worker (docs/nas-worker.md), with a fake engine (fixtures/fake_engine.py) in place of
darktable-android's dtb_worker: the device "NAS", its caps, job kinds, results next to the source (indexed, recorded as
made from it), exports, previews, progress on the bar, Stop, Retry, "why?", estimates and memory refusals, the AI
switch and models, the phone's API with an uploaded XMP."""
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

FAKE = Path(__file__).resolve().parent / "fixtures" / "fake_engine.py"


@pytest.fixture()
def nas(clean, tmp_path, monkeypatch):
    from lpl import db, nasworker
    log = tmp_path / "engine.log"
    monkeypatch.setenv("LPL_ENGINE_CMD", "%s %s" % (sys.executable, FAKE))
    monkeypatch.setenv("FAKE_ENGINE_LOG", str(log))
    monkeypatch.setenv("LPL_AI_MODELS_DIR", str(tmp_path / "ai-models"))
    with db.write_lock:
        c = db.conn()
        for t in ("nas_results", "nas_derived", "photo_exports"):
            c.execute("DELETE FROM %s" % t)
        c.execute("DELETE FROM settings WHERE key IN ('nas_worker','nas_bench')")
        c.commit()
    nasworker.worker.prog = None
    nasworker.worker.beat()
    yield clean, nasworker, log



def originals():
    from lpl import db
    return [r[0] for r in db.conn().execute("SELECT id FROM photos WHERE missing=0 AND filename GLOB 'IMG_[0-9][0-9][0-9][0-9].jpg' ORDER BY id")]


def run_next(nasworker):
    job = nasworker.worker.take()
    assert job is not None
    nasworker.worker.run(job)
    return job["id"]


def requests(log):
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def test_nas_device_and_caps(nas):
    client, nasworker, _ = nas
    a = [x for x in client.get("/api/agents").json()["agents"] if x["id"] == "nas"]
    assert a and a[0]["name"] == "NAS" and a[0]["os"] == "nas" and a[0]["online"]
    assert a[0]["caps"] == ["render", "export"]  # AI off until the owner turns it on
    info = client.get("/api/nas").json()
    assert info["available"] and info["settings"]["ai_enabled"] is False and info["threads"] >= 1
    # the NAS is offered for previews beside the PCs
    st = client.get("/api/previews/stale").json()
    assert any(x["id"] == "nas" for x in st["agents"])
    # a phone that announces caps learns that the server takes NAS jobs
    hb = client.post("/api/agents/heartbeat", json={"id": "android-x", "name": "Phone", "os": "android", "state": {}, "caps": ["batch"]}).json()
    assert "nas_jobs" in hb["server_caps"]


def test_edit_jobs_never_go_to_the_nas(nas):
    client, nasworker, _ = nas
    client.post("/api/agents/heartbeat", json={"id": "pc1", "name": "Desktop", "os": "windows", "state": {}})
    r = client.post("/api/jobs", json={"kind": "edit", "payload": {"ids": [1]}}).json()
    assert r["agent_id"] == "pc1"  # one PC online: it is picked, the NAS does not count
    assert nasworker.worker.take() is None


def test_render_job_on_nas(nas):
    client, nasworker, log = nas
    from lpl import db
    ids = originals()[:2]
    r = client.post("/api/previews/render", json={"ids": ids, "agent_ids": ["nas"]})
    # the test photos have no edits: render ids keep only edited ones, so mark them edited first
    with db.write_lock:
        db.conn().execute("UPDATE photos SET edited=1 WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
        db.conn().commit()
    r = client.post("/api/previews/render", json={"ids": ids, "agent_ids": ["nas"]}).json()
    assert r["agent_id"] == "nas" and r["count"] == 2
    jid = run_next(nasworker)
    bar = [j for j in client.get("/api/previews/jobs").json()["jobs"] if j["id"] == jid][0]
    assert bar["status"] == "done" and bar["kind"] == "render" and bar["progress"]["done"] == 2
    rows = db.conn().execute("SELECT preview_src FROM photos WHERE id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()
    assert all(x[0] == "rendered" for x in rows)
    req = requests(log)[-1]["req"]
    assert req["task"] == "export" and req["options"]["max_width"] == 1920 and req["options"]["format"] == "jpeg"
    assert "--threads" in requests(log)[-1]["args"]
    with db.write_lock:
        db.conn().execute("UPDATE photos SET edited=0")
        db.conn().commit()


def test_ai_off_refused_then_models_and_denoise(nas, tmp_path):
    client, nasworker, log = nas
    ids = originals()[:1]
    r = client.post("/api/nas/jobs", json={"kind": "denoise", "ids": ids})
    assert r.status_code == 409 and "AI on the NAS is off" in r.json()["message"]
    assert client.post("/api/nas/models/denoise-nind/download").status_code == 409
    client.put("/api/nas/settings", json={"ai_enabled": True})
    r = client.post("/api/nas/jobs", json={"kind": "denoise", "ids": ids})
    assert r.status_code == 409 and "denoise-nind" in r.json()["message"]
    # a model file installed through the engine (the download itself is checked in test_model_download)
    f = tmp_path / "denoise-nind.dtmodel"
    f.write_bytes(b"zip")
    nasworker.install([str(f)])
    ms = {m["id"]: m for m in client.get("/api/nas").json()["models"]}
    assert ms["denoise-nind"]["installed"] and ms["denoise-nind"]["installed_bytes"] > 0 and ms["denoise-nind"]["license"] == "GPL-3.0"
    assert "ai-denoise" in client.get("/api/nas").json()["caps"]
    r = client.post("/api/nas/jobs", json={"kind": "denoise", "ids": ids, "options": {"strength": 80}})
    assert r.status_code == 200, r.text
    assert r.json()["estimate"]["text"].startswith("about ")
    jid = r.json()["id"]
    run_next(nasworker)
    st = client.get("/api/nas/jobs/%d" % jid).json()
    assert st["status"] == "done" and st["done"] == 1 and st["fraction"] == 1.0
    res = st["results"][0]
    assert res["name"].endswith("_denoise.tif") and res["new_photo_id"]
    # next to the source, indexed, made from it
    src = client.get("/api/photos/%d" % ids[0]).json()
    assert [d["photo_id"] for d in src["derived"]] == [res["new_photo_id"]] and src["derived"][0]["task"] == "denoise"
    new = client.get("/api/photos/%d" % res["new_photo_id"]).json()
    assert new["derived_from"]["photo_id"] == ids[0] and new["folder"] == src["folder"]
    got = client.get("/api/nas/jobs/%d/results/%d/file" % (jid, ids[0]))
    assert got.status_code == 200 and got.content[:2] in (b"II", b"MM")
    req = requests(log)[-1]["req"]
    assert req["task"] == "denoise" and req["options"] == {"strength": 80.0}
    assert req["items"][0]["out_dir"] == str(Path(req["items"][0]["raw"]).parent)
    # delete the model: the cap goes
    assert client.delete("/api/nas/models/denoise-nind").status_code == 200
    assert "ai-denoise" not in client.get("/api/nas").json()["caps"]
    Path(client.get("/api/nas/jobs/%d" % jid).json()["results"][0]["name"]).name  # still listed
    from lpl import scanner, db
    p = scanner.abs_of(db.conn().execute("SELECT relpath FROM photos WHERE id=?", (res["new_photo_id"],)).fetchone()[0])
    p.unlink()
    with db.write_lock:
        db.conn().execute("DELETE FROM photos WHERE id=?", (res["new_photo_id"],))
        db.conn().commit()


def test_export_job_folder_and_exports_list(nas):
    client, nasworker, log = nas
    from lpl.config import config
    ids = originals()[:2]
    r = client.post("/api/nas/jobs", json={"kind": "export", "ids": ids, "options": {"format": "jpeg", "size": 2048, "quality": 92}})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    run_next(nasworker)
    st = client.get("/api/nas/jobs/%d" % jid).json()
    assert st["status"] == "done" and st["done"] == 2
    assert st["folder"] == str(config.data_dir / "exports" / ("nas-%d" % jid))
    req = requests(log)[-1]["req"]
    assert req["options"] == {"format": "jpeg", "max_width": 2048, "max_height": 2048, "quality": 92}
    ex = client.get("/api/photos/%d/exports" % ids[0]).json()
    mine = [e for e in ex["exports"] if e["agent"] == "nas"] if isinstance(ex, dict) else [e for e in ex if e["agent"] == "nas"]
    assert mine and mine[0]["has_file"] and mine[0]["device"] == "NAS"
    f = client.get("/api/photos/%d/exports/%d/file" % (ids[0], mine[0]["id"]))
    assert f.status_code == 200 and f.content[:3] == b"\xff\xd8\xff"
    # a folder outside the data folder and the library is refused
    r = client.post("/api/nas/jobs", json={"kind": "export", "ids": ids, "folder": "/etc"})
    assert r.status_code == 400
    shutil.rmtree(config.data_dir / "exports", ignore_errors=True)


def test_failure_why_and_retry(nas):
    client, nasworker, log = nas
    from lpl import db, scanner
    ids = originals()[:2]
    # the second photo cannot be read: rename its file so the engine reports it
    rel = db.conn().execute("SELECT relpath FROM photos WHERE id=?", (ids[1],)).fetchone()[0]
    p = scanner.abs_of(rel)
    moved = p.with_name("moved-away.bin")
    p.rename(moved)
    try:
        jid = client.post("/api/nas/jobs", json={"kind": "export", "ids": ids}).json()["id"]
        run_next(nasworker)
        st = client.get("/api/nas/jobs/%d" % jid).json()
        assert st["status"] == "done" and st["done"] == 1 and st["failed"] == 1
        why = [r for r in st["results"] if r["state"] == "failed"][0]
        assert why["photo_id"] == ids[1] and "cannot read" in why["error"]
        bar = [j for j in client.get("/api/previews/jobs").json()["jobs"] if j["id"] == jid][0]
        assert bar["progress"]["failed"] == 1 and bar["progress"]["errors"][0]["error"]
    finally:
        moved.rename(p)
    nid = client.post("/api/nas/jobs/%d/retry" % jid).json()["id"]
    assert json.loads(db.conn().execute("SELECT payload FROM jobs WHERE id=?", (nid,)).fetchone()[0])["ids"] == [ids[1]]
    run_next(nasworker)
    assert client.get("/api/nas/jobs/%d" % nid).json()["done"] == 1
    from lpl.config import config
    shutil.rmtree(config.data_dir / "exports", ignore_errors=True)


def test_stop_running_job(nas):
    client, nasworker, log = nas
    from lpl import db, scanner
    ids = originals()[:1]
    rel = db.conn().execute("SELECT relpath FROM photos WHERE id=?", (ids[0],)).fetchone()[0]
    p = scanner.abs_of(rel)
    slow = p.with_name("slow-" + p.name)
    shutil.copy(p, slow)
    with db.write_lock:
        db.conn().execute("UPDATE photos SET relpath=? WHERE id=?", (scanner.rel_of(slow), ids[0]))
        db.conn().commit()
    try:
        jid = client.post("/api/nas/jobs", json={"kind": "export", "ids": ids}).json()["id"]
        job = nasworker.worker.take()
        t = threading.Thread(target=nasworker.worker.run, args=(job,))
        t.start()
        time.sleep(3)
        mid = client.get("/api/nas/jobs/%d" % jid).json()
        assert mid["status"] == "taken" and 0 < mid["fraction"] < 1 and mid["phase"] == "model"
        assert client.post("/api/nas/jobs/%d/stop" % jid).status_code == 200
        t.join(20)
        assert not t.is_alive()
        st = client.get("/api/nas/jobs/%d" % jid).json()
        assert st["status"] == "stopped" and st["done"] == 0
    finally:
        with db.write_lock:
            db.conn().execute("UPDATE photos SET relpath=? WHERE id=?", (rel, ids[0]))
            db.conn().commit()
        slow.unlink()


def test_engine_crash_says_why(nas):
    client, nasworker, log = nas
    from lpl import db, scanner
    ids = originals()[:1]
    rel = db.conn().execute("SELECT relpath FROM photos WHERE id=?", (ids[0],)).fetchone()[0]
    p = scanner.abs_of(rel)
    bad = p.with_name("crash-" + p.name)
    shutil.copy(p, bad)
    with db.write_lock:
        db.conn().execute("UPDATE photos SET relpath=? WHERE id=?", (scanner.rel_of(bad), ids[0]))
        db.conn().commit()
    try:
        jid = client.post("/api/nas/jobs", json={"kind": "export", "ids": ids}).json()["id"]
        run_next(nasworker)
        st = client.get("/api/nas/jobs/%d" % jid).json()
        assert st["status"] == "failed" and "killed (signal 9, out of memory?)" in st["results"][0]["error"]
    finally:
        with db.write_lock:
            db.conn().execute("UPDATE photos SET relpath=? WHERE id=?", (rel, ids[0]))
            db.conn().commit()
        bad.unlink()


def test_phone_api_with_uploaded_xmp(nas):
    client, nasworker, log = nas
    ids = originals()[:1]
    xmp = ('<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"></x:xmpmeta>'
           '<?xpacket end="w"?>')
    r = client.post("/api/nas/jobs", json={"kind": "export", "ids": ids, "xmps": {str(ids[0]): xmp}, "agent": "android-1"})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    run_next(nasworker)
    req = requests(log)[-1]["req"]
    used = req["items"][0]["xmp"]
    assert used and Path(used).read_text() == xmp and "nas-worker" in used
    mine = client.get("/api/nas/jobs?agent=android-1").json()["jobs"]
    assert [j["id"] for j in mine] == [jid] and mine[0]["status"] == "done"
    assert client.get("/api/nas/jobs?agent=android-2").json()["jobs"] == []
    # bad uploads
    assert client.post("/api/nas/jobs", json={"kind": "export", "ids": ids, "xmps": {"999": xmp}}).status_code == 400
    assert client.post("/api/nas/jobs", json={"kind": "export", "ids": ids, "xmps": {str(ids[0]): "hello"}}).status_code == 400
    assert client.post("/api/nas/jobs", json={"kind": "nothing", "ids": ids}).status_code == 400
    assert client.post("/api/nas/jobs", json={"kind": "export", "ids": []}).status_code == 400
    assert client.post("/api/nas/jobs", json={"kind": "export", "ids": [987654]}).status_code == 404
    from lpl.config import config
    shutil.rmtree(config.data_dir / "exports", ignore_errors=True)


def test_estimate_bench_and_memory_refusal(nas, monkeypatch):
    client, nasworker, log = nas
    ids = originals()[:2]
    client.put("/api/nas/settings", json={"ai_enabled": True})
    e = client.post("/api/nas/estimate", json={"kind": "export", "ids": ids}).json()
    assert e["photos"] == 2 and e["measured"] is False and e["text"].startswith("about")
    jid = client.post("/api/nas/bench").json()["id"]
    run_next(nasworker)
    b = client.get("/api/nas").json()["bench"]
    assert b["s_per_mp"]["denoise"] == 20.0 and b["s_per_mp"]["upscale"] == 300.0 and b["s_per_mp"]["rawdenoise"] == 1.5
    assert b["s_per_mp"]["export"] == round(2.0 / 12, 4) and b["peak_mb"]["denoise"] == 1500
    # a 24 MP photo: 3 s + 20 s/MP * 24 MP = 483 s -> about 8 min
    from lpl import db
    with db.write_lock:
        db.conn().execute("UPDATE photos SET width=6000, height=4000 WHERE id=?", (ids[0],))
        db.conn().commit()
    monkeypatch.setattr(nasworker, "installed_tasks", lambda: ["denoise", "rawdenoise", "upscale"])
    monkeypatch.setattr(nasworker, "memory", lambda: {"total": 8 << 30, "available": 6 << 30, "limit": None})
    e = client.post("/api/nas/estimate", json={"kind": "denoise", "ids": ids[:1]}).json()
    assert e["seconds"] == 483 and e["text"] == "about 8 min" and e["measured"] and "refuse" not in e
    monkeypatch.setattr(nasworker, "memory", lambda: {"total": 2 << 30, "available": 1 << 30, "limit": None})
    r = client.post("/api/nas/jobs", json={"kind": "denoise", "ids": ids[:1]})
    assert r.status_code == 409 and "1.0 GB of memory free" in r.json()["message"] and "24 MP" in r.json()["message"]
    with db.write_lock:
        db.conn().execute("UPDATE photos SET width=64, height=48 WHERE id=?", (ids[0],))
        db.conn().commit()


def test_settings_and_threads(nas):
    client, nasworker, _ = nas
    assert client.put("/api/nas/settings", json={"cores": 0}).status_code == 400
    assert client.put("/api/nas/settings", json={"auto_render": "sometimes"}).status_code == 400
    s = client.put("/api/nas/settings", json={"cores": 1, "auto_render": "always"}).json()["settings"]
    assert s["cores"] == 1 and s["auto_render"] == "always" and s["auto_since"]
    assert client.get("/api/nas").json()["threads"] == 1
    client.put("/api/nas/settings", json={"cores": None})
    assert nasworker.threads() == max(1, nasworker.cpu_count() - 1)
    client.put("/api/nas/settings", json={"enabled": False})
    a = [x for x in client.get("/api/agents").json()["agents"] if x["id"] == "nas"][0]
    assert a["caps"] == [] and "turned off" in a["state"]["render_unavailable"]
    client.put("/api/nas/settings", json={"enabled": True, "auto_render": "no_pc"})


def test_auto_render_when_no_pc(nas):
    client, nasworker, _ = nas
    from lpl import db
    ids = originals()[:1]
    s = nasworker.settings()
    past = time.time() - 3600
    db.set_setting("nas_worker", json.dumps({**s, "auto_render": "no_pc", "auto_since": past}))
    with db.write_lock:
        db.conn().execute("UPDATE photos SET edited=1, xmp_mtime=?, preview_src='embedded' WHERE id=?", (time.time() - 600, ids[0]))
        db.conn().commit()
    try:
        # a PC that can render is online: it does it
        client.post("/api/agents/heartbeat", json={"id": "pc1", "name": "Desktop", "os": "linux", "state": {}, "caps": ["render"]})
        nasworker.worker.last_auto = 0
        nasworker.worker.auto_render()
        assert nasworker.worker.take() is None
        # the PC never rendered it (an edit it did not sync itself): after the grace the NAS does
        with db.write_lock:
            db.conn().execute("UPDATE photos SET xmp_mtime=? WHERE id=?", (time.time() - nasworker.AUTO_RENDER_PC_GRACE - 60, ids[0]))
            db.conn().commit()
        nasworker.worker.last_auto = 0
        nasworker.worker.auto_render()
        job = nasworker.worker.take()
        assert job and json.loads(job["payload"])["ids"] == ids
        with db.write_lock:
            db.conn().execute("UPDATE jobs SET status='stopped' WHERE id=?", (job["id"],))
            db.conn().execute("UPDATE photos SET xmp_mtime=? WHERE id=?", (time.time() - 600, ids[0]))
            db.conn().commit()
        with db.write_lock:
            db.conn().execute("DELETE FROM agents WHERE id='pc1'")
            db.conn().commit()
        nasworker.worker.last_auto = 0
        nasworker.worker.auto_render()
        job = nasworker.worker.take()
        assert job and job["kind"] == "render" and json.loads(job["payload"])["ids"] == ids
        with db.write_lock:
            db.conn().execute("UPDATE jobs SET status='stopped' WHERE id=?", (job["id"],))
            db.conn().commit()
    finally:
        with db.write_lock:
            db.conn().execute("UPDATE photos SET edited=0, xmp_mtime=NULL WHERE id=?", (ids[0],))
            db.conn().commit()


def test_restart_requeues_taken_job(nas):
    client, nasworker, _ = nas
    from lpl import db
    jid = client.post("/api/nas/jobs", json={"kind": "export", "ids": originals()[:1]}).json()["id"]
    nasworker.worker.take()
    w = nasworker.Worker()
    w.loop = lambda: None
    w.start()
    st = db.conn().execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]
    assert st == "queued"
    with db.write_lock:
        db.conn().execute("UPDATE jobs SET status='stopped' WHERE id=?", (jid,))
        db.conn().commit()


def test_model_download_checks_sha256(nas, tmp_path, monkeypatch):
    client, nasworker, _ = nas
    import hashlib
    import http.server
    import socketserver
    body = b"model-bytes" * 100
    d = tmp_path / "rel"
    d.mkdir()
    (d / "upscale-realplksr.dtmodel").write_bytes(body)
    (d / "denoise-nind.dtmodel").write_bytes(b"something else")
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(d), **k)  # noqa: E731
    srv = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(nasworker, "MODELS_RELEASE", "http://127.0.0.1:%d" % srv.server_address[1])
        good = [dict(m) for m in nasworker.MODELS]
        for m in good:
            if m["id"] == "upscale-realplksr":
                m["sha256"] = hashlib.sha256(body).hexdigest()
                m["size"] = len(body)
        monkeypatch.setattr(nasworker, "MODELS", good)
        client.put("/api/nas/settings", json={"ai_enabled": True})
        assert client.post("/api/nas/models/upscale-realplksr/download").status_code == 200
        assert client.post("/api/nas/models/denoise-nind/download").status_code == 200
        assert client.post("/api/nas/models/nothing/download").status_code == 404
        for _ in range(100):
            ms = {m["id"]: m for m in client.get("/api/nas").json()["models"]}
            if ms["upscale-realplksr"]["installed"] and (ms["denoise-nind"].get("download") or {}).get("state") == "failed":
                break
            time.sleep(0.1)
        assert ms["upscale-realplksr"]["installed"]
        assert "checksum mismatch" in ms["denoise-nind"]["download"]["error"] and not ms["denoise-nind"]["installed"]
        assert "ai-upscale" in client.get("/api/nas").json()["caps"]
    finally:
        srv.shutdown()
        client.put("/api/nas/settings", json={"ai_enabled": False})


def test_estimates_learn_from_real_jobs(nas):
    client, nasworker, _ = nas
    from lpl import db
    db.set_setting("nas_learned", "{}")
    nasworker.learn("rawdenoise", {"input_mpix": 0.2, "total_ms": 5000})  # a small picture: ignored
    assert nasworker.learned() == {}
    nasworker.learn("rawdenoise", {"input_mpix": 10.0, "total_ms": 9000})
    assert nasworker.rates()["rawdenoise"] == 0.9
    nasworker.learn("rawdenoise", {"input_mpix": 20.0, "total_ms": 24000})
    assert nasworker.learned()["rawdenoise"] == round(0.7 * 0.9 + 0.3 * 1.2, 4)
    db.set_setting("nas_learned", "{}")


def test_engine_runs_at_lowest_priority(monkeypatch):
    """A job's engine is started behind nice (and ionice / chrt where they work), so the library stays quick."""
    import shutil
    from lpl import nasworker
    monkeypatch.setattr(nasworker, "_polite", None)
    monkeypatch.delenv("LPL_NAS_POLITE", raising=False)
    pre = nasworker.polite()
    if shutil.which("nice"):
        assert pre[:3] == [shutil.which("nice"), "-n", "19"]
        import subprocess
        assert subprocess.run(pre + ["nice"], capture_output=True, text=True).stdout.strip() == "19"
    monkeypatch.setattr(nasworker, "_polite", None)
    monkeypatch.setenv("LPL_NAS_POLITE", "0")
    assert nasworker.polite() == []
    monkeypatch.setattr(nasworker, "_polite", None)


BW_XMP = '''<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:darktable="http://darktable.sf.net/" darktable:history_end="3">
<darktable:history><rdf:Seq>
<rdf:li darktable:num="0" darktable:operation="colorin" darktable:enabled="1" darktable:params="00"/>
<rdf:li darktable:num="1" darktable:operation="%s" darktable:enabled="1" darktable:params="00"/>
<rdf:li darktable:num="2" darktable:operation="lut3d" darktable:enabled="1" darktable:params="00"/>
</rdf:Seq></darktable:history></rdf:Description></rdf:RDF></x:xmpmeta>
'''


def test_render_skips_edits_needing_a_module_the_nas_lacks_and_gets_the_lut_folder(nas, tmp_path, monkeypatch):
    """19 Dec 2026: black-and-white edits came out in colour from the NAS (no LUT folder; a module it lacks)."""
    client, nasworker, log = nas
    from lpl import db, luts, scanner
    eng = tmp_path / "engine"
    plug = eng / "lib" / "darktable" / "plugins"
    plug.mkdir(parents=True)
    for m in ("colorin", "lut3d", "channelmixerrgb"):
        (plug / ("lib%s.so" % m)).write_bytes(b"")
    monkeypatch.setenv("LPL_ENGINE_DIR", str(eng))
    nasworker._modules_cache.clear()
    # a LUT in LPL's store
    sha = "ab" * 32
    luts.blob_path(sha).parent.mkdir(parents=True, exist_ok=True)
    luts.blob_path(sha).write_bytes(b"TITLE bw\n")
    with db.write_lock:
        db.conn().execute("DELETE FROM lut_files")
        db.conn().execute("INSERT INTO lut_files(path,sha256,size,seq,changed_at) VALUES('Film/BW 400.cube',?,9,1,0)", (sha,))
        db.conn().commit()
    ids = originals()[:2]
    sides = []
    for pid, op in zip(ids, ("spektrafilm", "channelmixerrgb")):
        rel = db.conn().execute("SELECT relpath FROM photos WHERE id=?", (pid,)).fetchone()[0]
        side = Path(str(scanner.abs_of(rel)) + ".xmp")
        side.write_text(BW_XMP % op)
        sides.append(side)
    try:
        with db.write_lock:
            db.conn().execute("UPDATE photos SET edited=1 WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
            db.conn().commit()
        client.post("/api/previews/render", json={"ids": ids, "agent_ids": ["nas"]})
        jid = run_next(nasworker)
        st = client.get("/api/nas/jobs/%d" % jid).json()
        res = {r["photo_id"]: r for r in st["results"]}
        assert res[ids[0]]["state"] == "failed" and "spektrafilm" in res[ids[0]]["error"]
        assert res[ids[1]]["state"] == "done"
        req = requests(log)[-1]["req"]
        assert [i["id"] for i in req["items"]] == [ids[1]]          # only the one the NAS can render
        lut = tmp_path / "x"
        from lpl.config import config
        lut = config.data_dir / "nas-worker" / "luts" / "Film" / "BW 400.cube"
        assert lut.read_bytes() == b"TITLE bw\n"
        rc = (config.data_dir / "nas-worker" / "config" / "darktablerc").read_text()
        assert "plugins/darkroom/lut3d/def_path=%s" % (config.data_dir / "nas-worker" / "luts") in rc
    finally:
        for sdf in sides:
            sdf.unlink()
        with db.write_lock:
            db.conn().execute("UPDATE photos SET edited=0")
            db.conn().execute("DELETE FROM lut_files")
            db.conn().execute("DELETE FROM nas_results")
            db.conn().commit()
        nasworker._modules_cache.clear()


def test_spektrafilm_edits_get_the_film_data_pack(nas, tmp_path, monkeypatch):
    """19 Dec 2026: Tom's B&W look is spektrafilm, which needs a data pack darktable downloads apart; the NAS had none
    and rendered the photos in colour. Now LPL fetches the pack (checked) and the engine gets XDG_DATA_HOME."""
    import hashlib
    client, nasworker, log = nas
    from lpl import db, scanner
    from lpl.config import config
    eng = tmp_path / "engine"
    plug = eng / "lib" / "darktable" / "plugins"
    plug.mkdir(parents=True)
    for m in ("colorin", "lut3d", "spektrafilm"):
        (plug / ("lib%s.so" % m)).write_bytes(b"")
    monkeypatch.setenv("LPL_ENGINE_DIR", str(eng))
    nasworker._modules_cache.clear()
    shutil.rmtree(nasworker.engine_data_home(), ignore_errors=True)
    nasworker._spektra.update(checked=0.0, error=None)
    files = {"pack.json": b'{"x":1}', "profiles/kodak.json": b"{}"}
    manifest = {"format": 1, "packs": [{"lut_hash": "565f4ec4", "base": "packs/0.3.3", "files": [
        {"path": k, "size": len(v), "sha256": hashlib.sha256(v).hexdigest()} for k, v in files.items()]}]}
    online = {"v": False}
    jids = []
    fetched = []

    def fake_fetch(url, timeout=60):
        if not online["v"]:
            raise OSError("no network")
        fetched.append(url)
        if url.endswith("/manifest.json"):
            return json.dumps(manifest).encode()
        return files[url.split("/packs/0.3.3/", 1)[1]]
    monkeypatch.setattr(nasworker, "_fetch", fake_fetch)
    pid = originals()[0]
    rel = db.conn().execute("SELECT relpath FROM photos WHERE id=?", (pid,)).fetchone()[0]
    side = Path(str(scanner.abs_of(rel)) + ".xmp")
    side.write_text(BW_XMP % "spektrafilm")
    try:
        with db.write_lock:
            db.conn().execute("UPDATE photos SET edited=1 WHERE id=?", (pid,))
            db.conn().commit()
        # offline and no pack yet: the photo fails with why, it is not rendered in colour
        client.post("/api/previews/render", json={"ids": [pid], "agent_ids": ["nas"]})
        jid = run_next(nasworker)
        jids.append(jid)
        res = client.get("/api/nas/jobs/%d" % jid).json()["results"]
        assert res[0]["state"] == "failed" and "film data" in res[0]["error"]
        assert not requests(log)
        # online: the pack is laid out where darktable looks, and the engine is told where that is
        online["v"] = True
        nasworker._spektra.update(checked=0.0)
        with db.write_lock:
            db.conn().execute("DELETE FROM nas_results")
            db.conn().commit()
        client.post("/api/previews/render", json={"ids": [pid], "agent_ids": ["nas"]})
        jid = run_next(nasworker)
        jids.append(jid)
        res = client.get("/api/nas/jobs/%d" % jid).json()["results"]
        assert res[0]["state"] == "done"
        pack = config.data_dir / "nas-worker" / "xdg" / "darktable" / "spektrafilm" / "packs" / "565f4ec4"
        assert (pack / "pack.json").read_bytes() == files["pack.json"]
        assert (pack / "profiles" / "kodak.json").read_bytes() == b"{}"
        assert requests(log)[-1]["xdg_data_home"] == str(config.data_dir / "nas-worker" / "xdg")
        # a day's grace: the next job does not ask GitHub again
        n = len(fetched)
        assert nasworker.ensure_spektrafilm() is None and len(fetched) == n
        # a pack whose file does not match its checksum is refused
        shutil.rmtree(nasworker.engine_data_home())
        nasworker._spektra.update(checked=0.0)
        files["pack.json"] = b"tampered"
        assert "checksum" in nasworker.ensure_spektrafilm()
    finally:
        side.unlink()
        with db.write_lock:
            db.conn().execute("UPDATE photos SET edited=0")
            db.conn().execute("DELETE FROM nas_results")
            db.conn().executemany("DELETE FROM jobs WHERE id=?", [(j,) for j in jids])
            db.conn().execute("UPDATE photos SET preview_ts=0 WHERE id=?", (pid,))  # later tests count fresh previews
            db.conn().commit()
        nasworker._modules_cache.clear()
        nasworker._spektra.update(checked=0.0, error=None)
