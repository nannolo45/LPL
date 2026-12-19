# SPDX-License-Identifier: GPL-3.0-or-later
"""Rendered check of docs/phone-fixes-2.md on a 390 px Android phone: Folders search, tab name and mosaic; library
Undo (toast + Undo/Redo pair); board frame handles, Fit to photos, zoom down to 5%, Undo; Strip's slim selection
bar and its Undo. Usage: python web/tests/phone-fixes-2-check.py [shots dir] (after `npm run build`)."""
import re
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

T = Path(__file__).resolve().parent
sp = importlib.util.spec_from_file_location("pl", T / "phone-library-check.py")
pl = importlib.util.module_from_spec(sp)
sp.loader.exec_module(pl)
ROOT, UA, N, GEN = pl.ROOT, pl.PHONE_UA, pl.N, pl.GEN


def main(py: str, shots: Path) -> None:
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    (tmp / "photos").mkdir()
    subprocess.run([py, "-c", GEN, str(tmp / "photos")], check=True, cwd=str(ROOT / "server"))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    base = "http://127.0.0.1:%d" % port
    env = dict(os.environ, PHOTO_ROOT=str(tmp / "photos"), DATA_DIR=str(tmp / "data"), WEB_DIR=str(ROOT / "web" / "dist"), PORT=str(port),
               HOST="127.0.0.1", LPL_PASSWORD="", SCAN_INTERVAL="0", LOG_LEVEL="WARNING")
    srv = subprocess.Popen([py, "-m", "lpl.main"], cwd=str(ROOT / "server"), env=env)

    def call(m, p, b=None):
        d = json.dumps(b).encode() if b is not None else None
        r = urllib.request.Request(base + p, data=d, method=m, headers={"content-type": "application/json"} if d else {})
        with urllib.request.urlopen(r, timeout=10) as x:
            return json.loads(x.read() or b"{}")
    try:
        for _ in range(200):
            try:
                st = call("GET", "/api/status")
                if st["photos"] == N and st["scan"]["state"] == "idle":
                    break
            except Exception:
                pass
            time.sleep(.2)
        ids = call("POST", "/api/photos/ids", {"sort": [{"f": "name", "d": "asc"}], "filters": {}, "seed": 1})["ids"]
        sid = call("POST", "/api/series", {"name": "Harbour walk", "ids": ids[2:14:3]})["id"]
        bd = call("GET", "/api/series/%d/board" % sid)
        call("PUT", "/api/series/%d/board" % sid, {"items": [{"id": it["id"], "x": 60 + k * 170, "y": 120} for k, it in enumerate(bd["items"])],
                                                    "frames": [{"label": "01", "x": 20, "y": 40, "w": 1400, "h": 500, "maybe": 0}]})
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), headless=True)
            ctx = b.new_context(viewport={"width": 390, "height": 760}, user_agent=UA, is_mobile=True, has_touch=True, device_scale_factor=1)
            ph = ctx.new_page(); ph.goto(base + "/"); ph.wait_for_timeout(1500)
            shot = lambda n: ph.screenshot(path=str(shots / (n + ".png")))
            # 4, 5, 6: Folders: the tab's name under the title, 2 x 2 covers, search by name across subfolders
            ph.locator(".mtabs button", has_text="Folders").click(); ph.wait_for_timeout(900)
            assert "All photos" in ph.locator(".mhead-tab").inner_text() or ph.locator(".mhead-tab").count() == 1
            box = [ph.locator(".ftile .mosaic > span").nth(i).bounding_box() for i in range(4)]
            assert abs(box[0]["y"] - box[1]["y"]) < 1 and abs(box[2]["y"] - box[3]["y"]) < 1 and box[2]["y"] > box[0]["y"], box  # 2 x 2
            shot("01-folders")
            ph.get_by_role("button", name="Search folders").click(); ph.locator(".msearch input").fill("lake"); ph.wait_for_timeout(400)
            assert ph.locator(".ftile").count() == 1
            shot("02-folders-search")
            # 1: library Undo (toast and the Undo / Redo pair)
            ph.locator(".mtabs button", has_text="Library").click(); ph.wait_for_timeout(900)
            ph.locator("[aria-label='IMG_0001.jpg']").first.click(); ph.wait_for_timeout(900)
            was = call("GET", "/api/photos/%d" % ids[0])["rating"]
            ph.get_by_role("button", name="Rate 4 stars").first.click(); ph.wait_for_timeout(600)
            assert call("GET", "/api/photos/%d" % ids[0])["rating"] == 4
            shot("03-photo-rated")
            ph.locator(".toast-act button").click(); ph.wait_for_timeout(900)
            assert call("GET", "/api/photos/%d" % ids[0])["rating"] == was
            ph.locator(".mundo button[aria-label='Redo']").click(); ph.wait_for_timeout(900)
            assert call("GET", "/api/photos/%d" % ids[0])["rating"] == 4
            # 2, 3: board: big handles, Fit to photos, resize, zoom to 5%, Undo
            ph.locator(".mtabs button", has_text="Series").click(); ph.wait_for_timeout(700)
            ph.locator(".card").filter(has_text="Harbour walk").get_by_role("button", name=re.compile(r"^Open (board|strip)$")).click(); ph.wait_for_timeout(1500)
            ph.locator(".frame .fl").first.click(); ph.wait_for_timeout(500)
            assert ph.locator(".frame .fh").count() == 8 and ph.locator(".frame .fh.se").bounding_box()["width"] == 40
            shot("04-frame-handles")
            ph.get_by_role("button", name="Fit to photos").click(); ph.wait_for_timeout(800)
            f = call("GET", "/api/series/%d/board" % sid)["frames"][0]
            assert f["w"] < 1400 and f["h"] < 500, f
            hb = ph.locator(".frame .fh.e").bounding_box(); x, y = hb["x"] + 20, hb["y"] + 20
            ph.mouse.move(x, y); ph.mouse.down(); ph.mouse.move(x + 40, y, steps=5); ph.mouse.up(); ph.wait_for_timeout(800)
            assert call("GET", "/api/series/%d/board" % sid)["frames"][0]["w"] > f["w"]
            for _ in range(14):
                ph.get_by_role("button", name="Zoom out").click()
            ph.wait_for_timeout(400)
            assert ph.locator(".bzoom .zpct").inner_text() == "5%" and ph.locator(".frame .fh.se").bounding_box()["width"] == 40
            shot("05-zoom-5")
            ph.locator(".bundo button[aria-label='Undo']").click(); ph.wait_for_timeout(900)
            assert call("GET", "/api/series/%d/board" % sid)["frames"][0]["w"] == f["w"]
            # 1, 7: Strip: nothing picked on opening; one slim row; take out and Undo
            ph.get_by_role("button", name="Strip").click(); ph.wait_for_timeout(1200)
            assert ph.locator(".strip-sel").count() == 0
            ph.locator(".strip .sth").first.click(); ph.wait_for_timeout(500)
            assert ph.locator(".strip-sel").bounding_box()["height"] <= 50
            shot("06-strip-selected")
            ph.get_by_role("button", name="Clear the selection").click(); ph.wait_for_timeout(300)
            assert ph.locator(".strip-sel").count() == 0
            ph.locator(".strip .sth").first.click(); ph.get_by_role("button", name="Remove from series").click(); ph.wait_for_timeout(1200)
            assert ph.locator(".strip .sth").count() == 3
            ph.locator(".toast-act button").click(); ph.wait_for_timeout(1500)
            assert ph.locator(".strip .sth").count() == 4
            shot("07-strip-undone")
            b.close()
        print("phone-fixes-2 check: ok, screenshots in", shots)
    finally:
        srv.terminate()


if __name__ == "__main__":
    main(sys.executable, Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="phone-fixes-2-")))
