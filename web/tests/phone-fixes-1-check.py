# SPDX-License-Identifier: GPL-3.0-or-later
"""Rendered check of the phone fixes after the first real use (docs/phone-fixes-1.md) in headless Chrome with an
Android Chrome user agent, with screenshots:
1. the device picker lists the agents by name only (the phone's darktable app "Phone" once, no "This phone" row), also
   from the selection bar and Versions, the last one used preselected;
2. a portrait camera JPEG (EXIF orientation 6) is upright on the photo page and in the tabs overview;
3. the rating and labels row fits at 320 and 360 px wide (no dot cut off);
4. the bottom bar's "Tabs" item: text and a count pill like the other items, selected while the overview is open;
5. the overview's ⋮ menu "Close other tabs" asks first; closing shows Undo, which brings the tabs back.

Optional, not part of `npm test`: needs the Python package `playwright` and Google Chrome. Run `npm run build` first.

    python web/tests/phone-fixes-1-check.py <python with server/requirements.txt> <folder for screenshots>"""
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("phone_library_check", HERE / "phone-library-check.py")
_lib = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_lib)
ROOT, PHONE_UA, N, GEN = _lib.ROOT, _lib.PHONE_UA, _lib.N, _lib.GEN

# a camera's portrait JPEG: landscape pixels (top half sky blue, bottom half green as the sensor saw them) + orientation 6
ROTATED = r"""
import sys
from PIL import Image
img = Image.new("RGB", (1200, 800), (40, 160, 60))
img.paste((70, 130, 230), (0, 0, 600, 800))   # the sensor's left half: the top once turned upright (orientation 6)
ex = Image.Exif(); ex[0x0112] = 6; ex[0x010f] = "NIKON"; ex[0x0110] = "COOLPIX TEST"
img.save(sys.argv[1], "JPEG", quality=90, exif=ex)
from lpl import xmp  # a second version (R17), so the Versions panel shows its buttons
open(sys.argv[1][:-4] + "_01.JPG.xmp", "wb").write(xmp.apply_meta(None, rating=2, labels=[], tags=[], category_tags=[]))
"""


def main(py: str, shots: Path) -> None:
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lpl-phonefixes-"))
    (tmp / "photos").mkdir()
    subprocess.run([py, "-c", GEN, str(tmp / "photos")], check=True, cwd=str(ROOT / "server"))
    rot_dir = tmp / "photos" / "zz portrait"
    rot_dir.mkdir()
    subprocess.run([py, "-c", ROTATED, str(rot_dir / "DSCN0001.JPG")], check=True, cwd=str(ROOT / "server"))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    base = "http://127.0.0.1:%d" % port
    env = dict(os.environ, PHOTO_ROOT=str(tmp / "photos"), DATA_DIR=str(tmp / "data"), WEB_DIR=str(ROOT / "web" / "dist"),
               PORT=str(port), HOST="127.0.0.1", LPL_PASSWORD="", SCAN_INTERVAL="0", LOG_LEVEL="WARNING")
    srv = subprocess.Popen([py, "-m", "lpl.main"], cwd=str(ROOT / "server"), env=env)

    def call(method, path, body=None, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method, headers={"content-type": "application/json"} if data else {})
        with urllib.request.urlopen(req, timeout=10) as r:
            b = r.read()
            return b if raw else json.loads(b or b"{}")

    results = []
    stop = threading.Event()
    try:
        for _ in range(300):
            try:
                st = call("GET", "/api/status")
                if st["photos"] == N + 1 and st["scan"]["state"] == "idle":
                    break
            except Exception:
                pass
            time.sleep(0.2)
        ids = call("POST", "/api/photos/ids", {"sort": [{"f": "name", "d": "asc"}], "filters": {}, "seed": 1})["ids"]
        rot = call("POST", "/api/photos/ids", {"sort": [{"f": "name", "d": "asc"}], "filters": {"folder": "zz portrait"}, "seed": 1})["ids"]
        assert len(rot) == 1, rot
        rot = rot[0]
        # agents: Desktop (online), Laptop (offline), and the phone's darktable app "Phone" (offline)
        call("POST", "/api/agents/heartbeat", {"id": "pc-laptop", "name": "Laptop", "os": "linux", "state": {"working_set": []}})
        call("POST", "/api/agents/heartbeat", {"id": "app-phone", "name": "Phone", "os": "android", "state": {"working_set": []}})
        desk = {"id": "pc-desktop", "name": "Desktop", "os": "windows", "state": {"darktable_running": True, "bridge_alive": True, "working_set": []}}

        def beats():
            while not stop.is_set():
                try:
                    call("POST", "/api/agents/heartbeat", desk)
                except Exception:
                    pass
                stop.wait(2)
        threading.Thread(target=beats, daemon=True).start()
        # ---- fix 2, server side: the preview of the portrait JPEG is upright
        from PIL import Image  # the python running this check has Pillow with playwright's deps
        for _ in range(100):
            try:
                big = Image.open(io.BytesIO(call("GET", "/api/preview/%d?s=l" % rot, raw=True)))
                break
            except Exception:
                time.sleep(0.2)
        assert big.height > big.width, big.size
        top, bottom = big.getpixel((big.width // 2, 10)), big.getpixel((big.width // 2, big.height - 10))
        assert top[2] > 180 and bottom[1] > 120 and bottom[2] < 120, (top, bottom)
        results.append("rotated JPEG (orientation 6): preview %dx%d, upright (sky on top)" % big.size)
        time.sleep(16)  # Laptop and Phone go offline
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True)

            def phone(width):
                ctx = browser.new_context(viewport={"width": width, "height": 800}, user_agent=PHONE_UA, is_mobile=True, has_touch=True, device_scale_factor=1)
                return ctx.new_page()

            ph = phone(390)

            def shot(page, name):
                page.wait_for_timeout(600)
                page.screenshot(path=str(shots / (name + ".png")))

            ph.goto(base + "/")
            expect(ph.locator(".mgrid button").first).to_be_visible(timeout=15000)
            # ---- fix 1: the device picker
            ph.locator(".mgrid button").first.click()
            ph.get_by_label("Choose the device").click()
            dlg = ph.get_by_role("dialog", name="Edit in darktable on")
            expect(dlg).to_be_visible()
            rows = [r.inner_text().replace("\n", " ") for r in dlg.get_by_role("radio").all()]
            assert [r.split(" ")[0] for r in rows] == ["Desktop", "Laptop", "Phone"], rows
            assert not any("This phone" in r for r in rows) and dlg.get_by_text("This phone").count() == 0, rows
            assert re.search(r"Phone\s*offline", rows[2]) and re.search(r"Desktop\s*online", rows[0]), rows
            expect(ph.locator(".pp-edit-main")).to_contain_text("on Desktop")  # default: first online PC
            shot(ph, "picker")
            results.append("picker: %s" % " | ".join(rows))
            dlg.get_by_role("radio", name=re.compile("Phone")).click()
            expect(ph.locator(".pp-edit-main")).to_contain_text("on Phone (offline)")
            ph.locator(".pp-edit-main").click()
            expect(ph.locator(".pp-status")).to_contain_text("Queued for Phone")
            link = ph.locator(".pp-status a", has_text="Open the darktable app")
            expect(link).to_have_attribute("href", re.compile(r"^intent://edit\?"))
            shot(ph, "picker-phone-queued")
            ph.wait_for_timeout(500)
            jobs = [j for j in call("GET", "/api/jobs")["jobs"] if j.get("agent_id") == "app-phone"]
            assert len(jobs) == 1 and jobs[0]["kind"] == "edit", jobs
            results.append("Phone chosen: an edit job queued for it; status offers 'Open the darktable app' (hand-off link)")
            ph.reload()
            ph.locator(".mgrid button").first.click()
            expect(ph.locator(".pp-edit-main")).to_contain_text("on Phone")
            results.append("default after a reload: the last one used (Phone)")
            # the selection bar and Versions use the same picker, the last one used preselected
            ph.goto(base + "/")
            expect(ph.locator(".mgrid button").first).to_be_visible(timeout=15000)
            ph.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Select…").click()
            ph.locator(".mgrid button").nth(1).click()
            ph.locator(".mgrid button").nth(2).click()
            assert ph.get_by_role("button", name="This phone").count() == 0
            ph.get_by_role("button", name="darktable", exact=True).click()
            dlg = ph.get_by_role("dialog", name="Edit in darktable on")
            expect(dlg.get_by_role("radio", checked=True)).to_contain_text("Phone")
            assert [r.inner_text().split("\n")[0] for r in dlg.get_by_role("radio").all()] == ["Desktop", "Laptop", "Phone"]
            shot(ph, "selection-picker")
            dlg.get_by_role("radio", name=re.compile("Desktop")).click()
            ph.wait_for_timeout(600)
            j = [j for j in call("GET", "/api/jobs")["jobs"] if j.get("agent_id") == "pc-desktop"]
            assert len(j) == 1 and len(j[0]["payload"]["ids"]) == 2, j
            results.append("selection bar: 'darktable' opens the same picker (Phone preselected, last used); Desktop gets 2 photos")
            ph.goto(base + "/?photo=%d" % rot)
            sec = ph.locator('[data-section="details"]')
            sec.locator(".pp-fold-h").click()
            btn = sec.get_by_role("button", name="Edit this version in darktable")
            expect(btn).to_be_visible()
            assert ph.get_by_role("button", name=re.compile("on this phone")).count() == 0
            btn.click()
            dlg = ph.get_by_role("dialog", name="Edit in darktable on")
            expect(dlg.get_by_role("radio", checked=True)).to_contain_text("Desktop")
            dlg.get_by_role("radio", name=re.compile("Laptop")).click()
            ph.wait_for_timeout(600)
            j = [j for j in call("GET", "/api/jobs")["jobs"] if j.get("agent_id") == "pc-laptop"]
            assert len(j) == 1 and j[0]["payload"].get("version") is not None and j[0]["payload"]["ids"] == [rot], j
            results.append("Versions: 'Edit this version in darktable' opens the picker (Desktop preselected); Laptop gets version %s" % j[0]["payload"]["version"])
            # ---- fix 2 in the browser: the photo page and the tabs overview
            ph.goto(base + "/?photo=%d" % rot)
            img = ph.locator(".pp-photo img")
            expect(img).to_be_visible(timeout=15000)
            ph.wait_for_function("() => { const i = document.querySelector('.pp-photo img'); return i && i.complete && i.naturalWidth > 0 }")
            nw, nh, fit = img.evaluate("i => [i.naturalWidth, i.naturalHeight, getComputedStyle(i).objectFit]")
            assert nh > nw and fit == "contain", (nw, nh, fit)
            # what is on screen: the middle column of the frame is sky blue at the top and green at the bottom
            bb = ph.locator(".pp-photo").bounding_box()
            png = Image.open(io.BytesIO(ph.screenshot(clip={"x": bb["x"] + bb["width"] / 2 - 2, "y": bb["y"], "width": 4, "height": bb["height"]}))).convert("RGB")
            t, b = png.getpixel((2, 8)), png.getpixel((2, png.height - 8))
            assert t[2] > 180 and b[1] > 120 and b[2] < 120, (t, b)
            shot(ph, "rotated-photo-page")
            results.append("photo page: portrait JPEG %dx%d drawn upright (sky on top, contain in the 3:2 frame)" % (nw, nh))
            ph.get_by_label("Back to the list").click()
            # ---- fix 4: the bottom bar
            tabs_btn = ph.locator(".mtabs .mtabs-tabs")
            expect(tabs_btn).to_have_text(re.compile(r"^Tabs\s*1$"))
            fs = [b.evaluate("e => getComputedStyle(e).fontSize + ' ' + getComputedStyle(e).color") for b in ph.locator(".mtabs button:not(.on)").all()]
            assert len(set(fs)) == 1, fs
            assert tabs_btn.locator("svg, .sq").count() == 0
            pill = tabs_btn.locator(".mtabs-n").evaluate("e => getComputedStyle(e).backgroundColor")
            shot(ph, "bar-tabs")
            results.append("bar: 'Tabs' + count pill (%s), same size and colour as the other items (%s)" % (pill, fs[0]))
            # three tabs, the second one on the rotated photo's folder
            ph.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Open in new tab").click()
            ph.get_by_label("Tabs: 2 open").click()
            expect(tabs_btn).to_have_class(re.compile(r"\bon\b"))
            expect(ph.locator(".mtabs button.on")).to_have_count(1)
            assert ph.locator(".mtabs").is_visible()
            ph.get_by_role("button", name="New tab, showing all photos").click()
            ph.get_by_label("Tabs: 3 open").click()
            # ---- fix 5: no big header button; ⋮ menu; confirm; Undo
            ov = ph.get_by_role("dialog", name="Open tabs")
            expect(ov).to_be_visible()
            assert ov.locator(".mhead").get_by_role("button", name=re.compile("Close")).count() == 0
            expect(ov.locator(".mhead").get_by_role("button", name="Done")).to_have_class(re.compile("sheet-x"))  # phone-ui-consistency: Done like every sheet header
            shot(ph, "overview")
            results.append("overview: header has Done (the standard header Done) and ⋮ only; bar shows 'Tabs' selected")
            ov.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Close other tabs").click()
            q = ph.get_by_role("dialog", name="Close 2 other tabs?")
            expect(q).to_be_visible()
            shot(ph, "overview-confirm")
            q.get_by_role("button", name="Cancel").click()
            expect(ph.locator(".mtabcard[role=tab]")).to_have_count(3)
            results.append("'Close other tabs' asks 'Close 2 other tabs?'; Cancel closes nothing")
            ov.get_by_label("More options").click()
            ph.get_by_role("menuitem", name="Close other tabs").click()
            ph.get_by_role("dialog", name="Close 2 other tabs?").get_by_role("button", name="Close").click()
            expect(ph.locator(".mtabcard[role=tab]")).to_have_count(1)
            snack = ph.locator(".msnack")
            expect(snack).to_contain_text("Closed 2 tabs")
            shot(ph, "overview-undo")
            snack.get_by_role("button", name="Undo").click()
            expect(ph.locator(".mtabcard[role=tab]")).to_have_count(3)
            expect(snack).to_have_count(0)
            results.append("confirmed: 1 tab left, snackbar 'Closed 2 tabs' with Undo; Undo: 3 tabs again")
            names = [c.inner_text() for c in ph.locator(".mtabcard[role=tab] .mtabcard-n").all()]
            ph.locator(".mtabcard[role=tab]").nth(1).get_by_label(re.compile("^Close ")).click()
            expect(ph.locator(".mtabcard[role=tab]")).to_have_count(2)
            expect(snack).to_contain_text("Closed “")
            snack.get_by_role("button", name="Undo").click()
            expect(ph.locator(".mtabcard[role=tab]")).to_have_count(3)
            assert [c.inner_text() for c in ph.locator(".mtabcard[role=tab] .mtabcard-n").all()] == names
            results.append("× on a tab: Undo puts it back in its place (%s)" % ", ".join(names))
            ph.locator(".mtabcard[role=tab]").nth(2).get_by_label(re.compile("^Close ")).click()
            expect(snack).to_be_visible()
            ph.wait_for_timeout(6600)
            expect(snack).to_have_count(0)
            expect(ph.locator(".mtabcard[role=tab]")).to_have_count(2)
            results.append("the Undo snackbar goes after about 6 s; the tab stays closed")
            ov.get_by_role("button", name="Done").click()
            # ---- fix 3: the rating row at 320 and 360 px
            for w in (320, 360):
                pg = phone(w)
                pg.goto(base + "/?photo=%d" % ids[0])
                expect(pg.locator(".pp-rate")).to_be_visible(timeout=15000)
                pg.wait_for_timeout(400)
                vw = pg.evaluate("() => document.documentElement.clientWidth")
                boxes = [d.bounding_box() for d in pg.locator(".pp-rate button").all()]
                assert len(boxes) == 11, len(boxes)
                assert all(b["x"] >= 0 and b["x"] + b["width"] <= vw + 0.5 for b in boxes), (w, vw, boxes)
                dots = [d.bounding_box() for d in pg.locator(".pp-dot i").all()]
                assert all(d["x"] + d["width"] <= vw for d in dots), dots
                over = pg.locator(".pp-rate").evaluate("e => e.scrollWidth - e.clientWidth")
                assert over <= 0, over
                lines = len({round(b["y"]) for b in boxes})
                pg.locator(".pp-rate").scroll_into_view_if_needed()
                pg.screenshot(path=str(shots / ("rating-row-%d.png" % w)))
                results.append("rating row at %d px: 11 buttons inside the screen, %s" % (w, "one line" if lines == 1 else "%d lines" % lines))
                pg.context.close()
            browser.close()
    finally:
        stop.set()
        srv.terminate(); srv.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join("ok  " + r for r in results))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
