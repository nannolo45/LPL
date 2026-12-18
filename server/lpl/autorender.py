# SPDX-License-Identifier: GPL-3.0-or-later
"""Render new edits automatically on a chosen device (Settings › Devices & library, docs/refresh-from-disk.md).

The owner picks one device that can render with darktable (a PC with the agent, or the NAS). Whenever it is online,
LPL sends it the edits whose preview does not show them yet (a rotation, a frame, any darktable change found on
disk or synced), in render jobs of up to 200, oldest first, once their XMP has been still for 2 minutes. Edits made
while it was away are sent when it comes back. Only edits from when the setting was turned on, not the backlog."""
import json
import logging
import threading
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, HTTPException

from . import db

log = logging.getLogger("lpl.autorender")
router = APIRouter()

KEY = "auto_render_device"
SETTLE = 120      # seconds an XMP must be unchanged before its preview is rendered (darktable may still be writing)
BATCH = 200
TICK = 30


def get() -> Dict[str, Any]:
    try:
        s = json.loads(db.get_setting(KEY, "{}") or "{}")
    except ValueError:
        s = {}
    return {"device": s.get("device") or None, "since": s.get("since")}


def put(device: Optional[str]) -> Dict[str, Any]:
    cur = get()
    since = cur["since"] if device and device == cur["device"] else (time.time() if device else None)
    db.set_setting(KEY, json.dumps({"device": device or None, "since": since}))
    return get()


def open_render_ids(c) -> set:
    """Photos already in a render job that is waiting or running (on any device)."""
    out = set()
    for r in c.execute("SELECT payload FROM jobs WHERE kind='render' AND status IN ('queued','taken','stopping')"):
        try:
            out.update(i for i in json.loads(r[0] or "{}").get("ids") or [] if isinstance(i, int))
        except ValueError:
            pass
    return out


def _device(c, aid: str) -> Optional[dict]:
    """The chosen device when it is online and can render now, else None."""
    from . import api, nasworker
    if aid == nasworker.NAS_ID:
        return {"id": aid, "name": nasworker.NAS_NAME} if not nasworker.unavailable_reason() else None
    return next((a for a in api._render_agents(c) if a["id"] == aid), None)


def tick(now: Optional[float] = None) -> int:
    """One look: queue a render job on the chosen device if it is online, has none waiting and edits are out of
    date. Returns the number of photos queued."""
    from . import api, nasworker
    s = get()
    if not s["device"]:
        return 0
    now = now or time.time()
    c = db.conn()
    dev = _device(c, s["device"])
    if dev is None:
        return 0
    if c.execute("SELECT 1 FROM jobs WHERE kind='render' AND agent_id=? AND status IN ('queued','taken','stopping')",
                 (dev["id"],)).fetchone():
        return 0  # one at a time: the next look sends what is left
    waiting = open_render_ids(c)
    rows = c.execute("SELECT id FROM photos WHERE missing=0 AND " + api.STALE_SQL + " AND xmp_mtime>? AND xmp_mtime<? "
                     "ORDER BY xmp_mtime LIMIT ?", (s["since"] or now, now - SETTLE, BATCH * 3)).fetchall()
    ids = [r[0] for r in rows if r[0] not in waiting][:BATCH]
    if not ids:
        return 0
    if dev["id"] == nasworker.NAS_ID:
        nasworker.create_job("render", ids, {"auto": True})
    else:
        with db.write_lock:
            db.conn().execute("INSERT INTO jobs(agent_id,kind,payload,created) VALUES(?,?,?,?)",
                              (dev["id"], "render", json.dumps({"ids": ids, "auto": True}), now))
            db.conn().commit()
    log.info("rendering %d previews of new edits on %s", len(ids), dev["name"] or dev["id"])
    return len(ids)


def start_background() -> None:
    def loop():
        while True:
            try:
                tick()
            except Exception:  # noqa: BLE001
                log.exception("auto render")
            time.sleep(TICK)
    threading.Thread(target=loop, name="autorender", daemon=True).start()


@router.get("/api/previews/auto")
def auto_get():
    """The chosen device and the devices that could be chosen (every PC that announced rendering, and the NAS when
    its worker can render), each with online and whether it can render right now."""
    from . import api, nasworker, transfers
    c = db.conn()
    out = []
    can_now = {a["id"] for a in api._render_agents(c)}
    if not nasworker.unavailable_reason():
        out.append({"id": nasworker.NAS_ID, "name": nasworker.NAS_NAME, "online": True, "can": True})
    for a in api.list_agents():
        if a["id"] == nasworker.NAS_ID or a["os"] == "android" or "render" not in transfers.caps_of(c, a["id"]):
            continue
        out.append({"id": a["id"], "name": a["name"] or a["id"], "online": a["online"], "can": a["id"] in can_now,
                    "why": (a.get("state") or {}).get("render_unavailable")})
    return {**get(), "devices": out}


@router.put("/api/previews/auto")
def auto_put(body: Dict[str, Any] = Body(...)):
    dev = body.get("device")
    if dev is not None and not isinstance(dev, str):
        raise HTTPException(400, "device: an id or null")
    if dev and not db.conn().execute("SELECT 1 FROM agents WHERE id=?", (dev,)).fetchone():
        from . import nasworker
        if dev != nasworker.NAS_ID:
            raise HTTPException(404, "no such device")
    put(dev)
    return auto_get()
