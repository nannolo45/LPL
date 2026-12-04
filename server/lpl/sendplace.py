# SPDX-License-Identifier: GPL-3.0-or-later
"""R21: where in LPL a photo was sent from. An edit job's payload may carry `place`, a list of names: a library folder's
path, or a series path down to the frame or strip sent from (["Grecia", "Athens", "Bnw", "02"]). The server makes every
name a safe file name, stores it with the job as given by the web UI, and hands it out only to an app that announced
the `place` cap (an older app gets the job exactly as before). Nothing here imports api.py."""
import re
from typing import Any, List

SERVER_CAPS = ["place"]
MAX_PARTS = 12
MAX_PART = 80
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def clean_name(name: Any) -> str:
    """One name as a safe file name: separators and characters Android's file systems refuse become `_`; empty, `.` and
    `..` give ''."""
    n = _UNSAFE.sub("_", str(name)).strip().rstrip(".").strip()[:MAX_PART].strip()
    return "" if n in ("", ".", "..") else n


def clean_place(place: Any) -> List[str]:
    """The cleaned names (empty ones dropped, at most MAX_PARTS); [] for anything that is not a list of names."""
    if not isinstance(place, list):
        return []
    return [n for n in (clean_name(p) for p in place if isinstance(p, (str, int))) if n][:MAX_PARTS]
