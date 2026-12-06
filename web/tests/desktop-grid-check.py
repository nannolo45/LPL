# SPDX-License-Identifier: GPL-3.0-or-later
"""The desktop grid stays quick after scrolling far (6 Dec 2026): with 20,000 photos loaded, a filter click used to
take over a second here (every tile was on the page); now the grid draws only the rows near the view.

Optional, not part of `npm test`: needs `playwright` and Google Chrome. Run `npm run build` in web/ first.

    python web/tests/desktop-grid-check.py <python with server/requirements.txt and pillow> [photos, default 24000]

Prints the time from a click on a rating filter to the new photos, at 300 and at 20,000 photos loaded, then checks
that the page keeps its length whichever rows are drawn, shift-click selects a range, rows stay full when the
window gets narrower, and closing the large view brings a photo back into view when its rows were not drawn."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[2]
PY = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 24000
tmp = Path(tempfile.mkdtemp(prefix='lpl-repro-'))
from PIL import Image
src = tmp / 'a.jpg'; Image.new('RGB', (300, 200), (90, 120, 150)).save(src)
for d in range(30):
    f = tmp / 'photos' / '2026' / ('2026-10-%02d_day' % (d + 1)); f.mkdir(parents=True)
    for i in range(N // 30): shutil.copy(src, f / ('IMG_%02d_%04d.jpg' % (d, i)))
s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
base = 'http://127.0.0.1:%d' % port
env = dict(os.environ, PHOTO_ROOT=str(tmp / 'photos'), DATA_DIR=str(tmp / 'data'), WEB_DIR=str(ROOT / 'web' / 'dist'), PORT=str(port), HOST='127.0.0.1', LPL_PASSWORD='', SCAN_INTERVAL='0', LOG_LEVEL='WARNING')
srv = subprocess.Popen([PY, '-m', 'lpl.main'], cwd=str(ROOT / 'server'), env=env)
def call(m, p, b=None):
    req = urllib.request.Request(base + p, data=json.dumps(b).encode() if b is not None else None, method=m, headers={'content-type': 'application/json'})
    return json.loads(urllib.request.urlopen(req, timeout=300).read())
try:
    for _ in range(600):
        try:
            st = call('GET', '/api/status')
            if st['photos'] >= N and st['scan']['state'] == 'idle': break
        except Exception: pass
        time.sleep(0.5)
    print('photos', st['photos'])
    ids = call('POST', '/api/photos/ids', {'filters': {}, 'sort': []})['ids']
    [call('POST', '/api/meta', {'ids': ids[::3][i*500:(i+1)*500], 'rating': 3}) for i in range(16)]
    t = time.time(); call('POST', '/api/photos/query', {'filters': {'ratings': [3]}, 'sort': [{'f': 'taken', 'd': 'asc'}], 'limit': 300}); print('server query s', round(time.time() - t, 3))
    with sync_playwright() as pw:
        br = pw.chromium.launch(channel='chrome', headless=True)
        for name, vp in (('desktop', (1400, 900)), ('phone', (390, 844))):
            pg = br.new_context(viewport={'width': vp[0], 'height': vp[1]}).new_page()
            pg.goto(base); pg.wait_for_selector('[data-pid]')
            scroller = '.scroll' if name == 'desktop' else None
            if name == 'desktop':
                for depth in (0, 20000):
                    if depth:
                        for _ in range(400):
                            pg.evaluate("document.querySelector('.scroll').scrollTop = 1e9"); pg.wait_for_timeout(250)
                            if pg.evaluate("document.querySelectorAll('[data-pid]').length + [...document.querySelectorAll('[data-has]')].reduce((a, e) => a + e.dataset.has.split(' ').length, 0)") >= depth: break
                    n0 = pg.locator('[data-pid]').count()
                    for k in range(2):
                        r = pg.evaluate("""async () => {
                          const b = [...document.querySelectorAll('button.chip')].find(x => x.innerText.trim() === '★3')
                          const before = document.querySelector('.ctxbar b').innerText, n = document.querySelectorAll('[data-pid]').length + [...document.querySelectorAll('[data-has]')].reduce((a, e) => a + e.dataset.has.split(' ').length, 0)
                          const t0 = performance.now(); b.click(); const t1 = performance.now()
                          await new Promise(r => requestAnimationFrame(() => setTimeout(r, 0))); const t2 = performance.now()
                          while (document.querySelector('.ctxbar b').innerText === before) await new Promise(r => setTimeout(r, 10))
                          const t3 = performance.now()
                          await new Promise(r => requestAnimationFrame(() => setTimeout(r, 0))); const t4 = performance.now()
                          return {tiles: n, click_ms: Math.round(t1 - t0), first_paint_ms: Math.round(t2 - t0), new_photos_ms: Math.round(t3 - t0), painted_ms: Math.round(t4 - t0)}
                        }""")
                        print(name, r)
                # heights: the page is as long whichever parts are drawn
                for _ in range(60):
                    pg.evaluate("document.querySelector('.scroll').scrollTop = 1e9"); pg.wait_for_timeout(200)
                    if pg.evaluate("document.querySelectorAll('[data-pid]').length + [...document.querySelectorAll('[data-has]')].reduce((a, e) => a + e.dataset.has.split(' ').length, 0)") >= 5000: break
                pg.wait_for_timeout(500)
                info = lambda: pg.evaluate("(() => { const e = document.querySelector('.scroll'); return {h: e.scrollHeight, top: Math.round(e.scrollTop), tiles: document.querySelectorAll('[data-pid]').length, ghosts: document.querySelectorAll('[data-has]').length} })()")
                a1 = info(); pg.evaluate("document.querySelector('.scroll').scrollTop = 0"); pg.wait_for_timeout(500); a2 = info()
                pg.evaluate("document.querySelector('.scroll').scrollTop = 30000"); pg.wait_for_timeout(500); a3 = info()
                print('bottom', a1, 'top', a2, 'middle', a3); assert a1['h'] == a2['h'] == a3['h'], 'page length changes'
                assert a3['tiles'] < 700 and a3['top'] == 30000
                # select a photo in the middle, then one with shift: the range
                tiles = pg.locator('[data-pid]'); k = tiles.count() // 2
                tiles.nth(k).locator('button').click(); tiles.nth(k + 3).locator('button').click(modifiers=['Shift'])
                assert pg.locator('.tile.sel').count() == 4, pg.locator('.tile.sel').count()
                pid = tiles.nth(k).get_attribute('data-pid')
                # thumbnail size: columns follow, no ragged rows inside a group
                rag = "(() => { const c = +getComputedStyle(document.querySelector('.scroll')).getPropertyValue('--cols'); return [c, [...document.querySelectorAll('.group')].every(g => [...g.querySelectorAll('.grid.win')].slice(0, -1).every(x => (x.dataset.has ? x.dataset.has.split(' ').length : x.children.length) % c === 0))] })()"
                print('cols, full rows', pg.evaluate(rag)); assert pg.evaluate(rag)[1]
                pg.set_viewport_size({'width': 1100, 'height': 800}); pg.wait_for_timeout(400); print('narrower: cols, full rows', pg.evaluate(rag)); assert pg.evaluate(rag)[1]
                # go to the top, then "show in library" style: a photo whose part is not drawn comes into view
                pg.evaluate("document.querySelector('.scroll').scrollTop = 0"); pg.wait_for_timeout(400)
                assert pg.locator(f'[data-pid="{pid}"]').count() == 0
                pg.keyboard.press('Enter'); pg.wait_for_timeout(600)  # large view of the selected photo
                pg.keyboard.press('Escape'); pg.wait_for_timeout(800)  # closing it brings the photo into view
                vis = pg.evaluate("id => { const t = document.querySelector(`[data-pid=\"${id}\"]`), e = document.querySelector('.scroll'); if (!t) return 'not drawn'; const a = e.getBoundingClientRect(), b = t.getBoundingClientRect(); return b.top >= a.top && b.bottom <= a.bottom }", pid)
                print('photo back in view after closing the large view:', vis)
            pg.close()
        br.close()
finally:
    srv.terminate(); shutil.rmtree(tmp, ignore_errors=True)
