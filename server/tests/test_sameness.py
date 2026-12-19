# SPDX-License-Identifier: GPL-3.0-or-later
"""Same result on every device (sameness.py, 19 Dec 2026): what decides a rendering per device, one photo rendered on
every device and compared pixel by pixel, a PC's colour profiles copied to the NAS, and PC renders that use the user's
own profiles and watermarks."""
import io
import json
import stat
import sys
from pathlib import Path

import pytest
from PIL import Image

from lpl import db, sameness
from lpl.config import config
from test_pc_agent import agent_mod, base_url  # noqa: F401  (fixtures)

CLI = '''#!%s
import json, os, sys
from PIL import Image
a = sys.argv[1:]
conf = a[a.index("--configdir") + 1]
with open(%r, "a") as f:
    f.write(json.dumps({"args": a, "icc": sorted(os.listdir(os.path.join(conf, "color", "in"))) if os.path.isdir(os.path.join(conf, "color", "in")) else None}) + "\\n")
Image.new("RGB", (64, 40), (120, 90, 60)).save(a[2], "JPEG", quality=98)
'''


@pytest.fixture()
def dt(tmp_path, agent_mod, monkeypatch):  # noqa: F811
    b = tmp_path / "bin"
    b.mkdir()
    (b / "darktable").write_text("#!/bin/sh\n")
    log = tmp_path / "cli.log"
    cli = b / "darktable-cli"
    cli.write_text(CLI % (sys.executable, str(log)))
    cli.chmod(cli.stat().st_mode | stat.S_IEXEC)
    conf = tmp_path / "dtconf"
    (conf / "color" / "in").mkdir(parents=True)
    (conf / "color" / "in" / "camera.icc").write_bytes(b"icc-one")
    (conf / "watermarks").mkdir()
    (conf / "watermarks" / "mine.svg").write_text("<svg/>")
    (conf / "darktablerc").write_text("opencl=FALSE\n")
    monkeypatch.setattr(agent_mod, "data_dir", lambda: tmp_path / "agentdata")
    monkeypatch.setattr(agent_mod, "BRIDGE", tmp_path / "bridge")
    with db.write_lock:
        db.conn().execute("DELETE FROM nas_results")
        db.conn().execute("DELETE FROM sameness_runs")
        db.conn().commit()
    return {"darktable": str(b / "darktable"), "darktable_configdir": str(conf), "log": log, "conf": conf}


def pc(agent_mod, base_url, dt, aid, name):  # noqa: F811
    return agent_mod.Agent({"id": aid, "name": name, "server": base_url, "password": "", "auto_sync_seconds": 0,
                            "darktable": dt["darktable"], "darktable_configdir": dt["darktable_configdir"]})


def beat(clean, a):
    return clean.post("/api/agents/heartbeat", json=a.heartbeat_body()).json()


def jpeg(color, patch=None):
    im = Image.new("RGB", (64, 40), color)
    if patch:
        for x in range(10, 30):
            for y in range(5, 25):
                im.putpixel((x, y), patch)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=98)
    return b.getvalue()


def test_pc_renders_with_the_users_profiles_and_reports_a_fingerprint(clean, agent_mod, dt, tmp_path):  # noqa: F811
    out = tmp_path / "o.jpg"
    agent_mod.render_preview({"darktable": dt["darktable"], "darktable_configdir": dt["darktable_configdir"]},
                             tmp_path / "x.cr2", tmp_path / "x.cr2.xmp", out)
    assert json.loads(dt["log"].read_text().splitlines()[-1])["icc"] == ["camera.icc"]
    fp = agent_mod.render_fingerprint({"darktable": dt["darktable"], "darktable_configdir": dt["darktable_configdir"]})
    assert fp["icc_in"]["count"] == 1 and "camera.icc" in fp["icc_in"]["files"]
    assert fp["watermarks"]["count"] == 1 and fp["icc_out"]["count"] == 0 and fp["opencl"] == "FALSE"
    assert fp["luts"]["count"] == 0 and fp["luts"]["note"]


def test_overview_compares_each_device_with_the_first(clean, monkeypatch):
    monkeypatch.setattr(sameness, "nas_fingerprint", lambda max_age=600: None)
    base = {"at": 1.0, "darktable": "this is darktable-cli 5.7.0+2306~g04477d32", "luts": {"count": 2, "digest": "L"},
            "icc_in": {"count": 1, "digest": "A", "files": {"camera.icc": "h1"}}, "icc_out": {"count": 0, "digest": "E", "files": {}},
            "watermarks": {"count": 0, "digest": "E", "files": {}}, "lensfun": {"stamp": 1700000000}}
    other = dict(base, darktable="5.7.0+2306~g04477d32", icc_in={"count": 1, "digest": "B", "files": {"camera.icc": "h2"}})
    for aid, name, fp in (("pc-a", "Desktop", base), ("pc-b", "Laptop", other)):
        clean.post("/api/agents/heartbeat", json={"id": aid, "name": name, "os": "linux", "state": {"fingerprint": fp}})
    o = clean.get("/api/sameness").json()
    lap = next(d for d in o["devices"] if d["id"] == "pc-b")
    assert o["reference"] == "pc-a" and not lap["same"]
    rows = {r["field"]: r for r in lap["rows"]}
    assert rows["darktable"]["same"] is True  # the words around the version do not count
    assert rows["icc_in"]["same"] is False and rows["icc_in"]["files"]["different"] == ["camera.icc"]
    assert rows["lensfun"]["text"] == "14 Nov 2023"


def test_one_photo_on_every_device_compared(clean, base_url, agent_mod, dt):  # noqa: F811
    a, b = pc(agent_mod, base_url, dt, "pc-a", "Desktop"), pc(agent_mod, base_url, dt, "pc-b", "Laptop")
    beat(clean, a), beat(clean, b)
    assert clean.post("/api/sameness/compare", json={"photo_id": 999999}).status_code == 404
    r = clean.post("/api/sameness/compare", json={"photo_id": 2}).json()
    assert sorted(r["devices"]) == ["pc-a", "pc-b"]
    for ag in (a, b):
        for j in [j for j in beat(clean, ag)["jobs"] if j["kind"] == "export"]:
            assert j["payload"]["fresh"] is True and j["payload"]["options"]["for_compare"] is True
            ag.handle(j)
    c = clean.get("/api/sameness/compare/%d" % r["id"]).json()
    assert c["ended"] and c["reference"] == "pc-a"
    other = next(d for d in c["devices"] if d["id"] == "pc-b")
    assert other["diff"]["verdict"] == "identical"
    img = clean.get("/api/sameness/compare/%d/image/pc-b" % r["id"])
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    assert clean.get("/api/sameness/compare/%d/image/pc-b?diff=1" % r["id"]).status_code == 200
    # the photo's exports list is not touched, and a full-size download does not take a comparison's picture
    from lpl import download
    assert download.full_path(2) is None


def test_noise_is_the_same_a_patch_is_different_a_failure_is_said(clean, base_url, agent_mod, dt):  # noqa: F811
    for aid in ("pc-a", "pc-b", "pc-c", "pc-d"):
        beat(clean, pc(agent_mod, base_url, dt, aid, aid.upper()))
    r = clean.post("/api/sameness/compare", json={"photo_id": 2}).json()
    jobs = {aid: jid for aid, jid in json.loads(db.conn().execute("SELECT jobs FROM sameness_runs WHERE id=?", (r["id"],)).fetchone()["jobs"]).items()}
    send = lambda aid, data: clean.post("/api/jobs/%d/full/2" % jobs[aid], content=data)  # noqa: E731
    assert send("pc-a", jpeg((120, 90, 60))).status_code == 200
    send("pc-b", jpeg((121, 90, 61)))                          # one level off: JPEG noise
    send("pc-c", jpeg((120, 90, 60), patch=(20, 200, 20)))     # a part rendered differently
    clean.post("/api/jobs/%d/full/2?failed=darktable-cli%%20crashed" % jobs["pc-d"])
    c = clean.get("/api/sameness/compare/%d" % r["id"]).json()
    v = {d["id"]: d for d in c["devices"]}
    assert c["ended"] and v["pc-b"]["diff"]["verdict"] in ("identical", "same")
    assert v["pc-c"]["diff"]["verdict"] == "different" and v["pc-c"]["diff"]["over"] > 10
    assert v["pc-d"]["state"] == "failed" and "crashed" in v["pc-d"]["error"]
    assert clean.get("/api/sameness/compare").json()["items"][0]["id"] == r["id"]


def test_different_sizes_are_different(tmp_path):
    p, q = tmp_path / "a.jpg", tmp_path / "b.jpg"
    Image.new("RGB", (64, 40)).save(p)
    Image.new("RGB", (60, 40)).save(q)
    d = sameness.diff_images(str(p), str(q))
    assert d["same_size"] is False and sameness.verdict(d) == "different"


def test_a_pc_copies_its_profiles_to_the_nas(clean, base_url, agent_mod, dt):  # noqa: F811
    a = pc(agent_mod, base_url, dt, "pc-a", "Desktop")
    assert "send-conf" in a.heartbeat_body()["caps"]
    beat(clean, a)
    assert clean.post("/api/sameness/copy", json={"from": "pc-a", "what": ["nope"]}).status_code == 400
    assert clean.post("/api/sameness/copy", json={"from": "pc-old", "what": ["icc_in"]}).status_code == 400
    jid = clean.post("/api/sameness/copy", json={"from": "pc-a", "what": ["icc_in", "watermarks"]}).json()["job"]
    job = next(j for j in beat(clean, a)["jobs"] if j["id"] == jid)
    a.handle(job)
    base = config.data_dir / "nas-worker" / "config"
    assert (base / "color" / "in" / "camera.icc").read_bytes() == b"icc-one"
    assert (base / "watermarks" / "mine.svg").is_file()
    assert clean.post("/api/sameness/conf/icc_in/..%%2F..%%2Fevil?job=%d" % jid, content=b"x").status_code in (400, 404)
    with pytest.raises(Exception):
        sameness.conf_target("icc_in", "../x")
