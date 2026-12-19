# SPDX-License-Identifier: GPL-3.0-or-later
"""Phone UI consistency (docs/phone-ui-consistency.md): screenshots of every phone screen in headless Chrome at 360 x 800,
device pixel ratio 3, Android Chrome user agent: library grid, selecting (selection bar), Rate & tag and Sort sheets,
photo page, Folders, Series, a board (and with a photo picked), the Strip (and with a photo picked), Devices,
Settings, the tabs overview.

Optional, not part of `npm test`: needs the Python package `playwright` and Google Chrome. Run `npm run build` first.

    python web/tests/phone-ui-shots.py <python with server/requirements.txt> <folder for screenshots> [before|after]

Starts LPL on a throwaway folder of generated JPEGs (plain colours, several shapes) in three folders.
A fourth argument "strip" takes only the Strip of a series folder with a subfolder (docs/strip-edit-nest.md): the folder
"Grecia" holds the strip "Mykonos" and the subfolder "Atene" with the strips "01", "02", "03"; two photos are hidden."""
import re
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
PHONE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36")
N = 42

GEN = r"""
import sys, os, random
from PIL import Image, ImageDraw
from lpl import xmp
root = sys.argv[1]
random.seed(4)
folders = ['2025/2025-06-14 Hills', '2026/2026-11-02 Lake', '2026/2026-11-20 Harbour']
shapes = [(600, 400), (400, 600), (500, 500), (800, 340), (600, 400), (600, 450)]
for i in range(%d):
    d = os.path.join(root, folders[i %% 3]); os.makedirs(d, exist_ok=True)
    w, h = shapes[i %% len(shapes)]
    c = (60 + (i * 37) %% 170, 70 + (i * 53) %% 150, 80 + (i * 29) %% 160)
    im = Image.new('RGB', (w, h), c); dr = ImageDraw.Draw(im)
    dr.ellipse((w * .3, h * .3, w * .7, h * .7), fill=tuple(min(255, v + 60) for v in c))
    name = 'IMG_%%04d.jpg' %% (i + 1)
    im.save(os.path.join(d, name))
    r = [0, 3, 4, 5, 2, 0, 1][i %% 7]
    labels = [[], [0], [], [2], [], [], [3]][i %% 7]
    tags = ['auto|look|bnw'] if i %% 9 == 4 else []
    if r or labels or tags:
        open(os.path.join(d, name + '.xmp'), 'wb').write(xmp.apply_meta(None, rating=r, labels=labels, tags=tags))
""" % N


def strip_folder(ph, call, ids, shot) -> None:
    """13: the Strip of "Grecia" (header, a subfolder heading, frame rows); 13b: a frame's ⋯ menu; 13c: the header's ⋯."""
    g = call("POST", "/api/series-folders", {"name": "Grecia"})["id"]
    a = call("POST", "/api/series-folders", {"name": "Atene", "parent_id": g})["id"]
    call("POST", "/api/series", {"name": "Mykonos", "ids": ids[30:36], "folder_id": g})
    for k, n in enumerate(["01", "02", "03"]):
        call("POST", "/api/series", {"name": n, "ids": ids[k * 8 + 4:k * 8 + 10], "folder_id": a})
    call("POST", "/api/photos/hide", {"ids": ids[5:7], "hidden": True})
    ph.reload()
    expect(ph.locator(".mgrid button").first).to_be_visible(timeout=15000)
    ph.locator(".mtabs button", has_text="Series").first.click()
    ph.locator(".card").filter(has_text="Grecia").get_by_role("button", name="Open", exact=True).click()
    ph.wait_for_timeout(800)
    seg = ph.locator(".sv-seg button", has_text="Strip")
    if not seg.count():
        seg = ph.get_by_role("button", name="Strip", exact=True)
    seg.first.click()
    expect(ph.locator(".strip .lane").first).to_be_visible(timeout=10000)
    if ph.locator(".strip-hint-x").count():
        ph.locator(".strip-hint-x").click()
    shot("13-strip-folder")
    ph.locator('section.lane[aria-label="02"] .lane-more').click()
    shot("13b-strip-frame-menu")
    ph.get_by_role("menuitem", name="Edit in darktable").click()  # the same device picker as the rest of the phone UI
    expect(ph.get_by_role("dialog", name="Edit in darktable on")).to_be_visible(timeout=5000)
    ph.get_by_role("button", name="Cancel").click()
    ph.wait_for_timeout(300)
    ph.locator(".sv-head .sv-more").click()
    shot("13c-strip-head-menu")


def main(py: str, shots: Path, tag: str, only: str = "") -> None:
    """Screenshots of every phone screen at 360 x 800, device pixel ratio 3, named <screen>-<tag>.png."""
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lpl-phoneui-"))
    (tmp / "photos").mkdir()
    subprocess.run([py, "-c", GEN, str(tmp / "photos")], check=True, cwd=str(ROOT / "server"))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    base = "http://127.0.0.1:%d" % port
    env = dict(os.environ, PHOTO_ROOT=str(tmp / "photos"), DATA_DIR=str(tmp / "data"), WEB_DIR=str(ROOT / "web" / "dist"),
               PORT=str(port), HOST="127.0.0.1", LPL_PASSWORD="", SCAN_INTERVAL="0", LOG_LEVEL="WARNING")
    srv = subprocess.Popen([py, "-m", "lpl.main"], cwd=str(ROOT / "server"), env=env)

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method, headers={"content-type": "application/json"} if data else {})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"{}")
    done = []
    try:
        for _ in range(200):
            try:
                st = call("GET", "/api/status")
                if st["photos"] == N and st["scan"]["state"] == "idle":
                    break
            except Exception:
                pass
            time.sleep(0.2)
        ids = call("POST", "/api/photos/ids", {"sort": [{"f": "name", "d": "asc"}], "filters": {}, "seed": 1})["ids"]
        call("POST", "/api/series", {"name": "Harbour walk", "ids": ids[2:14:3]})
        call("POST", "/api/series", {"name": "Hills in June", "ids": ids[0:12:3]})
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True)
            ctx = browser.new_context(viewport={"width": 360, "height": 800}, user_agent=PHONE_UA, is_mobile=True, has_touch=True, device_scale_factor=3)
            ph = ctx.new_page()
            ph.goto(base + "/")
            expect(ph.locator(".mgrid button").first).to_be_visible(timeout=15000)

            def shot(name):
                ph.wait_for_timeout(700)
                ph.screenshot(path=str(shots / ("%s-%s.png" % (name, tag))))
                done.append(name)

            def menu(item):
                ph.get_by_label("More options").click()
                ph.get_by_role("menuitem", name=item, exact=True).click()

            def tabbar(name):
                ph.locator(".mtabs button", has_text=name).first.click()

            if only == "strip":
                strip_folder(ph, call, ids, shot)
                browser.close()
                return
            shot("01-library-grid")
            menu("Select…")
            tiles = ph.locator(".mgrid button")
            for i in range(3):
                tiles.nth(i).click()
            shot("02-library-selecting")
            ph.get_by_role("button", name="Rate & tag").click()
            shot("03-sheet-rate-tag")
            ph.keyboard.press("Escape"); ph.wait_for_timeout(300)
            if ph.locator(".sheet").count():
                ph.locator(".backdrop").last.click(position={"x": 10, "y": 10})
            ph.get_by_label("Done selecting").click()
            ph.locator(".mview .pill.sort").click()
            shot("04-sheet-sort")
            ph.locator(".backdrop").last.click(position={"x": 10, "y": 10})
            ph.locator(".mgrid button").nth(4).click()
            expect(ph.locator(".pp-photo")).to_be_visible(timeout=10000)
            shot("05-photo-page")
            ph.go_back(); ph.wait_for_timeout(400)
            if ph.locator(".pp-photo").count():
                ph.get_by_label("Back").first.click()
            tabbar("Folders")
            shot("06-folders")
            tabbar("Series")
            shot("07-series")
            ph.locator(".card").filter(has_text="Harbour walk").get_by_role("button", name=re.compile(r"^Open (board|strip)$")).click()
            expect(ph.locator(".bitem").first).to_be_visible(timeout=10000)
            shot("08-board")
            ph.locator(".bitem").nth(1).click()
            ph.wait_for_timeout(400)
            shot("08b-board-selected")
            ph.locator(".bitem").nth(1).click()
            ph.locator(".sv-seg button", has_text="Strip").click()
            ph.wait_for_timeout(500)
            shot("09-strip")
            ph.locator(".strip .sth").first.click()
            ph.wait_for_timeout(400)
            shot("09b-strip-selected")
            ph.get_by_label("Back to all series").click()
            menu("Devices")
            ph.wait_for_timeout(800)
            shot("10-devices")
            menu("Settings")
            shot("11-settings")
            ph.get_by_role("button", name="Close").first.click()
            tabbar("Library")
            menu("Open in new tab")
            ph.locator(".mtabs-tabs").click()
            expect(ph.locator(".mtabcard").first).to_be_visible()
            shot("12-tabs")
            ph.keyboard.press("Escape")
            strip_folder(ph, call, ids, shot)
            browser.close()
    finally:
        srv.terminate()
        shutil.rmtree(tmp, ignore_errors=True)
        print("shots:", ", ".join(done))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "after", sys.argv[4] if len(sys.argv) > 4 else "")
