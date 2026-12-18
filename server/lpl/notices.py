# SPDX-License-Identifier: GPL-3.0-or-later
"""The notification center (docs/notifications.md): what LPL did in the background, kept for a day.

Two sources: render and NAS jobs (from the jobs table: waiting, running, ended, with how many previews arrived) and
short notes the server adds when something happens on its own (a scan found changed edits, new edits were sent to a
device to render, edits wait because no device can render). The web app shows them behind a bell and remembers
locally what was already seen; "Clear" hides everything up to now for every device."""
import json
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body

from . import db

router = APIRouter()
KEEP = 24 * 3600
JOB_KINDS = ("render", "rawdenoise", "denoise", "upscale", "export")

SCHEMA = """
CREATE TABLE IF NOT EXISTS notices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  kind TEXT NOT NULL,
  level TEXT NOT NULL DEFAULT 'info',
  text TEXT NOT NULL,
  data TEXT
);
CREATE INDEX IF NOT EXISTS notices_ts ON notices(ts);
"""


def migrate(c) -> None:
    c.executescript(SCHEMA)


def add(kind: str, text: str, level: str = "info", data: Optional[Dict[str, Any]] = None, lock: bool = True) -> None:
    """A note for the bell. lock=False when the caller already holds db.write_lock."""
    def go():
        c = db.conn()
        c.execute("INSERT INTO notices(ts,kind,level,text,data) VALUES(?,?,?,?,?)",
                  (time.time(), kind, level, text, json.dumps(data) if data else None))
        c.execute("DELETE FROM notices WHERE ts<?", (time.time() - KEEP,))
        c.commit()
    if lock:
        with db.write_lock:
            go()
    else:
        go()


def _cleared() -> float:
    try:
        return float(db.get_setting("notices_cleared", "0") or 0)
    except ValueError:
        return 0.0


def _job_items(c, since: float) -> List[Dict[str, Any]]:
    from . import api
    agents = {a["id"]: a for a in api.list_agents()}
    out = []
    rows = c.execute("SELECT * FROM jobs WHERE kind IN (%s) AND (status IN ('queued','taken','stopping') OR ended>?) "
                     "ORDER BY id DESC LIMIT 60" % ",".join("?" * len(JOB_KINDS)), JOB_KINDS + (since,)).fetchall()
    for j in rows:
        try:
            p = json.loads(j["payload"] or "{}")
        except ValueError:
            p = {}
        ids = [i for i in p.get("ids") or [] if isinstance(i, int)]
        a = agents.get(j["agent_id"]) or {}
        name = a.get("name") or j["agent_id"] or "?"
        active = j["status"] in ("queued", "taken", "stopping")
        done = 0
        if j["kind"] == "render" and ids:
            q = ",".join("?" * len(ids))
            done = c.execute("SELECT COUNT(*) FROM photos WHERE id IN (%s) AND preview_src='rendered' AND preview_ts>=?" % q,
                             ids + [j["created"] or 0]).fetchone()[0]
        r = (a.get("state") or {}).get("render")
        if active and isinstance(r, dict) and r.get("job") == j["id"]:  # the device's own report is fresher
            done = max(done, int(r.get("done") or 0))
        why = "a refresh" if p.get("refresh") else "new edits" if p.get("auto") else None
        if j["kind"] == "render":
            n = len(ids)
            what = "%d preview%s" % (n, "" if n == 1 else "s")
            if j["status"] == "queued":
                text = "Waiting for %s to render %s%s" % (name, what, "" if a.get("online") else " (%s is offline)" % name)
            elif active:
                text = "Rendering %s on %s: %d done" % (what, name, done)
            elif j["status"] == "done" and done >= n:
                text = "Rendered %s on %s" % (what, name)
            elif j["status"] in ("done", "failed", "stopped"):
                text = "%s on %s: %d of %d previews arrived" % (
                    {"done": "Render ended", "failed": "Render failed", "stopped": "Render stopped"}[j["status"]], name, done, n)
            else:
                text = "Render %s on %s" % (j["status"], name)
        else:
            text = "%s on %s: %s" % (j["kind"], name, j["status"])
        level = "error" if j["status"] == "failed" or (not active and j["kind"] == "render" and done < len(ids)
                                                         and j["status"] != "stopped") else "info"
        out.append({"id": "job-%d" % j["id"], "job": j["id"], "kind": "job:" + j["kind"], "active": active,
                    "ts": j["ended"] or j["taken"] or j["created"], "level": level, "text": text, "why": why,
                    "device": name, "online": bool(a.get("online")), "total": len(ids), "done": done,
                    "ids": ids[:500]})
    return out


@router.get("/api/notices")
def list_notices():
    """Everything for the bell, newest first: jobs still going (active) and those ended in the last day, and the
    server's notes. Nothing from before the last Clear, except jobs still going."""
    c = db.conn()
    cleared = _cleared()
    since = max(time.time() - KEEP, cleared)
    items = [i for i in _job_items(c, since) if i["active"] or (i["ts"] or 0) > cleared]
    for r in c.execute("SELECT * FROM notices WHERE ts>? ORDER BY id DESC LIMIT 100", (since,)):
        try:
            data = json.loads(r["data"]) if r["data"] else None
        except ValueError:
            data = None
        items.append({"id": "n-%d" % r["id"], "kind": r["kind"], "active": False, "ts": r["ts"], "level": r["level"],
                      "text": r["text"], "data": data})
    items.sort(key=lambda i: (not i["active"], -(i["ts"] or 0)))
    return {"items": items, "server_time": time.time(), "cleared": cleared}


@router.post("/api/notices/clear")
def clear_notices(body: Dict[str, Any] = Body(default={})):
    db.set_setting("notices_cleared", str(time.time()))
    return {"ok": True}
