# SPDX-License-Identifier: GPL-3.0-or-later
"""R21: the place an edit job was sent from (docs/send-place-r21.md)."""
from lpl import sendplace

ANDROID = {"id": "android-place-test", "name": "Phone", "os": "android"}


def beat(c, agent, caps=()):
    r = c.post("/api/agents/heartbeat", json={**agent, "caps": list(caps), "state": {"working_set": []}})
    assert r.status_code == 200
    return r.json()


def test_names_are_made_safe():
    assert sendplace.clean_place(["Grecia", "Athens", "Bnw", "02"]) == ["Grecia", "Athens", "Bnw", "02"]
    assert sendplace.clean_place(["a/b", "c:d", "..", "", ".", "e?"]) == ["a_b", "c_d", "e_"]
    assert sendplace.clean_place("Grecia/Athens") == []
    assert sendplace.clean_place(None) == []
    assert len(sendplace.clean_place(["x"] * 40)) == sendplace.MAX_PARTS
    assert len(sendplace.clean_place(["y" * 300])[0]) == sendplace.MAX_PART


def test_place_travels_with_the_job_only_to_an_app_that_asked(client):
    beat(client, ANDROID, caps=["batch", "place"])
    body = {"kind": "edit", "agent_id": ANDROID["id"], "payload": {"ids": [1], "place": ["Grecia", "At/hens", "02"]}}
    assert client.post("/api/jobs", json=body).status_code == 200
    jobs = beat(client, ANDROID, caps=["batch", "place"])["jobs"]
    assert jobs[0]["payload"]["place"] == ["Grecia", "At_hens", "02"]
    assert "place" in beat(client, ANDROID, caps=["batch", "place"])["server_caps"]


def test_an_older_app_gets_the_job_as_before(client):
    old = {"id": "android-old-test", "name": "Old", "os": "android"}
    beat(client, old, caps=["batch"])
    client.post("/api/jobs", json={"kind": "edit", "agent_id": old["id"], "payload": {"ids": [1], "place": ["Grecia"]}})
    jobs = beat(client, old, caps=["batch"])["jobs"]
    assert jobs and "place" not in jobs[0]["payload"]
