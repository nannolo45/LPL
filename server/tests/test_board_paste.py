# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy / cut a frame with its photos and paste it on another board (POST /api/board/paste, series.py)."""
import itertools

import pytest

from conftest import PHOTOS

FOLDER = "2025/2025-10-02 Paste"
_seq = itertools.count(1)


@pytest.fixture(scope="module")
def lib(client):
    from PIL import Image
    from lpl import db, scanner
    d = PHOTOS / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    for i in range(12):
        Image.new("RGB", (96, 64), ((i * 37) % 255, 80, 120)).save(d / ("PST%04d.jpg" % i))
    scanner.scan()
    ids = [r["id"] for r in db.conn().execute("SELECT id FROM photos WHERE folder=? ORDER BY filename", (FOLDER,)).fetchall()]
    assert len(ids) == 12
    return client, ids


@pytest.fixture(autouse=True)
def no_series(client):
    for f in client.get("/api/series").json()["folders"]:
        client.delete("/api/series-folders/%d" % f["id"])
    for s in client.get("/api/series").json()["series"]:
        client.delete("/api/series/%d" % s["id"])


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def uniq(name):
    return "%s %d" % (name, next(_seq))


def series_with_frame(c, name, ids, label="Chapter"):
    """A top-level series whose photos lie in one frame (and nothing else on its board)."""
    sid = ok(c.post("/api/series", json={"name": name, "ids": ids}))["id"]
    items = [{"id": p, "x": 60 + k * 165, "y": 80} for k, p in enumerate(ids)]
    bd = ok(c.put("/api/series/%d/board" % sid, json={"items": items, "frames": [{"label": label, "x": 40, "y": 40, "w": 60 + 165 * len(ids), "h": 200, "maybe": 0, "color": "#5cc08a"}]}))
    assert len(bd["frames"]) == 1
    return sid, bd["frames"][0]


def board_ids(bd):
    return sorted(p["id"] for p in bd["items"])


def test_copy_series_frame_to_another_series(lib):
    c, ids = lib
    a, fa = series_with_frame(c, uniq("A"), ids[:3])
    b, _ = series_with_frame(c, uniq("B"), ids[3:5], label="Other")
    r = ok(c.post("/api/board/paste", json={"from": {"kind": "series", "id": a}, "frame": fa["id"], "to": {"kind": "series", "id": b}, "cx": 300, "cy": 150}))
    assert r["n"] == 3 and not r["moved"]
    bd = ok(c.get("/api/series/%d/board" % b))
    assert board_ids(bd) == sorted(ids[:5])
    new = [f for f in bd["frames"] if f["label"] == "Chapter"]
    assert len(new) == 1 and new[0]["color"] == "#5cc08a" and r["below"]  # the spot was taken: it went below
    by = {p["id"]: p for p in bd["items"]}
    assert all(new[0]["x"] <= by[p]["x"] and new[0]["y"] <= by[p]["y"] <= new[0]["y"] + new[0]["h"] for p in ids[:3])
    assert by[ids[1]]["x"] - by[ids[0]]["x"] == 165  # laid out the same way
    assert board_ids(ok(c.get("/api/series/%d/board" % a))) == sorted(ids[:3])  # a copy: the source keeps them


COPY = 1000000000


def test_same_board_copy_makes_copies_and_cut_moves(lib):
    c, ids = lib
    a, fa = series_with_frame(c, uniq("A"), ids[:2])
    t = {"kind": "series", "id": a}
    r = ok(c.post("/api/board/paste", json={"from": t, "frame": fa["id"], "to": t, "cx": 2000, "cy": 2000}))
    assert not r["moved"] and r["n"] == 2
    bd = ok(c.get("/api/series/%d/board" % a))
    assert len(bd["frames"]) == 2 and len(bd["items"]) == 4
    copies = [p for p in bd["items"] if p["id"] >= COPY]
    assert sorted(p["photo"] for p in copies) == sorted(ids[:2]) and all(p["id"] % COPY == p["photo"] for p in copies)
    # the strip and the order hold the photo twice; the series counts both places
    strip = ok(c.get("/api/series/%d/strip" % a))
    got = [p["id"] for ln in strip["lanes"] for p in ln["photos"]]
    assert len(got) == 4 and sorted(x % COPY for x in got) == sorted(ids[:2] * 2)
    # copy again: a second copy (k = 2)
    ok(c.post("/api/board/paste", json={"from": t, "frame": fa["id"], "to": t, "cx": 4000, "cy": 4000}))
    assert {p["id"] // COPY for p in ok(c.get("/api/series/%d/board" % a))["items"]} == {0, 1, 2}
    # taking one copy off keeps the photo's series tag; taking every place off drops it
    tag = "series|" + ok(c.get("/api/series/%d/board" % a))["series"]["name"]
    ok(c.post("/api/series/%d/remove" % a, json={"ids": [ids[0], ids[0] + COPY]}))
    assert tag in ok(c.get("/api/photos/%d" % ids[0]))["tags"]
    ok(c.post("/api/series/%d/remove" % a, json={"ids": [ids[0] + 2 * COPY]}))
    assert tag not in ok(c.get("/api/photos/%d" % ids[0]))["tags"]
    # cut and paste on the same board moves the frame
    fb = ok(c.get("/api/series/%d/board" % a))["frames"][0]
    r = ok(c.post("/api/board/paste", json={"from": t, "frame": fb["id"], "to": t, "cut": True, "cx": 8000, "cy": 8000}))
    assert r["moved"]
    f = next(x for x in ok(c.get("/api/series/%d/board" % a))["frames"] if x["id"] == fb["id"])
    assert abs(f["x"] + f["w"] / 2 - 8000) <= 20


def test_copy_on_linked_folder_board_puts_photo_in_two_series(lib):
    c, ids = lib
    fid = ok(c.post("/api/series-folders", json={"name": uniq("Folder")}))["id"]
    name = uniq("Naxos")
    s1 = ok(c.post("/api/series", json={"name": name, "folder_id": fid, "ids": ids[:3]}))["id"]
    fr = next(f for f in ok(c.get("/api/series-folders/%d/board" % fid))["frames"] if f["series_id"] == s1)
    t = {"kind": "folder", "id": fid}
    ok(c.post("/api/board/paste", json={"from": t, "frame": fr["id"], "to": t, "cx": 3000, "cy": 3000}))
    mine = [s for s in ok(c.get("/api/series"))["series"] if s["folder_id"] == fid]
    assert len(mine) == 2 and all(s["count"] == 3 for s in mine)
    other = next(s for s in mine if s["id"] != s1)
    tags = ok(c.get("/api/photos/%d" % ids[0]))["tags"]
    assert any(x.endswith("|" + name) for x in tags) and any(x.endswith("|" + other["name"]) for x in tags)
    bd = ok(c.get("/api/series-folders/%d/board" % fid))
    assert len(bd["items"]) == 6 and {p["series_id"] for p in bd["items"]} == {s1, other["id"]}
    # the library shows the photo once
    q = ok(c.post("/api/photos/query", json={"filters": {"series_folder": fid}}))
    got = [p["id"] for p in (q.get("items") or q.get("photos") or [])]
    assert sorted(got) == sorted(ids[:3])


def test_cut_series_frame_into_linked_folder(lib):
    c, ids = lib
    a, fa = series_with_frame(c, uniq("A"), ids[:3])
    fname = uniq("Folder")
    fid = ok(c.post("/api/series-folders", json={"name": fname}))["id"]
    r = ok(c.post("/api/board/paste", json={"from": {"kind": "series", "id": a}, "frame": fa["id"], "to": {"kind": "folder", "id": fid}, "cut": True, "cx": 500, "cy": 200}))
    assert r["n"] == 3
    data = ok(c.get("/api/series"))
    mine = [s for s in data["series"] if s["folder_id"] == fid]
    assert [s["name"] for s in mine] == ["Chapter"] and mine[0]["count"] == 3  # the frame became a series there
    src = ok(c.get("/api/series/%d/board" % a))
    assert src["items"] == [] and src["frames"] == []  # cut: gone from where it was


def test_cut_folder_series_to_another_folder_keeps_its_name(lib):
    c, ids = lib
    f1 = ok(c.post("/api/series-folders", json={"name": uniq("F1")}))["id"]
    name = uniq("Naxos")
    s1 = ok(c.post("/api/series", json={"name": name, "folder_id": f1, "ids": ids[:4]}))["id"]
    f2 = ok(c.post("/api/series-folders", json={"name": uniq("F2")}))["id"]
    fr = next(f for f in ok(c.get("/api/series-folders/%d/board" % f1))["frames"] if f["series_id"] == s1)
    # a copy first: the original keeps its name, so the copy gets another
    ok(c.post("/api/board/paste", json={"from": {"kind": "folder", "id": f1}, "frame": fr["id"], "to": {"kind": "folder", "id": f2}}))
    names = {s["name"]: s for s in ok(c.get("/api/series"))["series"]}
    assert name in names and names[name]["folder_id"] == f1 and names[name]["count"] == 4
    copy = next(s for s in names.values() if s["folder_id"] == f2)
    assert copy["name"] != name and copy["count"] == 4
    c.delete("/api/series/%d" % copy["id"])
    # cut: the series leaves the first folder, and the new one in the second takes its name
    ok(c.post("/api/board/paste", json={"from": {"kind": "folder", "id": f1}, "frame": fr["id"], "to": {"kind": "folder", "id": f2}, "cut": True}))
    data = ok(c.get("/api/series"))
    assert not any(s["folder_id"] == f1 for s in data["series"])
    moved = [s for s in data["series"] if s["folder_id"] == f2]
    assert [s["name"] for s in moved] == [name] and moved[0]["count"] == 4
    assert ok(c.get("/api/series-folders/%d/board" % f1))["items"] == []
    assert board_ids(ok(c.get("/api/series-folders/%d/board" % f2))) == sorted(ids[:4])


def test_copy_entry_routes_reach_the_photo(lib):
    c, ids = lib
    e = ids[0] + COPY
    assert c.get("/api/photos/%d" % e).json()["id"] == ids[0]
    assert c.get("/api/preview/%d?s=t" % e).status_code in (200, 202, 404) and c.get("/api/preview/%d?s=t" % e).status_code == c.get("/api/preview/%d?s=t" % ids[0]).status_code
    r = ok(c.post("/api/meta", json={"ids": [e, ids[0]], "rating": 3}))
    assert [p["id"] for p in r["items"]] == [ids[0]] and r["items"][0]["rating"] == 3
    got = ok(c.post("/api/photos/get", json={"ids": [e]}))["items"]
    assert got[0]["id"] == e and got[0]["photo"] == ids[0]
