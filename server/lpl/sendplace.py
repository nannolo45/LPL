# SPDX-License-Identifier: GPL-3.0-or-later
"""R21: where in LPL a photo was sent from. An edit job's payload may carry `place`, a list of names: a library folder's
path, or a series path down to the frame or strip sent from (["Grecia", "Athens", "Bnw", "02"]). The server makes every
name a safe file name, stores it with the job as given by the web UI, and hands it out only to an app that announced
the `place` cap (an older app gets the job exactly as before). Nothing here imports api.py.

Also which series a photo is in now (`series_places`): an app shows a photo in the folder of every series it belongs to,
however it was sent (docs/send-place-r21.md)."""
import re
from typing import Any, Dict, List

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


def series_places(c, ids: List[int]) -> Dict[int, List[List[str]]]:
    """For each photo the places of all series it is in, as an edit job sent from that series names them
    ([["Grecia", "Athens", "Bnw", "02"], ["Lake walk"]]); [] for a photo in no series."""
    from . import series
    out: Dict[int, List[List[str]]] = {i: [] for i in ids}
    names: Dict[int, List[str]] = {}
    for k in range(0, len(ids), 500):
        part = ids[k:k + 500]
        for r in c.execute("SELECT si.photo_id, s.id, s.name, s.folder_id FROM series_items si JOIN series s ON s.id=si.series_id "
                           "WHERE si.photo_id IN (%s) ORDER BY si.photo_id, s.id" % ",".join("?" * len(part)), part).fetchall():
            if r["id"] not in names:
                path = [f["name"] for f in series.folder_path(c, r["folder_id"])] + [r["name"]]
                # a "/" in a name makes two parts, as in the web UI's nested names (stripedit.ts placeNames)
                names[r["id"]] = clean_place([x for n in path for x in n.split("/")])
            if names[r["id"]] and names[r["id"]] not in out[r["photo_id"]]:
                out[r["photo_id"]].append(names[r["id"]])
    return out
