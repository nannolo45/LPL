"""Entry point: python -m lpl.main"""
import logging
import os

import uvicorn

from . import api, db, scanner
from .config import config


def check_writable() -> None:
    log = logging.getLogger("lpl")
    probe = config.data_dir / ".lpl-write-test"
    try:
        config.data_dir.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok")
        probe.unlink()
    except OSError as e:
        log.error("Cannot write to the data folder %s (%s). Running as uid %s. The folder probably belongs to root: "
                  "create it yourself before starting the container, or change its owner to this user.",
                  config.data_dir, e, os.getuid() if hasattr(os, "getuid") else "?")
        raise SystemExit(1)
    if config.multi_root:
        return
    if not config.photo_root.is_dir():
        log.error("Photo folder %s not found: check the volume line in docker-compose.yml.", config.photo_root)
    elif not os.access(config.photo_root, os.W_OK):
        log.warning("Photo folder %s is read-only for this user: ratings, labels and tags can't be written to .xmp files. "
                    "Give the user read & write permission on the shared folder.", config.photo_root)


def create_app():
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(name)s %(levelname)s %(message)s")
    check_writable()
    db.init()
    if config.host:
        from . import scanner as sc
        import json
        seen = json.loads(db.get_setting("host_roots_seen", "[]"))
        for r in config.host_roots:  # the folders chosen in the agent's setup, each added once (removable later)
            if r in seen:
                continue
            try:
                sc.add_root(r)
                seen.append(r)
            except ValueError as e:
                if "already" in str(e):
                    seen.append(r)
                else:
                    logging.getLogger("lpl").warning("photo folder %s", e)
        db.set_setting("host_roots_seen", json.dumps(seen))
    from . import series
    series.resync_nested_once()
    api.mount_web()
    if os.environ.get("LPL_NO_SCAN") != "1":
        scanner.start_background()
        from . import autotag
        autotag.start_background()
        from . import nasworker  # the NAS as a worker (docs/nas-worker.md)
        nasworker.start_background()
        from . import autorender  # new edits rendered on a chosen device whenever it is online
        autorender.start_background()
        from . import selfupdate  # checks for a newer image every 6 h; reports the last update (docs/self-update.md)
        selfupdate.start_background()
    if config.multi_root:  # darktable on this PC edits the photos in place
        from . import localedit
        localedit.start_background()
    return api.app


def run():
    host = os.environ.get("HOST", "0.0.0.0")
    if config.host:
        from .hosting import check_bind
        check_bind(host, config.password)
    app = create_app()
    uvicorn.run(app, host=host, port=int(os.environ.get("PORT", "8080")),
                log_level=os.environ.get("LOG_LEVEL", "info").lower(), proxy_headers=True)


if __name__ == "__main__":
    run()
