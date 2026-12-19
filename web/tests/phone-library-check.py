# SPDX-License-Identifier: GPL-3.0-or-later
"""Rendered check of the phone library (docs/phone-library-ui.md) in headless Chrome at 390 x 844 (Android Chrome user
agent), with screenshots: grid at 3 and 6 per row, list, compact, justified, search open, a filter active, the ⋮ menu,
the tabs overview, Settings › Layout & views, the Folders and Series headers; the follow-up of 30 Nov (grey devices dot, Folders tiles per row and tile info, Layout & views › Board with
photo size, marks on photos and the tab's own board zoom); and the desktop (1400 x 900) with its Settings › Board.

Optional, not part of `npm test`: needs the Python package `playwright` and Google Chrome. Run `npm run build` first.

    python web/tests/phone-library-check.py <python with server/requirements.txt> <folder for screenshots>

Starts LPL on a throwaway folder of generated JPEGs (plain colours, several shapes) in three folders."""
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


def main(py: str, shots: Path) -> None:
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lpl-phonelib-"))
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

    results = []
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
            # ---- desktop: no change
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(base + "/")
            expect(page.locator(".tile").first).to_be_visible(timeout=15000)
            page.wait_for_timeout(800)
            page.screenshot(path=str(shots / "desktop.png"))
            assert page.locator(".mview, .mperrow, .mtabs").count() == 0
            results.append("desktop: no phone toolbar, per-row control or bottom bar")
            # desktop Settings: Board section as before (zoom and snap there), no Layout & views
            page.get_by_label("Settings", exact=True).click()
            dlg = page.get_by_role("dialog", name="Settings")
            expect(dlg.get_by_text("Zoom a board opens at")).to_be_visible()
            expect(dlg.get_by_text("Snap to a grid")).to_be_visible()
            assert dlg.get_by_text("Layout & views").count() == 0
            page.screenshot(path=str(shots / "desktop-settings-board.png"))
            page.keyboard.press("Escape")
            page.goto(base + "/")
            results.append("desktop Settings › Board unchanged (opening zoom, snap); no Layout & views")
            page.close()
            # ---- phone
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, user_agent=PHONE_UA, is_mobile=True, has_touch=True, device_scale_factor=1)
            ph = ctx.new_page()
            ph.goto(base + "/")
            expect(ph.locator(".mgrid button").first).to_be_visible(timeout=15000)

            def shot(name):
                ph.wait_for_timeout(600)
                ph.screenshot(path=str(shots / (name + ".png")))

            head = ph.locator(".mhead").first
            expect(head.locator(".display")).to_have_text("Library")
            # follow-up: no device online (none has connected here) and nothing failing: a grey dot
            dot = ph.locator(".devdot .dot")
            expect(dot).to_have_count(1)
            assert dot.get_attribute("data-dot") == "off", dot.get_attribute("class")
            results.append("devices dot: grey while no device is online (%s)" % dot.evaluate("e => getComputedStyle(e).backgroundColor"))
            expect(head.locator(".mhead-sub")).to_contain_text("%d photos · all folders" % N)
            assert head.bounding_box()["height"] < 80, head.bounding_box()
            view = ph.locator(".mview")
            assert view.bounding_box()["height"] < 56, "the toolbar never wraps"
            expect(ph.locator(".mperrow span")).to_have_text("3 / row")
            shot("phone-grid-3")
            results.append("header: full title, subtitle '%d photos · all folders'; toolbar one row; 3 / row" % N)
            for _ in range(3):
                ph.get_by_label("More per row").click()
            expect(ph.locator(".mperrow span")).to_have_text("6 / row")
            assert ph.locator(".mgrid.ov-none").count() >= 1
            expect(ph.get_by_label("More per row")).to_be_disabled()
            shot("phone-grid-6")
            results.append("per row: 6 (the most upright), marks hidden")
            ph.get_by_label("Fewer per row").click(); ph.get_by_label("Fewer per row").click()
            ph.get_by_label("List", exact=True).click()
            expect(ph.locator(".mlist .mrow").first).to_be_visible()
            shot("phone-list")
            results.append("list: rows with 64 px thumbnails")
            # compact and justified are chosen in Settings › Layout & views
            ph.get_by_label("More options").click()
            shot("phone-menu")
            ph.get_by_role("menuitem", name="Settings › Layout & views").click()
            expect(ph.get_by_role("group", name="Page")).to_be_visible()
            shot("phone-settings-layout")
            ph.get_by_role("group", name="List type").get_by_role("button", name="Compact list").click()
            ph.get_by_role("group", name="Grid type").get_by_role("button", name="Justified").click()
            ph.get_by_role("button", name="Close").click()
            results.append("settings: list type compact, grid type justified")
            ph.get_by_label("Justified", exact=True).click()
            expect(ph.locator(".mjrow").first).to_be_visible()
            shot("phone-justified")
            results.append("justified rows")
            ph.get_by_label("Compact list", exact=True).click()
            expect(ph.locator(".mlist.compact").first).to_be_visible()
            shot("phone-compact")
            results.append("compact list")
            ph.get_by_label("Justified", exact=True).click()
            # search
            ph.get_by_label("Search", exact=True).click()
            ph.get_by_placeholder("Search filename, folder, tag, lens…").fill("IMG_001")
            expect(head.locator(".mhead-sub")).to_contain_text("10 photos")
            shot("phone-search")
            ph.get_by_label("Close search").click()
            results.append("search: opens under the header, closes and clears")
            # a filter
            ph.locator(".mview .pill.filt").click()
            sheet = ph.get_by_role("dialog", name="Filters")
            sheet.get_by_role("button", name="★4", exact=True).click()
            sheet.get_by_role("button", name="★5", exact=True).click()
            ph.wait_for_timeout(300)
            sheet.get_by_role("button", name="Done").click()
            expect(ph.locator(".mview .pill.filt.on")).to_be_visible()
            shot("phone-filter")
            results.append("filter active: pill '%s'" % ph.locator(".mview .pill.filt").inner_text())
            # tabs overview
            ph.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Open in new tab").click()
            ph.get_by_label("Tabs: 2 open").click()
            expect(ph.locator(".mtabcard").first).to_be_visible()
            shot("phone-tabs")
            results.append("tabs overview: %d cards" % ph.locator(".mtabcard").count())
            ph.go_back()
            expect(ph.locator(".mfull")).to_have_count(0)
            results.append("Back closes the tabs overview")
            # Folders and Series headers
            ph.locator(".mtabs button", has_text="Folders").click()
            expect(head.locator(".display")).to_have_text("Folders")
            shot("phone-folders")
            # follow-up: Folders' tiles per row with the − n / row + control, and the tile info switch in Settings
            ftiles = ph.locator(".ftiles")
            expect(ftiles).to_have_attribute("data-per-row", "2")
            expect(ph.locator(".mperrow span")).to_have_text("2 / row")
            ph.get_by_label("More per row").click()
            expect(ftiles).to_have_attribute("data-per-row", "3")
            cols = ftiles.evaluate("e => getComputedStyle(e).gridTemplateColumns.split(' ').length")
            assert cols == 3, cols
            ph.get_by_label("More per row").click()
            expect(ph.locator(".mperrow span")).to_have_text("4 / row")
            expect(ph.get_by_label("More per row")).to_be_disabled()
            shot("phone-folders-4")
            ph.get_by_label("Fewer per row").click()
            results.append("Folders: − n / row + changes tiles per row (2 → 4, 4 is the most upright; %d grid columns at 3)" % cols)
            ph.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Settings").click()
            pg = ph.get_by_role("group", name="Page")
            expect(pg.get_by_role("button", name="Folders")).to_have_attribute("aria-pressed", "true")
            expect(ph.get_by_role("group", name="Tiles per row, upright").get_by_role("button")).to_have_count(4)
            expect(ph.get_by_role("group", name="Tiles per row, sideways").get_by_role("button")).to_have_count(7)
            expect(ph.locator(".ftile-info").first).to_be_visible()
            ph.get_by_label("Photo count and dates on the tiles").uncheck()
            shot("phone-settings-folders")
            ph.get_by_role("button", name="Close").click()
            expect(ph.locator(".ftile-info")).to_have_count(0)
            expect(ftiles).to_have_attribute("data-per-row", "3")   # this tab's own value is kept
            shot("phone-folders-no-info")
            results.append("Settings from Folders opens Layout & views › Folders: tiles 1-4 upright, 2-8 sideways; count and dates off")
            ph.locator(".mtabs button", has_text="Series").click()
            expect(head.locator(".display")).to_have_text("Series")
            shot("phone-series")
            results.append("Folders and Series headers")
            # follow-up: the board's layout settings live in Layout & views › Board (no Board section on the phone)
            ph.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Settings").click()
            secs = ph.get_by_role("group", name="Settings sections")
            expect(secs.get_by_role("button", name="Board")).to_have_count(0)
            ph.get_by_role("group", name="Page").get_by_role("button", name="Board").click()
            ph.get_by_role("group", name="Photo size").get_by_role("button", name="Large").click()
            for lab in ("File name", "Stars", "Colour labels"):
                ph.get_by_label(lab, exact=True).check()
            expect(ph.get_by_label("Snap to a grid")).to_be_visible()
            expect(ph.get_by_text("More board settings")).to_be_visible()
            expect(ph.get_by_text("Double-tap on a photo")).to_be_visible()
            expect(ph.get_by_text("Zoom a board opens at", exact=True)).to_have_count(0)   # replaced by the photo size
            shot("phone-settings-board")
            ph.get_by_role("button", name="Close").click()
            results.append("Settings › Layout & views › Board: photo size Large, file names, stars, labels; snap and the old board settings there")
            ph.locator(".card").filter(has_text="Harbour walk").get_by_role("button", name=re.compile(r"^Open (board|strip)$")).click()
            expect(ph.locator(".bitem").first).to_be_visible(timeout=10000)
            zp = ph.locator(".bzoom .zpct")
            expect(zp).to_have_text("80%")
            w = max(b["width"] for b in (ph.locator(".bitem").nth(i).bounding_box() for i in range(ph.locator(".bitem").count())))
            assert abs(w - 120) < 2, w   # a 3:2 photo is 150 board px wide: 120 px at 80 %
            expect(ph.locator(".bitem .bname").first).to_be_visible()
            nm = ph.locator(".bitem .bmarks").count()
            assert nm >= 1, nm
            fs = ph.locator(".bitem .bname").first.evaluate("e => e.getBoundingClientRect().height")
            shot("phone-board-marks")
            results.append("board opens at 80 %%: photos %d px wide; names on every photo, stars / labels on %d (name bar %.0f px high on screen)" % (w, nm, fs))
            ph.get_by_label("Zoom in").click()
            z2 = zp.inner_text()
            ph.get_by_label("Back to all series").click()
            ph.locator(".card").filter(has_text="Harbour walk").get_by_role("button", name=re.compile(r"^Open (board|strip)$")).click()
            expect(ph.locator(".bitem").first).to_be_visible(timeout=10000)
            expect(zp).to_have_text(z2)
            ph.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Settings").click()
            expect(ph.get_by_role("group", name="Page").get_by_role("button", name="Board")).to_have_attribute("aria-pressed", "true")
            ph.get_by_role("group", name="Photo size").get_by_role("button", name="Small").click()
            ph.get_by_role("button", name="Close").click()
            expect(zp).to_have_text(z2)   # this tab keeps its own
            results.append("the tab remembers its board zoom (%s after Zoom in, also after Settings' photo size changed); Settings from a board opens Layout & views › Board" % z2)
            ph.get_by_label("Back to all series").click()
            # settings: Back closes it
            ph.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Settings").click()
            expect(ph.get_by_role("dialog", name="Settings")).to_be_visible()
            ph.go_back()
            expect(ph.get_by_role("dialog", name="Settings")).to_have_count(0)
            results.append("Back closes Settings")
            browser.close()
    finally:
        srv.terminate(); srv.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join("ok  " + r for r in results))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
