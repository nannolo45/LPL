# SPDX-License-Identifier: GPL-3.0-or-later
"""Zips whose every byte is known before the first is sent (2 Jan 2027).

Tom downloaded series as originals + XMP on his phone (LPL's Android shell hands downloads to Android's download
manager) and got: no progress at all, a series in two files, and a zip of almost 1 GB that showed one photo. The old
zip was streamed as written: no Content-Length (so no progress and no way to tell a cut-off download from a whole
one), no resume, and each entry's size and CRC came after its data (a data descriptor), which streaming readers such
as the ones Android file managers use cannot handle for stored entries: they stop after the first file.

Here the zip is laid out in advance. Each file's CRC-32 is computed first (the "preparing" step the page shows with
progress, cached by path, size and mtime), so every local header carries the real size and CRC and there is no data
descriptor. The download then has an exact Content-Length, an ETag and byte ranges, so the download manager shows
progress and resumes a dropped connection instead of restarting or keeping half a file. Entries are stored (photos do
not compress); ZIP64 fields are used only where sizes or offsets need them."""
import hashlib
import os
import struct
import threading
import time
import zlib
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Tuple, Union

CHUNK = 1 << 20
LIMIT = 0x7FFFFFFF      # past this a size or offset goes in ZIP64 fields (as Python's zipfile does, for old readers)
_crc_cache: dict = {}
_crc_lock = threading.Lock()
CRC_CACHE_MAX = 200000


def _key(st: os.stat_result, path: Path):
    return (str(path), st.st_size, st.st_mtime_ns)


def cached_crc(path: Path) -> Optional[int]:
    try:
        st = path.stat()
    except OSError:
        return None
    with _crc_lock:
        return _crc_cache.get(_key(st, path))


def crc_of(path: Path, progress: Optional[Callable[[int], None]] = None, stop: Optional[threading.Event] = None) -> int:
    """The file's CRC-32 (cached). progress(n) is told each chunk read. Raises OSError; InterruptedError on stop."""
    st = path.stat()
    k = _key(st, path)
    with _crc_lock:
        if k in _crc_cache:
            if progress:
                progress(st.st_size)
            return _crc_cache[k]
    crc = 0
    with path.open("rb") as f:
        while True:
            if stop is not None and stop.is_set():
                raise InterruptedError("stopped")
            b = f.read(CHUNK)
            if not b:
                break
            crc = zlib.crc32(b, crc)
            if progress:
                progress(len(b))
    with _crc_lock:
        if len(_crc_cache) >= CRC_CACHE_MAX:
            _crc_cache.clear()
        _crc_cache[k] = crc & 0xFFFFFFFF
    return crc & 0xFFFFFFFF


def _dos_time(t: float) -> Tuple[int, int]:
    y, mo, d, h, mi, s = time.localtime(max(t, 315532800))[:6]
    return (h << 11) | (mi << 5) | (s // 2), ((y - 1980) << 9) | (mo << 5) | d


Piece = Union[bytes, Tuple[Path, int]]   # bytes to send as they are, or (file, its size)


class Layout:
    """The zip as a list of pieces; size and etag known. Entries: (path on disk, name in the zip) or (bytes, name)."""

    def __init__(self, entries: List[Tuple[Union[Path, bytes], str]]):
        self.pieces: List[Piece] = []
        central = []
        off = 0
        sig = hashlib.sha1()
        for src, name in entries:
            nb = name.encode("utf-8")
            if isinstance(src, bytes):
                size, crc, mtime = len(src), zlib.crc32(src) & 0xFFFFFFFF, time.time()
            else:
                st = src.stat()
                size, mtime = st.st_size, st.st_mtime
                crc = crc_of(src)
                if src.stat().st_size != size:
                    raise OSError("%s changed while it was read" % name)
            t, d = _dos_time(mtime)
            big = size > LIMIT
            extra = struct.pack("<HHQQ", 1, 16, size, size) if big else b""
            s32 = 0xFFFFFFFF if big else size
            ver = 45 if big else 20
            hdr = struct.pack("<IHHHHHIIIHH", 0x04034B50, ver, 0x0800, 0, t, d, crc, s32, s32, len(nb), len(extra)) + nb + extra
            self.pieces.append(hdr)
            self.pieces.append(src if isinstance(src, bytes) else (src, size))
            central.append((nb, crc, size, off, t, d))
            sig.update(b"%s\0%d\0%d\0" % (nb, size, crc))
            off += len(hdr) + size
        cd_start = off
        cd = bytearray()
        for nb, crc, size, loff, t, d in central:
            z = b""
            s32 = size
            o32 = loff
            if size > LIMIT:
                z += struct.pack("<QQ", size, size)
                s32 = 0xFFFFFFFF
            if loff > LIMIT:
                z += struct.pack("<Q", loff)
                o32 = 0xFFFFFFFF
            extra = struct.pack("<HH", 1, len(z)) + z if z else b""
            ver = 45 if z else 20
            cd += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, ver | (3 << 8), ver, 0x0800, 0, t, d, crc, s32, s32,
                              len(nb), len(extra), 0, 0, 0, 0o100644 << 16, o32) + nb + extra
        n = len(central)
        cd_size = len(cd)
        tail = bytearray(cd)
        if n >= 0xFFFF or cd_size > LIMIT or cd_start > LIMIT:
            z64 = cd_start + cd_size
            tail += struct.pack("<IQHHIIQQQQ", 0x06064B50, 44, 45, 45, 0, 0, n, n, cd_size, cd_start)
            tail += struct.pack("<IIQI", 0x07064B50, 0, z64, 1)
            tail += struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, min(n, 0xFFFF), min(n, 0xFFFF),
                                min(cd_size, 0xFFFFFFFF), 0xFFFFFFFF, 0)
        else:
            tail += struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, n, n, cd_size, cd_start, 0)
        self.pieces.append(bytes(tail))
        self.size = sum(len(p) if isinstance(p, bytes) else p[1] for p in self.pieces)
        self.etag = '"%s-%d"' % (sig.hexdigest()[:20], self.size)

    def read(self, start: int = 0, end: Optional[int] = None) -> Iterator[bytes]:
        """Bytes start..end (inclusive) of the zip. A file that shrank since the layout raises OSError, so the
        download breaks off (and is resumed or retried) rather than ending with a wrong file."""
        end = self.size - 1 if end is None else end
        pos = 0
        for p in self.pieces:
            plen = len(p) if isinstance(p, bytes) else p[1]
            a, b = max(start, pos), min(end + 1, pos + plen)
            if a < b:
                if isinstance(p, bytes):
                    yield p[a - pos:b - pos]
                else:
                    with p[0].open("rb") as f:
                        f.seek(a - pos)
                        left = b - a
                        while left > 0:
                            chunk = f.read(min(CHUNK, left))
                            if not chunk:
                                raise OSError("%s is shorter than when the download began" % p[0])
                            left -= len(chunk)
                            yield chunk
            pos += plen
            if pos > end:
                break
