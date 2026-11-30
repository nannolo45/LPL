# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-device tokens (R7, docs/device-tokens-upload-id.md). A device pairs once with the shared password (or a logged-in
browser) and from then on sends its own token in x-lpl-token. Only the token's SHA-256 is stored; a token can be revoked
from the Devices page without changing the password for everyone. The shared password keeps working for every caller.
Tokens are never logged: the log names the token id. Nothing here imports api.py: api.py mounts `router` and calls
`check` from its auth middleware."""
import hashlib
import logging
import secrets
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from . import db
from .config import config

log = logging.getLogger("lpl.tokens")
router = APIRouter()
SERVER_CAPS = ["device_tokens"]
LAST_USED_EVERY = 60.0  # seconds: last_used is written at most this often per token
_last_write: Dict[int, float] = {}


def migrate(c) -> None:
    c.execute("""CREATE TABLE IF NOT EXISTS device_tokens (
        id INTEGER PRIMARY KEY,
        agent TEXT NOT NULL,
        name TEXT,
        hash TEXT NOT NULL UNIQUE,   -- SHA-256 (hex) of the token; the token itself is never stored
        created REAL NOT NULL,
        last_used REAL,
        revoked REAL,                -- when it was revoked (NULL = valid)
        refused REAL                 -- the last time the revoked token was still sent (the Devices page says so)
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_device_tokens_agent ON device_tokens(agent)")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


def check(token: str) -> Optional[Dict[str, Any]]:
    """The valid device token with this value, as {"id", "agent"}, or None. Looks the row up by the hash, then compares
    the hashes in constant time. A revoked token that is still sent is noted (refused) for the Devices page."""
    if not token or len(token) > 200:
        return None
    h = digest(token)
    r = db.conn().execute("SELECT id, agent, hash, revoked, refused FROM device_tokens WHERE hash=?", (h,)).fetchone()
    if r is None or not secrets.compare_digest(r["hash"], h):
        return None
    now = time.time()
    if r["revoked"] is not None:
        if now - (r["refused"] or 0) > LAST_USED_EVERY:
            with db.write_lock:
                db.conn().execute("UPDATE device_tokens SET refused=? WHERE id=?", (now, r["id"]))
                db.conn().commit()
            log.info("revoked device token %d (agent %s) was sent: refused", r["id"], r["agent"])
        return None
    if now - _last_write.get(r["id"], 0) > LAST_USED_EVERY:
        _last_write[r["id"]] = now
        with db.write_lock:
            db.conn().execute("UPDATE device_tokens SET last_used=? WHERE id=?", (now, r["id"]))
            db.conn().commit()
    return {"id": r["id"], "agent": r["agent"]}


def _device(request: Request) -> Optional[Dict[str, Any]]:
    return getattr(request.state, "device", None)


def _not_device(request: Request) -> None:
    if _device(request) is not None:
        raise HTTPException(403, "a device key cannot do this; use the password or log in")


def access_of(c, agents: List[dict]) -> None:
    """Adds "access" to each agent of the Devices page: {"kind": "device", "token_id", "since", "last_used"} (own key),
    {"kind": "revoked", "token_id", "revoked", "refused"} (its newest key was revoked and it has no other) or
    {"kind": "password"} (shared password; also every device of a server without a password)."""
    rows = c.execute("SELECT * FROM device_tokens ORDER BY id").fetchall()
    newest: Dict[str, Any] = {}
    for r in rows:
        newest[r["agent"]] = r
    for a in agents:
        r = newest.get(a["id"])
        if r is None or not config.password:
            a["access"] = {"kind": "password"}
        elif r["revoked"] is None:
            a["access"] = {"kind": "device", "token_id": r["id"], "since": r["created"], "last_used": r["last_used"]}
        else:
            a["access"] = {"kind": "revoked", "token_id": r["id"], "revoked": r["revoked"], "refused": r["refused"]}


@router.post("/api/agents/pair")
def pair(request: Request, body: Dict[str, Any] = Body(...)):
    """{"agent": <install id>, "name": <device name>} -> {"token", "token_id"}. The token is shown this once. Needs the
    shared password (header) or the web login; pairing again for the same agent revokes its older tokens."""
    if not config.password:
        return JSONResponse({"error": "no_password"}, status_code=400)
    _not_device(request)
    agent = str(body.get("agent") or "").strip()[:80]
    if not agent:
        raise HTTPException(400, "agent required")
    name = str(body.get("name") or "").strip()[:80] or None
    token = secrets.token_urlsafe(32)
    now = time.time()
    with db.write_lock:
        c = db.conn()
        c.execute("UPDATE device_tokens SET revoked=? WHERE agent=? AND revoked IS NULL", (now, agent))
        cur = c.execute("INSERT INTO device_tokens(agent,name,hash,created) VALUES(?,?,?,?)", (agent, name, digest(token), now))
        c.commit()
    log.info("device token %d issued to agent %s", cur.lastrowid, agent)
    return {"token": token, "token_id": cur.lastrowid}


@router.get("/api/agents/tokens")
def list_tokens(request: Request):
    _not_device(request)
    rows = db.conn().execute("SELECT id, agent, name, created, last_used, revoked, refused FROM device_tokens ORDER BY id").fetchall()
    return {"tokens": [dict(r) for r in rows]}


@router.delete("/api/agents/tokens/{tid}")
def revoke(tid: int, request: Request):
    _not_device(request)
    with db.write_lock:
        c = db.conn()
        r = c.execute("SELECT id, revoked FROM device_tokens WHERE id=?", (tid,)).fetchone()
        if r is None:
            raise HTTPException(404, "no such token")
        if r["revoked"] is None:
            c.execute("UPDATE device_tokens SET revoked=? WHERE id=?", (time.time(), tid))
            c.commit()
            log.info("device token %d revoked", tid)
    return {"ok": True}
