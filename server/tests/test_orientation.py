# SPDX-License-Identifier: GPL-3.0-or-later
"""Previews are upright (docs/phone-fixes-1.md fix 2): a JPEG's EXIF orientation is applied when its previews are made,
when a rendered preview is uploaded, and previews already stored sideways are made again once."""
import io
from pathlib import Path

import pytest
from PIL import Image

from lpl import db, media, scanner


def rotated_jpeg(path_or_buf, orientation: int, size=(120, 80)):
    """A landscape sensor image (left half red, right half blue) with an EXIF orientation tag, as a camera writes it."""
    img = Image.new("RGB", size, (0, 0, 255))
    img.paste((255, 0, 0), (0, 0, size[0] // 2, size[1]))
    ex = Image.Exif()
    ex[0x0112] = orientation
    img.save(path_or_buf, "JPEG", quality=95, exif=ex)


@pytest.mark.parametrize("o,shape,top", [(1, (120, 80), None), (3, (120, 80), None), (6, (80, 120), "red"), (8, (80, 120), "blue"),
                                         (5, (80, 120), "red"), (7, (80, 120), "blue")])
def test_jpeg_preview_is_upright(tmp_path: Path, o, shape, top):
    f = tmp_path / ("o%d.jpg" % o)
    rotated_jpeg(f, o)
    img = media.load_image(f, "jpg", o)
    assert img.size == shape
    if top:  # 6: the sensor's left (red) ends at the top; 8: at the bottom
        r, g, b = img.getpixel((40, 10))
        assert (r > 200 and b < 60) if top == "red" else (b > 200 and r < 60), (o, (r, g, b))


def test_tag_only_known_to_exiftool(tmp_path: Path):
    """No tag Pillow can read, but exiftool reported 6 (e.g. only in XMP): exiftool's value is applied."""
    f = tmp_path / "plain.jpg"
    Image.new("RGB", (120, 80)).save(f, "JPEG")
    assert media.load_image(f, "jpg", 6).size == (80, 120)


def test_rotate_covers_all_orientations():
    img = Image.new("RGB", (30, 20))
    assert [media._rotate(img, o).size for o in range(1, 9)] == [(30, 20)] * 4 + [(20, 30)] * 4


def test_unturned_render():
    assert media.unturned_render((600, 400), 6000, 4000, 6)          # exactly the unturned original
    assert media.unturned_render((1920, 1281), 6000, 4000, 8)        # rounding
    assert not media.unturned_render((400, 600), 6000, 4000, 6)      # upright
    assert not media.unturned_render((600, 400), 6000, 4000, 1)      # not turned by its orientation
    assert not media.unturned_render((1600, 900), 6000, 4000, 6)     # a 16:9 landscape crop of a portrait: left alone
    assert not media.unturned_render((500, 500), 6000, 4000, 6)
    assert not media.unturned_render((600, 400), None, None, 6)


@pytest.fixture()
def turned(client):
    """Photo 1 made a portrait camera JPEG for the test (orientation 6, sensor 120 x 80); put back afterwards."""
    import time
    for _ in range(200):  # the scan's own previews are made in the background: let them finish first
        if not scanner.status.get("previews_pending"):
            break
        time.sleep(0.05)
    c = db.conn()
    old = c.execute("SELECT width, height, orientation, preview_state, preview_ver FROM photos WHERE id=1").fetchone()
    t, l = media.preview_paths(1, 0)
    saved = {p: p.read_bytes() for p in (t, l) if p.is_file()}
    with db.write_lock:
        c.execute("UPDATE photos SET width=120, height=80, orientation=6 WHERE id=1")
        c.commit()
    yield 1
    with db.write_lock:
        c.execute("UPDATE photos SET width=?, height=?, orientation=?, preview_state=?, preview_ver=? WHERE id=1", tuple(old))
        c.commit()
    for p, b in saved.items():
        p.write_bytes(b)


def preview_size(pid, s="l"):
    t, l = media.preview_paths(pid, 0)
    with Image.open(l if s == "l" else t) as im:
        return im.size


def test_uploaded_preview_with_tag_is_turned(client, turned):
    buf = io.BytesIO()
    rotated_jpeg(buf, 6)
    assert client.post("/api/photos/1/preview", content=buf.getvalue(), headers={"content-type": "image/jpeg"}).status_code == 200
    assert preview_size(1) == (80, 120) and preview_size(1, "t") == (80, 120)


def test_landscape_render_of_portrait_photo_is_kept(client, turned):
    """A render with the original's landscape shape (a crop, a deliberate flip) is stored as it comes: no guessing."""
    buf = io.BytesIO()
    Image.new("RGB", (120, 80)).save(buf, "JPEG")
    client.post("/api/photos/1/preview", content=buf.getvalue(), headers={"content-type": "image/jpeg"})
    assert preview_size(1) == (120, 80)


def test_render_said_unturned_is_turned(client, turned):
    """oriented=0: the uploader says its render did not apply the camera's orientation."""
    buf = io.BytesIO()
    img = Image.new("RGB", (120, 80), (0, 0, 255))
    img.paste((255, 0, 0), (0, 0, 60, 80))
    img.save(buf, "JPEG")
    client.post("/api/photos/1/preview?oriented=0", content=buf.getvalue(), headers={"content-type": "image/jpeg"})
    assert preview_size(1) == (80, 120)
    t, l = media.preview_paths(1, 0)
    with Image.open(l) as im:
        r, g, b = im.convert("RGB").getpixel((40, 10))
    assert r > 200 and b < 60  # orientation 6: the sensor's left (red) at the top


def test_darktable_export_tag_1_is_kept(client, turned):
    """darktable's exports are already turned and carry Orientation = 1 (src/common/exif.cc dt_exif_read_blob)."""
    buf = io.BytesIO()
    ex = Image.Exif()
    ex[0x0112] = 1
    Image.new("RGB", (80, 120)).save(buf, "JPEG", exif=ex)
    client.post("/api/photos/1/preview", content=buf.getvalue(), headers={"content-type": "image/jpeg"})
    assert preview_size(1) == (80, 120)


def test_upright_upload_is_kept(client, turned):
    buf = io.BytesIO()
    Image.new("RGB", (80, 120)).save(buf, "JPEG")
    client.post("/api/photos/1/preview", content=buf.getvalue(), headers={"content-type": "image/jpeg"})
    assert preview_size(1) == (80, 120)


def test_sideways_previews_are_made_again(client, turned):
    t, l = media.preview_paths(1, 0)
    media.save_previews(Image.new("RGB", (120, 80)), 1)  # stored sideways, as before the fix
    v0 = db.conn().execute("SELECT preview_ver FROM photos WHERE id=1").fetchone()[0]
    assert scanner.fix_sideways_previews() == 1
    assert not t.exists() and not l.exists()
    r = db.conn().execute("SELECT preview_state, preview_ver FROM photos WHERE id=1").fetchone()
    assert r["preview_state"] == 0 and r["preview_ver"] == v0 + 1
    media.save_previews(Image.new("RGB", (80, 120)), 1)  # upright now: nothing to do
    assert scanner.fix_sideways_previews() == 0
    media.save_previews(Image.new("RGB", (160, 90)), 1)  # a 16:9 landscape crop: not provably wrong, left alone
    assert scanner.fix_sideways_previews() == 0 and l.exists()
