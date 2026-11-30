# SPDX-License-Identifier: GPL-3.0-or-later
"""Rendered check of the phone photo page (docs/phone-photo-page.md) in headless Chrome at 390 x 844 (Android Chrome
user agent), with screenshots: the page top, the device picker, each folded section open, the rejected state, the
⋮ menu; and the desktop (1400 x 900), which has none of it.

Optional, not part of `npm test`: needs the Python package `playwright` and Google Chrome. Run `npm run build` first.

    python web/tests/phone-photo-check.py <python with server/requirements.txt> <folder for screenshots>

Same throwaway library as phone-library-check.py, plus two PC agents: "Desktop" (online) and "Laptop" (offline)."""
import importlib.util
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

SWIPE = """([x0, x1, n]) => {
  const el = document.querySelector('.pp-photo'); const r = el.getBoundingClientRect(); const y = r.top + r.height / 2
  const t = (x, id) => new Touch({ identifier: id, target: el, clientX: r.left + x, clientY: y })
  const ev = (type, touches, changed) => el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches, targetTouches: touches, changedTouches: changed }))
  const a = t(x0, 1), b = t(x0 + 40, 2)
  ev('touchstart', [a], [a])
  if (n > 1) { ev('touchstart', [a, b], [b]); ev('touchmove', [t(x1, 1), t(x1 + 90, 2)], [t(x1, 1)]); ev('touchend', [t(x1, 1)], [t(x1 + 90, 2)]) }
  ev('touchend', [], [t(x1, 1)])
}"""


def main(py: str, shots: Path) -> None:
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lpl-phonephoto-"))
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
    stop = threading.Event()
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
        call("POST", "/api/series", {"name": "Grecia", "ids": ids})
        call("POST", "/api/series", {"name": "Harbour walk", "ids": ids[2:14:3]})
        call("POST", "/api/series", {"name": "Hills in June", "ids": ids[0:12:3]})
        call("POST", "/api/meta", {"ids": ids, "attach": ["places|Greece|Naxos", "sea"]})
        # the Laptop is heard from once (offline after 15 s); the Desktop heartbeats all along
        call("POST", "/api/agents/heartbeat", {"id": "pc-laptop", "name": "Laptop", "os": "linux", "state": {"working_set": []}})
        desk = {"id": "pc-desktop", "name": "Desktop", "os": "windows", "state": {"darktable_running": True, "bridge_alive": True, "working_set": []}}

        def beats():
            while not stop.is_set():
                try:
                    call("POST", "/api/agents/heartbeat", desk)
                except Exception:
                    pass
                stop.wait(2)
        threading.Thread(target=beats, daemon=True).start()
        time.sleep(16)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True)
            # ---- desktop: no change
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(base + "/")
            expect(page.locator(".tile").first).to_be_visible(timeout=15000)
            page.locator(".tile").first.click()
            page.wait_for_timeout(800)
            page.screenshot(path=str(shots / "desktop.png"))
            assert page.locator(".pp-photo, .pp-edit, .mtabs").count() == 0
            results.append("desktop: no phone photo page")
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
            ph.locator(".mgrid button").first.click()
            expect(head.locator(".display")).to_have_text("1 of %d" % N)
            expect(ph.locator(".pp-photo img")).to_be_visible()
            box = ph.locator(".pp-photo").bounding_box()
            assert abs(box["width"] / box["height"] - 1.5) < 0.02 and box["width"] == 390, box
            assert ph.get_by_label("Previous", exact=True).count() == 0 and ph.get_by_label("Next", exact=True).count() == 0
            for el in ph.locator(".pp-name > *").all():
                assert el.bounding_box()["height"] < 26, "name and meta lines don't wrap"
            assert ph.locator(".pp-rate").bounding_box()["height"] <= 46, "rating and labels on one row"
            expect(ph.locator(".pp-edit-main")).to_contain_text("on this phone")
            expect(ph.locator(".pp-fold-b")).to_have_count(0)
            shot("phone-photo-top")
            results.append("page top: 'n of N' header, 3:2 photo, one-line meta, one rating row, Edit 'on this phone', sections folded")
            # stars: the current star again = 0 stars
            ph.get_by_label("Rate 3 stars").click()
            expect(ph.get_by_label("3 stars. Tap again for 0 stars")).to_be_visible()
            ph.get_by_label("3 stars. Tap again for 0 stars").click()
            expect(ph.get_by_label("Rate 3 stars")).to_be_visible()
            expect(ph.locator(".pp-stars .starbtn.on")).to_have_count(0)
            results.append("stars: tap 3, tap 3 again = 0 stars")
            # labels: toggle with a ring
            ph.get_by_label("Toggle green label").click()
            expect(ph.get_by_label("Toggle green label")).to_have_attribute("aria-pressed", "true")
            ph.get_by_label("Toggle green label").click()
            expect(ph.get_by_label("Toggle green label")).to_have_attribute("aria-pressed", "false")
            results.append("colour label toggles")
            # device picker
            ph.get_by_label("Choose the device").click()
            dlg = ph.get_by_role("dialog", name="Edit in darktable on")
            expect(dlg).to_be_visible()
            names = [r.inner_text().split("\n")[0] for r in dlg.get_by_role("radio").all()]
            assert names == ["This phone", "Desktop", "Laptop"], names
            expect(dlg.get_by_role("radio", name=re.compile("Laptop"))).to_contain_text("opens when it is back")
            expect(dlg).to_contain_text("saved to the XMP right away")
            shot("phone-device-picker")
            ph.go_back()
            expect(dlg).to_have_count(0)
            expect(head.locator(".display")).to_have_text("1 of %d" % N)
            results.append("device picker: this phone, Desktop (online), Laptop (offline); Back closes it, page stays")
            ph.get_by_label("Choose the device").click()
            dlg.get_by_role("radio", name=re.compile("Desktop")).click()
            expect(ph.locator(".pp-edit-main")).to_contain_text("on Desktop")
            ph.locator(".pp-edit-main").click()
            expect(ph.locator(".pp-status")).to_have_text("Sent to Desktop")
            results.append("Desktop chosen: 'on Desktop', tap: 'Sent to Desktop'")
            # swipe: next, previous; not with two fingers
            ph.evaluate(SWIPE, [300, 100, 1])
            expect(head.locator(".display")).to_have_text("2 of %d" % N)
            ph.evaluate(SWIPE, [100, 300, 1])
            expect(head.locator(".display")).to_have_text("1 of %d" % N)
            ph.evaluate(SWIPE, [300, 100, 2])
            ph.wait_for_timeout(300)
            expect(head.locator(".display")).to_have_text("1 of %d" % N)
            expect(ph.locator(".fsphoto")).to_have_count(0)
            results.append("swipe left = next, right = previous; a pinch neither swipes nor opens full screen")
            # remembered after a reload
            ph.reload()
            ph.locator(".mgrid button").first.click()
            expect(ph.locator(".pp-edit-main")).to_contain_text("on Desktop")
            results.append("device choice remembered after a reload")
            # sections
            for k, name in (("series", "Series"), ("tags", "Tags"), ("details", "Details")):
                sec = ph.locator('[data-section="%s"]' % k)
                summ = sec.locator(".pp-sum").inner_text()
                sec.locator(".pp-fold-h").click()
                expect(sec.locator(".pp-fold-b")).to_be_visible()
                sec.locator(".pp-fold-h").scroll_into_view_if_needed()
                ph.locator(".pp").evaluate("(el, k) => { const s = el.querySelector(`[data-section=${k}]`); el.scrollTop = s.offsetTop - 8 }", k)
                shot("phone-photo-" + k)
                results.append("%s: summary '%s'" % (name, summ))
                sec.locator(".pp-fold-h").click()
            assert "Grecia" in ph.locator('[data-section="series"] .pp-sum').inner_text()
            assert ph.locator('[data-section="tags"] .pp-sum').inner_text().startswith("Naxos, sea")
            ph.locator('[data-section="tags"] .pp-fold-h').click()
            ph.reload()
            ph.locator(".mgrid button").first.click()
            expect(ph.locator('[data-section="tags"] .pp-fold-b')).to_be_visible()
            expect(ph.locator('[data-section="series"] .pp-fold-b')).to_have_count(0)
            ph.locator('[data-section="tags"] .pp-fold-h').click()
            results.append("section state remembered after a reload")
            # rejected
            ph.get_by_label("Reject", exact=True).click()
            expect(ph.locator(".pp-rej.on")).to_be_visible()
            expect(ph.locator(".pp-photo.rejected")).to_be_visible()
            ph.locator(".pp").evaluate("el => el.scrollTop = 0")
            shot("phone-photo-rejected")
            ph.get_by_label("Rejected. Tap to undo").click()
            expect(ph.locator(".pp-rej.on")).to_have_count(0)
            results.append("reject on and off")
            # menu, full screen
            ph.get_by_label("More options").click()
            shot("phone-photo-menu")
            ph.get_by_role("menuitem", name="Versions").click()
            expect(ph.locator('[data-section="details"] .pp-fold-b')).to_be_visible()
            results.append("menu: Versions opens Details")
            ph.locator(".pp-photo").click()
            expect(ph.locator(".fsphoto")).to_be_visible()
            ph.go_back()
            expect(ph.locator(".fsphoto")).to_have_count(0)
            expect(head.locator(".display")).to_have_text("1 of %d" % N)
            ph.get_by_label("Back to the list").click()
            expect(head.locator(".display")).to_have_text("Library")
            results.append("tap = full screen; Back closes it; ‹ back to the list")
            browser.close()
    finally:
        stop.set()
        srv.terminate(); srv.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join("ok  " + r for r in results))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
