"""Workload for ashuttl/linecast::_unfilter_paeth.

Mirrors tests/test_png_decode.py: PNGs are built from raw scanlines with the
exact inverse of each filter and decoded through the public decode_rgba.
The timed image is one 256 by 256 RGB tile with Paeth on every scanline (the
shape of a terrarium elevation tile); small Paeth images at every pixel
width (1-4 bytes) with noisy content ride along so the comparison covers
every branch of the predictor.
"""
import hashlib
import math
import random
import struct
import zlib

TARGET_MODULES = ["linecast._png"]   # diagnostic only

_SIG = b"\x89PNG\r\n\x1a\n"


def _chunk(ctype, data):
    return (struct.pack(">I", len(data)) + ctype + data
            + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF))


def _paeth_png(width, height, color_type, bpp, rows, ftypes=None):
    """PNG bytes for raw rows, every scanline Paeth-filtered unless ftypes says otherwise."""
    prev = bytes(width * bpp)
    body = bytearray()
    for y, row in enumerate(rows):
        ft = 4 if ftypes is None else ftypes[y]
        enc = bytearray(len(row))
        for i, v in enumerate(row):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            elif ft == 3:
                pred = (a + b) >> 1
            elif ft == 2:
                pred = b
            elif ft == 1:
                pred = a
            else:
                pred = 0
            enc[i] = (v - pred) & 0xFF
        body.append(ft)
        body += enc
        prev = row
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (_SIG + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(body), 1))
            + _chunk(b"IEND", b""))


def _tile(r, w=256, h=256):
    """Smooth RGB height field, terrarium style."""
    ox, oy = r.uniform(0, 50), r.uniform(0, 50)
    sx, sy = r.uniform(13, 21), r.uniform(9, 14)
    base = r.randrange(40, 120)
    rows = []
    for y in range(h):
        row = bytearray(w * 3)
        for x in range(w):
            e = (base + x // 3 + y // 5
                 + int(12 * math.sin((x + ox) / sx) + 8 * math.cos((y + oy) / sy))) & 255
            i = x * 3
            row[i] = e
            row[i + 1] = (40 + e // 2 + r.randrange(3)) & 255
            row[i + 2] = r.randrange(256)       # fractional metres: noise
        rows.append(bytes(row))
    return _paeth_png(w, h, 2, 3, rows)


def setup():
    global decode_rgba, PNGError
    from linecast._png import decode_rgba, PNGError
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    pngs = [_tile(r)]
    # every pixel width, noisy bytes, Paeth rows mixed with the other filters
    for color_type, bpp in ((0, 1), (4, 2), (2, 3), (6, 4)):
        w, h = r.randrange(1, 24), r.randrange(2, 12)
        rows = [bytes(r.randrange(256) for _ in range(w * bpp)) for _ in range(h)]
        pngs.append(_paeth_png(w, h, color_type, bpp, rows))
        ftypes = [r.choice((4, 4, 0, 1, 2, 3)) for _ in range(h)]
        pngs.append(_paeth_png(w, h, color_type, bpp, rows, ftypes))
    return pngs


def run(inputs):
    out = []
    for png in inputs:
        try:
            out.append(decode_rgba(png))
        except Exception as exc:                # noqa: BLE001 - recorded, compared
            out.append(exc)
    return out


def normalize(out):
    res = []
    for item in out:
        if isinstance(item, BaseException):
            res.append(["exc", type(item).__name__, str(item)])
        else:
            w, h, rgba = item
            res.append(["ok", type(item).__name__, type(w).__name__, w, type(h).__name__, h,
                        type(rgba).__name__, len(rgba), hashlib.sha256(bytes(rgba)).hexdigest()])
    return res
