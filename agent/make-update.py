#!/usr/bin/env python3
"""Makes what installed agents update themselves from (docs/agent-self-update.md), run by the agent-windows workflow:

  python make-update.py <commit> <lpl-agent-windows.zip>

writes lpl-agent-files.zip (the agent as plain files: Linux, and Windows with Python) and agent-update.json (version and
checksums) into the current folder."""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ["lpl_agent.py", "darktable/lpl_bridge.lua", "darktable/module-names.json", "darktable/R11-excluded-names.json"]


def entry(p: Path) -> dict:
    return {"name": p.name, "size": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def main(commit: str, windows_zip: str, out: Path = Path(".")) -> dict:
    # a checkout on Windows has CRLF line ends: published, and compared by the agents, with LF
    data = {n: (HERE / n).read_bytes().replace(b"\r\n", b"\n") for n in FILES}
    pack = out / "lpl-agent-files.zip"
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in data.items():
            z.writestr(n, b)
    m = {"version": re.search(rb'^VERSION = "([\d.]+)"', data["lpl_agent.py"], re.M).group(1).decode(), "commit": commit,
         "files": {n: hashlib.sha256(b).hexdigest() for n, b in data.items()},
         "files_zip": entry(pack), "windows_zip": entry(Path(windows_zip))}
    (out / "agent-update.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    return m


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], sys.argv[2]), indent=1))
