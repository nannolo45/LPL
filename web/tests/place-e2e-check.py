# SPDX-License-Identifier: GPL-3.0-or-later
"""R21 end to end (darktable-android brief P9g): the place every send path of the real web UI hands to a phone.

Starts LPL on a throwaway library (photos in the NAS folder `2026/2026-05-11_Acropoli (su film)_Noel Rojo`, a series
folder tree Grecia › Athens with the series Bnw whose linked board has the frames 01 and 02), a fake phone agent that
heartbeats every second with the darktable app's real caps (app/lpl LplClient.CAPS), and drives the built web UI in
headless Chrome, phone (412 x 915, touch, Android UA) and desktop (1400 x 900). Each send is done the way the owner
does it: "Edit in darktable" → device "Phone". Writes every job the phone got (as JSON, the exact heartbeat answers)
and every hand-off link the page offered to <out>/jobs.json, for the app's JVM test (P9gPlaceE2eTest).

    python web/tests/place-e2e-check.py <python with server/requirements.txt> <out folder>

Needs Playwright (python) and Google Chrome; run `npm run build` first."""
import json
import os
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

ROOT = Path(__file__).resolve().parents[2]
UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")
NAS = "2026/2026-05-11_Acropoli (su film)_Noel Rojo"
# the darktable app's heartbeat caps (LplClient.CAPS; `shared`/`luts` only once the server listed them)
APP_CAPS = ["batch", "cancel", "open", "versions", "exports", "place"]
STRIP = ["Grecia", "Athens", "Bnw", "02"]
FOLDER = NAS.split("/")
PHONE = {"id": "android-e2e-phone", "name": "Phone", "os": "android"}

GEN = r"""
import sys, os
from PIL import Image
root, nas = sys.argv[1], sys.argv[2]
d = os.path.join(root, nas); os.makedirs(d, exist_ok=True)
for i in range(8):
    Image.new('RGB', (300, 200), (40 + i * 20, 90, 120)).save(os.path.join(d, 'IMG_%04d.jpg' % (i + 1)))
"""


def main(py: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lpl-place-e2e-"))
    (tmp / "photos").mkdir()
    subprocess.run([py, "-c", GEN, str(tmp / "photos"), NAS], check=True, cwd=str(ROOT / "server"))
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

    got = []          # every job the phone got: {"case", "job", "server_caps"}
    case = ["setup"]
    stop = threading.Event()
    lock = threading.Lock()

    def phone_beats():
        while not stop.is_set():
            try:
                a = call("POST", "/api/agents/heartbeat", {**PHONE, "caps": APP_CAPS, "state": {"working_set": []}, "transfers": []})
                with lock:
                    for j in a.get("jobs", []):
                        got.append({"case": case[0], "job": j, "server_caps": a.get("server_caps")})
                        # report it done at once, as the app does after copying (the next send is a new job)
                        call("POST", "/api/jobs/%d/done" % j["id"], {"status": "done"})
            except Exception as e:  # noqa: BLE001
                print("heartbeat:", e)
            time.sleep(0.7)

    results, links = [], []

    def check(ok, what):
        results.append((bool(ok), what)); print(("PASS " if ok else "FAIL ") + what)

    try:
        for _ in range(200):
            try:
                st = call("GET", "/api/status")
                if st["photos"] == 8 and st["scan"]["state"] == "idle":
                    break
            except Exception:
                pass
            time.sleep(0.2)
        ids = call("POST", "/api/photos/ids", {"sort": [{"f": "name", "d": "asc"}], "filters": {}, "seed": 1})["ids"]
        grecia = call("POST", "/api/series-folders", {"name": "Grecia"})["id"]
        athens = call("POST", "/api/series-folders", {"name": "Athens", "parent_id": grecia})["id"]
        bnwf = call("POST", "/api/series-folders", {"name": "Bnw", "parent_id": athens})["id"]
        s01 = call("POST", "/api/series", {"name": "01", "ids": ids[:3], "folder_id": bnwf})["id"]
        s02 = call("POST", "/api/series", {"name": "02", "ids": ids[3:6], "folder_id": bnwf})["id"]
        bnw = {"grecia": grecia, "athens": athens, "bnw": bnwf, "01": s01, "02": s02}
        print("fixture lanes:", [l["label"] for l in call("GET", f"/api/series-folders/{bnwf}/strip")["lanes"]])
        threading.Thread(target=phone_beats, daemon=True).start()
        time.sleep(1.5)

        def jobs_of(name, wait=6.0):
            t0 = time.time()
            while time.time() - t0 < wait:
                with lock:
                    js = [g for g in got if g["case"] == name]
                if js:
                    return js
                time.sleep(0.3)
            return []

        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True)
            for layout in ("phone", "desktop"):
                if layout == "phone":
                    ctx = browser.new_context(viewport={"width": 412, "height": 915}, has_touch=True, is_mobile=True, device_scale_factor=2, user_agent=UA)
                else:
                    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
                ctx.add_init_script("try { localStorage.setItem('lpl.phone.editTarget', %s); localStorage.setItem('lpl.editDevice', %s) } catch (e) {}"
                                    % (json.dumps(PHONE["id"]), json.dumps(PHONE["id"])))
                pg = ctx.new_page()
                pg.on("pageerror", lambda e: print("pageerror:", e))
                pg.on("request", lambda r: r.url.endswith("/api/jobs") and r.method == "POST" and print("POST /api/jobs", r.post_data))
                yield_cases = SCENARIOS[layout]
                for name, run in yield_cases:
                    case[0] = layout + ":" + name
                    try:
                        run(pg, base, ids, bnw, links, case[0])
                    except Exception as e:  # noqa: BLE001
                        pg.screenshot(path=str(out / (case[0].replace(":", "-") + "-error.png")))
                        check(False, f"{case[0]}: the UI step failed: {str(e)[:300]}")
                        continue
                    js = jobs_of(case[0])
                    places = [g["job"]["payload"].get("place") for g in js]
                    check(bool(js), f"{case[0]}: the phone got a job ({len(js)})")
                    want = STRIP if "strip" in name else FOLDER
                    check(bool(js) and all(pl == want for pl in places), f"{case[0]}: its place is {want} (got {places})")
                    check(all("place" in (g["server_caps"] or []) for g in js), f"{case[0]}: server_caps lists place")
                    for g in js:
                        print("   job", json.dumps(g["job"]), "server_caps", g["server_caps"])
                    pg.screenshot(path=str(out / (case[0].replace(":", "-") + ".png")))
                ctx.close()
            browser.close()
    finally:
        stop.set()
        srv.terminate(); srv.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)
    (out / "jobs.json").write_text(json.dumps({"server": base, "jobs": got, "links": links}, indent=1, ensure_ascii=False))
    for l in links:
        check(l["link"] is None or ("place=" in l["link"]), f"{l['case']}: the hand-off link carries place= ({(l['link'] or 'no link')[:60]}…)")
    bad = [w for ok, w in results if not ok]
    print("\n%d checks, %d failed" % (len(results), len(bad)))
    return 1 if bad else 0


# ---------------------------------------------------------------- the send paths, as the owner taps them
def pick_phone(pg, links=None, case=None):
    """The device sheet: tap "Phone"; then keep the hand-off link the page offers ("Open the darktable app")."""
    r = pg.get_by_role("radio", name="Phone").first
    try:
        r.wait_for(timeout=3000)
        r.click()
    except Exception:  # noqa: BLE001  (the photo page sends to the device chosen before, without the sheet)
        pg.get_by_role("button", name="Phone").first.click() if pg.get_by_role("button", name="Phone").count() else None
    if links is not None:
        try:
            a = pg.get_by_role("link", name="Open the darktable app").first
            a.wait_for(timeout=3000)
            links.append({"case": case, "link": a.get_attribute("href")})
        except Exception:  # noqa: BLE001
            links.append({"case": case, "link": None})


def open_strip(pg, base, card="Grecia"):
    pg.goto(base + "/")
    pg.get_by_role("button", name="Series").last.tap()
    pg.get_by_role("button", name="Open", exact=True).first.tap()   # Grecia (the only top-level card)
    pg.get_by_role("button", name="Strip", exact=True).first.tap()
    expect(pg.locator(".strip.phone")).to_be_visible()
    time.sleep(0.8)


def lane(pg, name):
    return pg.locator(f'section.lane:has(.lane-name:text-is("{name}"))')


def phone_strip_lane(pg, base, ids, fx, links, case):
    """the strip's lane ⋯ menu › Edit in darktable › Phone"""
    open_strip(pg, base)
    lane(pg, "02").locator("button[aria-haspopup]").last.tap()
    pg.get_by_role("menuitem", name="Edit in darktable").first.tap()
    pick_phone(pg, links, case)


def phone_strip_select(pg, base, ids, fx, links, case):
    """tap a photo of strip 02 (selects it), then the selection bar's Edit in darktable › Phone"""
    open_strip(pg, base)
    lane(pg, "02").locator("img").first.tap()
    time.sleep(0.5)
    pg.locator(".strip-sel").get_by_role("button", name="Edit in darktable").tap()
    pick_phone(pg, links, case)


def phone_strip_select_all(pg, base, ids, fx, links, case):
    """the three photos of strip 02 selected (tap, tap, tap), then the selection bar"""
    open_strip(pg, base)
    imgs = lane(pg, "02").locator("img")
    for i in range(3):
        imgs.nth(i).tap(); time.sleep(0.3)
    pg.locator(".strip-sel").get_by_role("button", name="Edit in darktable").tap()
    pick_phone(pg, links, case)


def open_nas_folder(pg, base):
    pg.goto(base + "/")
    pg.get_by_role("button", name="Folders").last.tap()
    time.sleep(0.5)
    pg.get_by_text("2026", exact=True).first.tap(); time.sleep(0.5)
    pg.get_by_text("Acropoli", exact=False).first.tap(); time.sleep(0.8)
    expect(pg.locator(".mgrid button").first).to_be_visible(timeout=10000)


def long_press(pg, loc):
    cdp = pg.context.new_cdp_session(pg)
    b = loc.bounding_box(); x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y, "id": 1}]})
    time.sleep(0.9)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    time.sleep(0.4)


def phone_folder_select(pg, base, ids, fx, links, case):
    """Folders › 2026 › the NAS folder, long press a photo (selects it), the bottom bar's darktable › Phone"""
    open_nas_folder(pg, base)
    long_press(pg, pg.locator(".mgrid button").first)
    pg.get_by_role("button", name="darktable", exact=True).first.tap()
    pick_phone(pg, links, case)


def phone_photo_page(pg, base, ids, fx, links, case):
    """Folders › the NAS folder, tap a photo (photo page), its Edit in darktable (on the device chosen last: Phone)"""
    open_nas_folder(pg, base)
    pg.locator(".mgrid button").nth(1).tap(); time.sleep(0.8)
    pg.get_by_role("button", name="Edit in darktable").first.tap()
    pick_phone(pg, links, case)


def desk_strip_lane(pg, base, ids, fx, links, case):
    """desktop: Series › Grecia › Strip, lane 02 ⋯ › Edit in darktable (device picker: Phone, Send)"""
    pg.goto(base + "/")
    pg.get_by_role("button", name="Series").first.click()
    pg.get_by_text("Grecia", exact=True).first.click(); time.sleep(0.5)
    pg.get_by_role("button", name="Strip", exact=True).first.click(); time.sleep(0.8)
    lane(pg, "02").locator("button[aria-haspopup]").last.click()
    pg.get_by_role("menuitem", name="Edit in darktable").first.click()
    time.sleep(0.5)
    pg.screenshot(path="/tmp/e2e-dbg-d.png")
    pg.get_by_text("Phone", exact=False).last.click()
    pg.get_by_role("button", name="Edit in darktable").last.click()


SCENARIOS = {
    "phone": [("strip-lane-02", phone_strip_lane), ("strip-lane-02-again", phone_strip_lane), ("strip-select-02", phone_strip_select),
              ("folder-select", phone_folder_select), ("photo-page", phone_photo_page)],
    "desktop": [("strip-lane-02", desk_strip_lane)],
}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
