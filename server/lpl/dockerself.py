# SPDX-License-Identifier: GPL-3.0-or-later
"""LPL's own container, through Docker's API (docs/self-update.md). Python's standard library only: the swap below
runs in a short-lived helper container started from the NEW image, while LPL's container is stopped.

The NAS's docker-compose.yml lends LPL the Docker socket (/var/run/docker.sock). With it LPL can:
  - find its own container and the image it runs, and ask the registry whether the tag (ghcr.io/nannolo45/lpl:latest)
    now points at a newer build;
  - pull that build;
  - start a helper container from it ("<name>-updater", removed when it ends) that stops LPL's container, creates a
    new one with exactly the same settings (ports, folders, environment, user, restart policy, the Docker app's own
    labels, networks) from the new image, starts it and checks it stays up. If the new one doesn't, the old one is
    put back and started again. The outcome goes to <data>/self-update.json, which the new server reads.

Only what the image itself set is left to the new image (its environment variables, command, labels, health check):
what the old image set is told apart from what the compose file set by comparing with the old image."""
import http.client
import json
import os
import re
import socket
import sys
import time
import urllib.parse
from typing import Any, Dict, Iterator, List, Optional, Tuple

SOCK = "/var/run/docker.sock"
HELPER_LABEL = "lpl.self-update"
RESULT_FILE = "self-update.json"


def sock_path() -> str:
    h = os.environ.get("DOCKER_HOST", "")
    if h.startswith("unix://"):
        return h[len("unix://"):]
    return os.environ.get("LPL_DOCKER_SOCK") or SOCK


class DockerError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class _UnixConn(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._path)
        self.sock = self.raw = s  # raw: kept after http.client hands the socket to a response that reads to the end


class Docker:
    """The few Engine API calls LPL needs. Unversioned paths: the daemon answers in its own API version."""

    def __init__(self, path: Optional[str] = None, timeout: float = 60):
        self.path = path or sock_path()
        self.timeout = timeout
        self._streaming: Optional[http.client.HTTPConnection] = None

    def abort(self) -> None:
        """Stop a stream from another thread (Stop in Settings): closing the connection also makes Docker give up
        the pull."""
        c = self._streaming
        s = getattr(c, "raw", None)
        if s is not None:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _open(self, method: str, url: str, body: Any = None, timeout: Optional[float] = None):
        c = _UnixConn(self.path, self.timeout if timeout is None else timeout)
        data = None if body is None else json.dumps(body).encode()
        c.request(method, url, body=data, headers={"Content-Type": "application/json"} if data is not None else {})
        r = c.getresponse()
        if r.status >= 400:
            raw = r.read()
            c.close()
            try:
                msg = json.loads(raw).get("message") or raw.decode(errors="replace")
            except (ValueError, AttributeError):
                msg = raw.decode(errors="replace")
            raise DockerError(r.status, msg.strip() or ("HTTP %d" % r.status))
        return c, r

    def call(self, method: str, url: str, body: Any = None, timeout: Optional[float] = None) -> Any:
        c, r = self._open(method, url, body, timeout)
        try:
            raw = r.read()
        finally:
            c.close()
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return raw.decode(errors="replace")

    def stream(self, method: str, url: str, timeout: float = 300) -> Iterator[Dict[str, Any]]:
        """A call that answers with one JSON object per line (image pull). timeout: the longest silence (Docker
        reports progress all the time, so a silent pull has stalled)."""
        c, r = self._open(method, url, None, timeout)
        self._streaming = c
        try:
            buf = b""
            while True:
                chunk = r.read1(65536) if hasattr(r, "read1") else r.read(65536)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if line.strip():
                        try:
                            yield json.loads(line)
                        except ValueError:
                            pass
            if buf.strip():
                try:
                    yield json.loads(buf)
                except ValueError:
                    pass
        finally:
            self._streaming = None
            c.close()

    # -- the calls
    def ping(self) -> bool:
        return self.call("GET", "/_ping", timeout=5) == "OK"

    def container(self, ref: str) -> Dict[str, Any]:
        return self.call("GET", "/containers/%s/json" % q(ref))

    def image(self, ref: str) -> Dict[str, Any]:
        return self.call("GET", "/images/%s/json" % q(ref))

    def remote_digest(self, ref: str) -> str:
        """The digest the registry has for the tag now (the multi-platform index for LPL's image)."""
        d = self.call("GET", "/distribution/%s/json" % q(ref), timeout=60)
        return (d.get("Descriptor") or {}).get("digest") or ""

    def pull(self, ref: str) -> Iterator[Dict[str, Any]]:
        repo, tag = split_ref(ref)
        return self.stream("POST", "/images/create?" + urllib.parse.urlencode({"fromImage": repo, "tag": tag}))

    def create(self, name: Optional[str], body: Dict[str, Any]) -> str:
        url = "/containers/create" + ("?" + urllib.parse.urlencode({"name": name}) if name else "")
        return self.call("POST", url, body)["Id"]

    def start(self, ref: str) -> None:
        self.call("POST", "/containers/%s/start" % q(ref))

    def stop(self, ref: str, t: int = 30) -> None:
        try:
            self.call("POST", "/containers/%s/stop?t=%d" % (q(ref), t), timeout=t + 30)
        except DockerError as e:
            if e.status != 304:  # already stopped
                raise

    def rename(self, ref: str, name: str) -> None:
        self.call("POST", "/containers/%s/rename?%s" % (q(ref), urllib.parse.urlencode({"name": name})))

    def remove(self, ref: str, force: bool = False) -> None:
        self.call("DELETE", "/containers/%s?force=%s" % (q(ref), "true" if force else "false"))

    def remove_image(self, ref: str) -> None:
        self.call("DELETE", "/images/%s" % q(ref))

    def connect(self, network: str, container: str, endpoint: Dict[str, Any]) -> None:
        self.call("POST", "/networks/%s/connect" % q(network), {"Container": container, "EndpointConfig": endpoint})

    def logs(self, ref: str, tail: int = 30) -> str:
        c, r = self._open("GET", "/containers/%s/logs?stdout=1&stderr=1&tail=%d" % (q(ref), tail))
        try:
            raw = r.read()
        finally:
            c.close()
        return demux(raw)


def q(s: str) -> str:
    return urllib.parse.quote(s, safe="")


def demux(raw: bytes) -> str:
    """Docker's log stream for a container without a TTY: 8-byte frame headers before each chunk."""
    out, i = [], 0
    while i + 8 <= len(raw) and raw[i] in (0, 1, 2) and raw[i + 1:i + 4] == b"\0\0\0":
        n = int.from_bytes(raw[i + 4:i + 8], "big")
        out.append(raw[i + 8:i + 8 + n])
        i += 8 + n
    if i < len(raw):
        out.append(raw[i:])
    return b"".join(out).decode(errors="replace")


def split_ref(ref: str) -> Tuple[str, str]:
    """ghcr.io/nannolo45/lpl:latest → (ghcr.io/nannolo45/lpl, latest). A port in the registry is not a tag."""
    ref = ref.split("@", 1)[0]
    slash = ref.rfind("/")
    colon = ref.rfind(":")
    if colon > slash:
        return ref[:colon], ref[colon + 1:]
    return ref, "latest"


_CID = re.compile(r"/(?:docker/)?containers/([0-9a-f]{64})/")


def own_container_id() -> Optional[str]:
    """This container's id: Docker mounts /etc/hostname, /etc/hosts and /etc/resolv.conf from a folder named after it."""
    try:
        with open("/proc/self/mountinfo") as f:
            for line in f:
                m = _CID.search(line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def find_self(d: Docker) -> Dict[str, Any]:
    """LPL's own container. LPL_CONTAINER names it when Docker's folders aren't visible (an unusual runtime)."""
    tried = []
    for ref in (os.environ.get("LPL_CONTAINER"), own_container_id(), socket.gethostname()):
        if not ref or ref in tried:
            continue
        tried.append(ref)
        try:
            return d.container(ref)
        except DockerError as e:
            if e.status != 404:
                raise
    raise DockerError(404, "LPL could not find its own container (tried %s). Set LPL_CONTAINER to its name." %
                      ", ".join(tried or ["nothing"]))


# ---------------------------------------------------------------- the new container's settings
def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def new_container_body(old: Dict[str, Any], old_image: Dict[str, Any]) -> Dict[str, Any]:
    """The create body for the same container from the new image: the old container's settings without those that
    only came from the old image, so the new image's own (VERSION, PATH, the command, labels…) take their place."""
    cfg = dict(old.get("Config") or {})
    img = old_image.get("Config") or {}
    cfg.pop("Image", None)
    img_env = set(img.get("Env") or [])
    cfg["Env"] = [e for e in (cfg.get("Env") or []) if e not in img_env]
    for k in ("Cmd", "Entrypoint", "Healthcheck", "WorkingDir", "ExposedPorts", "Volumes", "StopSignal", "Shell",
              "OnBuild"):
        if k in cfg and (cfg[k] in (None, "", [], {}) or _same(cfg[k], img.get(k))):
            cfg.pop(k)
    img_labels = img.get("Labels") or {}
    cfg["Labels"] = {k: v for k, v in (cfg.get("Labels") or {}).items() if img_labels.get(k) != v}
    if cfg.get("Hostname") == (old.get("Id") or "")[:12]:  # made up by Docker from the id: the new one gets its own
        cfg.pop("Hostname")
    cfg["Image"] = (old.get("Config") or {}).get("Image") or old.get("Image")
    host = dict(old.get("HostConfig") or {})
    # volumes that only the image declared (no name in the compose file) would be new and empty: keep the old ones
    binds = list(host.get("Binds") or [])
    named = {b.split(":")[1] for b in binds if ":" in b} | {m.get("Target") for m in host.get("Mounts") or []}
    for m in old.get("Mounts") or []:
        if m.get("Type") == "volume" and m.get("Destination") not in named and m.get("Name"):
            binds.append("%s:%s%s" % (m["Name"], m["Destination"], "" if m.get("RW", True) else ":ro"))
    if binds:
        host["Binds"] = binds
    cfg["HostConfig"] = host
    nets = ((old.get("NetworkSettings") or {}).get("Networks") or {})
    mode = host.get("NetworkMode") or "default"
    first = mode if mode in nets else None
    if first:
        cfg["NetworkingConfig"] = {"EndpointsConfig": {first: endpoint(nets[first], old)}}
    return cfg


def endpoint(n: Dict[str, Any], old: Dict[str, Any]) -> Dict[str, Any]:
    short = (old.get("Id") or "")[:12]
    e: Dict[str, Any] = {}
    aliases = [a for a in (n.get("Aliases") or []) if a != short]
    if aliases:
        e["Aliases"] = aliases
    if n.get("IPAMConfig"):
        e["IPAMConfig"] = n["IPAMConfig"]
    if n.get("Links"):
        e["Links"] = n["Links"]
    if n.get("DriverOpts"):
        e["DriverOpts"] = n["DriverOpts"]
    if n.get("MacAddress") and (old.get("Config") or {}).get("MacAddress"):
        e["MacAddress"] = n["MacAddress"]
    return e


def extra_networks(old: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    nets = ((old.get("NetworkSettings") or {}).get("Networks") or {})
    mode = (old.get("HostConfig") or {}).get("NetworkMode") or "default"
    if mode in ("host", "none") or mode.startswith("container:"):
        return []
    return [(n, endpoint(v, old)) for n, v in nets.items() if n != mode]


def helper_body(old: Dict[str, Any], new_image: str, data_dir: str) -> Dict[str, Any]:
    """The helper container: the new image, LPL's user and groups (so it may use the socket), the same folders (for
    the socket and <data>), no network, removed when it ends."""
    host = old.get("HostConfig") or {}
    keep = {k: host[k] for k in ("Binds", "Mounts", "GroupAdd", "SecurityOpt", "Privileged") if host.get(k)}
    env = ["DATA_DIR=" + data_dir, "PYTHONPATH=/app"]
    for e in (old.get("Config") or {}).get("Env") or []:
        if e.startswith(("DOCKER_HOST=", "LPL_DOCKER_SOCK=")):
            env.append(e)
    return {"Image": new_image, "User": (old.get("Config") or {}).get("User") or "",
            "Entrypoint": ["python", "-m", "lpl.dockerself"], "Cmd": ["swap", old["Id"]],
            "Env": env, "Labels": {HELPER_LABEL: "helper"}, "WorkingDir": "/app", "Healthcheck": {"Test": ["NONE"]},
            "HostConfig": {**keep, "AutoRemove": True, "NetworkMode": "none", "RestartPolicy": {"Name": "no"}}}


# ---------------------------------------------------------------- the swap (runs in the helper)
def write_result(data_dir: str, result: Dict[str, Any]) -> None:
    p = os.path.join(data_dir, RESULT_FILE)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(result, f)
    os.replace(tmp, p)


def wait_up(d: Docker, cid: str, settle: float = 20, limit: float = 180, sleep=time.sleep) -> Optional[str]:
    """None when the new container stays up: running, not restarting, for `settle` seconds; and, if the image has a
    health check, not unhealthy (and healthy, if that comes within `limit`). Otherwise why not."""
    t0 = time.monotonic()
    up_since = None
    while True:
        st = d.container(cid).get("State") or {}
        health = (st.get("Health") or {}).get("Status")
        if st.get("Status") in ("exited", "dead") or st.get("Restarting"):
            return "the new container stopped (exit code %s)" % st.get("ExitCode")
        if health == "unhealthy":
            return "the new container is unhealthy"
        if st.get("Running"):
            up_since = up_since or time.monotonic()
            if health == "healthy":
                return None
            if time.monotonic() - up_since >= settle and (health is None or time.monotonic() - t0 >= limit):
                return None
        if time.monotonic() - t0 > limit + settle:
            return "the new container did not start"
        sleep(2)


def swap(d: Docker, old_id: str, data_dir: str, settle: float = 20, limit: float = 180, log=print) -> Dict[str, Any]:
    old = d.container(old_id)
    name = (old.get("Name") or "").lstrip("/")
    old_image = d.image(old["Image"])
    body = new_container_body(old, old_image)
    new_image = d.image(body["Image"])
    res: Dict[str, Any] = {"ts": time.time(), "from_image": old["Image"], "to_image": new_image.get("Id"),
                           "from": image_build(old_image), "to": image_build(new_image)}
    if new_image.get("Id") == old["Image"]:
        res.update(ok=True, note="already on the newest image")
        write_result(data_dir, res)
        return res
    backup = "%s-old-%d" % (name, int(time.time()))
    log("stopping %s" % name)
    d.stop(old_id, 30)
    d.rename(old_id, backup)
    new_id = None
    try:
        new_id = d.create(name, body)
        for net, ep in extra_networks(old):
            d.connect(net, new_id, ep)
        d.start(new_id)
        log("started %s from %s, waiting for it to settle" % (name, (new_image.get("Id") or "")[:19]))
        why = wait_up(d, new_id, settle, limit)
        if why:
            raise RuntimeError(why)
    except Exception as e:  # noqa: BLE001  the old container comes back
        log("update failed: %s; putting the old container back" % e)
        res.update(ok=False, error=str(e))
        if new_id:
            try:
                res["log"] = d.logs(new_id, 40)[-4000:]
            except Exception:  # noqa: BLE001
                pass
            try:
                d.remove(new_id, force=True)
            except Exception as e2:  # noqa: BLE001
                log("could not remove the new container: %s" % e2)
        d.rename(old_id, name)
        d.start(old_id)
        write_result(data_dir, res)
        return res
    log("the new container is up: removing the old one")
    try:
        d.remove(old_id, force=True)
    except Exception as e:  # noqa: BLE001
        res["note"] = "the old container %s is still there: %s" % (backup, e)
    try:  # the old image, unless something else uses it (then Docker refuses, which is fine)
        d.remove_image(old["Image"])
    except Exception:  # noqa: BLE001
        pass
    res.update(ok=True)
    write_result(data_dir, res)
    return res


def image_build(img: Dict[str, Any]) -> Dict[str, str]:
    """Which LPL build an image is: the labels GitHub's build adds (commit, date), else its id."""
    lab = (img.get("Config") or {}).get("Labels") or {}
    sha = lab.get("org.opencontainers.image.revision") or ""
    return {"sha": sha[:7], "date": lab.get("org.opencontainers.image.created") or img.get("Created") or ""}


def main(argv: List[str]) -> int:
    if len(argv) >= 2 and argv[0] == "swap":
        data_dir = os.environ.get("DATA_DIR", "/data")
        time.sleep(float(os.environ.get("LPL_SWAP_DELAY", "2")))  # let LPL answer the request that started this
        try:
            res = swap(Docker(), argv[1], data_dir, settle=float(os.environ.get("LPL_SWAP_SETTLE", "20")))
        except Exception as e:  # noqa: BLE001
            print("update failed before the swap: %s" % e, flush=True)
            try:
                write_result(data_dir, {"ts": time.time(), "ok": False, "error": str(e)})
            except OSError:
                pass
            return 1
        print(json.dumps(res), flush=True)
        return 0 if res.get("ok") else 1
    print("usage: python -m lpl.dockerself swap <container id>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
