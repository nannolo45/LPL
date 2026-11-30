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


def test_looks_sideways():
    assert media.looks_sideways((600, 400), 6000, 4000, 6)
    assert not media.looks_sideways((400, 600), 6000, 4000, 6)
    assert not media.looks_sideways((600, 400), 6000, 4000, 1)
    assert not media.looks_sideways((500, 500), 6000, 4000, 6)
    assert not media.looks_sideways((600, 400), None, None, 6)


@pytest.fixture()
def turned(client):
    """Photo 1 made a portrait camera JPEG for the test (orientation 6, sensor 120 x 80); put back afterwards."""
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


def test_uploaded_preview_rendered_sideways_is_turned(client, turned):
    """A renderer that ignored the orientation (no tag, the sensor's shape): turned by the photo's orientation."""
    buf = io.BytesIO()
    Image.new("RGB", (120, 80)).save(buf, "JPEG")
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
