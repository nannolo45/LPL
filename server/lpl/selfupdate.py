# SPDX-License-Identifier: GPL-3.0-or-later
"""Update LPL from inside the app (docs/self-update.md): Settings, at the bottom, "Update now".

The server asks Docker (through the socket the compose file lends it, see dockerself.py) whether the registry has a
newer build of its image, every 6 hours and when asked; pulls it; then starts the helper that swaps the container. The
page waits for the server to come back with the new build and reloads. The outcome (and, if the new container did not
stay up, why and its last log lines) is in the bell and in Settings.

LPL_SELF_UPDATE=0 turns it off (no checks, no button)."""
import logging
import os
import threading
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException

from . import db, dockerself
from .config import config

log = logging.getLogger("lpl.update")
router = APIRouter()
CHECK_EVERY = 6 * 3600
HELPER_SUFFIX = "-updater"

_lock = threading.Lock()
_pulling: Optional[dockerself.Docker] = None  # the connection of the pull under way, for Stop
_stop = threading.Event()
_state: Dict[str, Any] = {"phase": "idle", "checked": None, "update": None, "remote": None, "error": None,
                          "progress": None, "downloaded": False, "next": None}


def enabled() -> bool:
    return os.environ.get("LPL_SELF_UPDATE", "1") != "0"


def in_docker() -> bool:
    return os.path.exists("/.dockerenv") or dockerself.own_container_id() is not None or bool(os.environ.get("LPL_CONTAINER"))


def access() -> Dict[str, Any]:
    """Can LPL use Docker? reason: None (yes), "off", "not_docker", "no_socket" (the compose file doesn't lend it),
    "no_permission" (it does, but LPL's user isn't in the socket's group: gid says which group to add)."""
    if not enabled():
        return {"reason": "off"}
    path = dockerself.sock_path()
    if not os.path.exists(path):
        return {"reason": "no_socket" if in_docker() else "not_docker", "socket": path}
    if not os.access(path, os.R_OK | os.W_OK):
        try:
            gid: Optional[int] = os.stat(path).st_gid
        except OSError:
            gid = None
        return {"reason": "no_permission", "socket": path, "gid": gid, "uid": os.getuid() if hasattr(os, "getuid") else None}
    return {"reason": None, "socket": path}


def read_result() -> Optional[Dict[str, Any]]:
    import json
    try:
        with open(config.data_dir / dockerself.RESULT_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _set(**kw: Any) -> None:
    with _lock:
        _state.update(kw)


def info() -> Dict[str, Any]:
    from .api import build_info
    a = access()
    with _lock:
        st = dict(_state)
    return {**st, **a, "available": a["reason"] is None, "current": build_info(), "last": read_result()}


def check(notify: bool = True) -> Dict[str, Any]:
    """Ask the registry. update: the tag points at another build than the one running."""
    a = access()
    if a["reason"]:
        raise HTTPException(409, a["reason"])
    if _state["phase"] in ("pulling", "restarting"):
        return info()
    _set(phase="checking", error=None)
    try:
        d = dockerself.Docker()
        me = dockerself.find_self(d)
        ref = (me.get("Config") or {}).get("Image") or ""
        if "@sha256:" in ref:
            raise RuntimeError("the compose file pins the image to one build (%s): put a tag such as :latest there" % ref)
        mine = d.image(me["Image"])
        try:
            local = d.image(ref)
        except dockerself.DockerError:
            local = {}
        newer_here = bool(local.get("Id")) and local.get("Id") != me["Image"]  # pulled already, not running yet
        try:
            remote = d.remote_digest(ref)
        except dockerself.DockerError:
            if not newer_here:
                raise
            remote = local["Id"]  # the registry can't be reached, but the newer image is already on the NAS
        have = not newer_here and any(r.endswith("@" + remote) for r in mine.get("RepoDigests") or [])
        downloaded = newer_here
        _set(phase="idle", checked=time.time(), update=not have, remote=remote, downloaded=downloaded, image=ref,
             container=(me.get("Name") or "").lstrip("/"))
        if not have and notify and db.get_setting("update_notified") != remote:
            from . import notices
            notices.add("update", "A new version of LPL is ready to install: Settings, at the bottom, “Update now”.")
            db.set_setting("update_notified", remote)
    except Exception as e:  # noqa: BLE001
        log.warning("update check: %s", e)
        _set(phase="idle", checked=time.time(), error="Could not check for updates: %s" % e)
    return info()


def short_error(e: Any) -> str:
    """Docker's pull errors carry whole signed URLs: keep only their host, and the start of a long message."""
    import re
    m = re.sub(r'"?https?://([^/\s"]+)[^\s"]*"?', r"\1", str(e)).strip()
    return m if len(m) <= 300 else m[:300] + "…"


def _progress(ev: Dict[str, Any], layers: Dict[str, Any]) -> Optional[Dict[str, int]]:
    lid, det = ev.get("id"), ev.get("progressDetail") or {}
    st = ev.get("status") or ""
    if lid and det.get("total") and st.startswith("Downloading"):
        layers[lid] = (det.get("current") or 0, det["total"])
    elif lid and st in ("Download complete", "Pull complete", "Already exists") and lid in layers:
        layers[lid] = (layers[lid][1], layers[lid][1])
    if not layers:
        return None
    return {"done": sum(c for c, _ in layers.values()), "total": sum(t for _, t in layers.values())}


def _run() -> None:
    global _pulling
    d = dockerself.Docker()
    _pulling = d
    try:
        me = dockerself.find_self(d)
        ref = (me.get("Config") or {}).get("Image") or ""
        _set(phase="pulling", progress=None, error=None)
        layers: Dict[str, Any] = {}
        try:
            for ev in d.pull(ref):
                if _stop.is_set():
                    break
                if ev.get("error"):
                    raise RuntimeError(ev.get("error"))
                p = _progress(ev, layers)
                if p:
                    _set(progress=p)
        except (RuntimeError, dockerself.DockerError) as e:
            try:  # the registry can't be reached, but a newer image is already on the NAS (pulled by hand): use it
                if d.image(ref).get("Id") == me["Image"]:
                    raise e
            except dockerself.DockerError:
                raise e
            log.info("update: pull failed (%s), using the newer image already here", e)
        _pulling = None
        if _stop.is_set():
            raise InterruptedError
        new = d.image(ref)
        if new.get("Id") == me["Image"]:
            _set(phase="idle", update=False, downloaded=False, progress=None, checked=time.time())
            return
        name = (me.get("Name") or "").lstrip("/") + HELPER_SUFFIX
        try:  # a helper left from an earlier try
            d.remove(name, force=True)
        except dockerself.DockerError:
            pass
        hid = d.create(name, dockerself.helper_body(me, new["Id"], str(config.data_dir)))
        _set(phase="restarting", progress=None, to=dockerself.image_build(new))
        log.info("update: %s pulled, helper %s swaps the container", new.get("Id"), name)
        d.start(hid)
    except Exception as e:  # noqa: BLE001
        if _stop.is_set():
            log.info("update stopped while downloading")
            _set(phase="idle", error=None, progress=None, stopped=time.time())
        else:
            log.warning("update: %s", e)
            msg = "the download stalled (nothing for 5 minutes)" if isinstance(e, (TimeoutError, OSError)) and "timed out" in str(e) else short_error(e)
            _set(phase="failed", error=msg, progress=None)
    finally:
        _pulling = None


def start() -> Dict[str, Any]:
    a = access()
    if a["reason"]:
        raise HTTPException(409, a["reason"])
    with _lock:
        if _state["phase"] in ("pulling", "restarting"):
            raise HTTPException(409, "An update is already running")
        _state.update(phase="pulling", error=None, progress=None, stopped=None)
    _stop.clear()
    threading.Thread(target=_run, name="self-update", daemon=True).start()
    return info()


def stop() -> Dict[str, Any]:
    """Stop the download (Stop in Settings): the running LPL is untouched. Once the swap has started it can't be
    stopped: it ends on its own within about 4 minutes, with the new or the old container running."""
    with _lock:
        phase = _state["phase"]
    if phase == "restarting":
        raise HTTPException(409, "LPL is already restarting with the new version: it can't be stopped now")
    if phase != "pulling":
        return info()
    _stop.set()
    d = _pulling
    if d is not None:
        d.abort()
    for _ in range(50):  # the pull thread notices within a moment
        if _state["phase"] != "pulling":
            break
        time.sleep(0.1)
    return info()


def report_last() -> None:
    """After a swap, the new (or the restored) server says what happened in the bell, once."""
    r = read_result()
    if not r or r.get("reported"):
        return
    from . import notices
    if r.get("ok"):
        to = (r.get("to") or {}).get("sha")
        notices.add("update", "LPL was updated%s." % (" to " + to if to else ""))
    else:
        notices.add("update", "The LPL update did not work, so the old version was started again: %s." % r.get("error"),
                    level="error")
    r["reported"] = True
    try:
        dockerself.write_result(str(config.data_dir), r)
    except OSError:
        pass


def start_background() -> None:
    if not enabled():
        return

    def loop():
        # the helper writes its outcome only once this new server has stayed up a while: look again every 30 s
        next_check = time.time() + 60
        while True:
            try:
                report_last()
                if time.time() >= next_check:
                    next_check = time.time() + CHECK_EVERY
                    if access()["reason"] is None:
                        check()
            except Exception:  # noqa: BLE001
                log.exception("update check")
            time.sleep(30)
    threading.Thread(target=loop, name="update-check", daemon=True).start()


@router.get("/api/update")
def get_update():
    return info()


@router.post("/api/update/check")
def post_check():
    return check(notify=False)


@router.post("/api/update/start")
def post_start():
    return start()


@router.post("/api/update/stop")
def post_stop():
    return stop()
