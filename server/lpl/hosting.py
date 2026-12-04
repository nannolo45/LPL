# SPDX-License-Identifier: GPL-3.0-or-later
"""Host mode (LPL_MODE=host): a PC without a NAS hosts its own photo folders for its other devices.

The server is the NAS server, unchanged: every endpoint the web app, the PC agents and the darktable phone app use
behaves as on a NAS. What differs:
- the photo folders are the PC's own (several, like the local library: scanner.roots());
- the agent running on that PC (LPL_HOST_AGENT) never gets copies of the host's photos: its edit and open jobs open
  darktable on the originals in place (localedit, the same bridge as the local library), and when a phone or another
  PC posts an XMP, darktable on the host is told to re-read it;
- it listens on the network only with a password (check_bind), and the folder settings answer only on the PC itself.
See docs/host-from-pc.md."""
import ipaddress
import json
import logging
import os
import shutil
import socket
import subprocess
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Request

from .config import config

log = logging.getLogger("lpl.host")
router = APIRouter()

LOOPBACK_NAMES = {"127.0.0.1", "::1", "localhost"}
FORWARD_HEADERS = ("x-forwarded-for", "forwarded", "x-forwarded-host", "tailscale-user-login")
TAILNET = ipaddress.ip_network("100.64.0.0/10")


def is_loopback_host(host: str) -> bool:
    host = (host or "").strip().strip("[]")
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_bind(host: str, password: str) -> None:
    """Host mode never listens beyond this PC without a password."""
    if not is_loopback_host(host) and not (password or "").strip():
        raise SystemExit("LightPhotoLibrary host mode: a password is required to listen on %s (the network). "
                         "Set one, or listen on 127.0.0.1 only." % (host or "all interfaces"))


def is_loopback(request: Request) -> bool:
    """A request made on the hosting PC itself, not through a proxy on it (tailscale serve, a reverse proxy)."""
    if any(h in request.headers for h in FORWARD_HEADERS):
        return False
    return bool(request.client) and is_loopback_host(request.client.host)


# ---------------------------------------------------------------- darktable on the hosting PC
def in_place(kind: str, payload: dict) -> str:
    """A job for the hosting PC itself. edit / open: darktable opens the originals where they are."""
    from . import localedit
    if kind in ("edit", "open"):
        try:
            return localedit.open_photos(payload.get("ids") or [])
        except Exception as e:
            log.warning("opening in darktable on this PC failed: %s", e)
            return "Could not open darktable on this PC: %s" % e
    return "Nothing to do: this PC edits its own photos in place."


def reload_in_darktable(img: Path) -> None:
    """An XMP arrived from another device: if darktable on this PC is running with the bridge, it re-reads it (an
    open image would otherwise keep its old history and write it back on the next change)."""
    from . import localedit
    try:
        if localedit.bridge_alive():
            localedit._queue("reload", img)
            localedit.flush()
    except Exception as e:  # pragma: no cover
        log.warning("reload in darktable: %s", e)


# ---------------------------------------------------------------- where the phone finds this PC
def _primary_ip() -> Optional[str]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # no packet is sent: only picks the interface of the default route
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _tailscale_exe() -> Optional[str]:
    exe = shutil.which("tailscale")
    if exe:
        return exe
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
            p = Path(base) / "Tailscale" / "tailscale.exe"
            if base and p.is_file():
                return str(p)
    return None


def _tailscale() -> dict:
    """{"ips": [...], "name": "pc.tailnet.ts.net"} from the tailscale program, if installed and signed in."""
    exe = _tailscale_exe()
    if not exe:
        return {}
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=3,
                             creationflags=0x08000000 if os.name == "nt" else 0)
        me = json.loads(out.stdout or "{}").get("Self") or {}
        return {"ips": [ip for ip in me.get("TailscaleIPs") or [] if ":" not in ip],
                "name": (me.get("DNSName") or "").rstrip(".")}
    except Exception:
        return {}


def addresses(port: int) -> List[dict]:
    """[{kind: "lan" | "tailscale", url}] of this PC, the addresses to give a phone."""
    ips = set()
    p = _primary_ip()
    if p:
        ips.add(p)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    ts = _tailscale()
    ips.update(ts.get("ips") or [])
    out = []
    for ip in sorted(ips):
        a = ipaddress.ip_address(ip)
        if a.is_loopback or a.is_link_local:
            continue
        kind = "tailscale" if a in TAILNET else "lan"
        out.append({"kind": kind, "url": "http://%s:%d" % (ip, port)})
    if ts.get("name"):
        out.append({"kind": "tailscale", "url": "http://%s:%d" % (ts["name"], port)})
    out.sort(key=lambda d: (d["kind"] != "lan", d["url"]))
    return out


def qr_svg(text: str) -> Optional[str]:
    """The address as a QR code (SVG), for the phone's camera. None without segno or on any failure."""
    try:
        import io
        import segno
        buf = io.BytesIO()
        segno.make(text, error="m").save(buf, kind="svg", scale=4, border=2, dark="#000", light="#fff", xmldecl=False)
        return buf.getvalue().decode("utf-8")
    except Exception:
        return None


@router.get("/api/host")
def host_info(request: Request):
    """Settings › Devices & library: how the other devices reach this PC. Only in host mode."""
    if not config.host:
        return {"hosting": False}
    port = int(os.environ.get("PORT", "8080"))
    bind = os.environ.get("HOST", "0.0.0.0")
    addrs = [] if is_loopback_host(bind) else addresses(port)
    for a in addrs:
        a["qr"] = qr_svg(a["url"])
    return {"hosting": True, "bind": bind, "port": port, "addresses": addrs, "password": bool(config.password),
            "on_this_pc": is_loopback(request), "host_agent": config.host_agent}
