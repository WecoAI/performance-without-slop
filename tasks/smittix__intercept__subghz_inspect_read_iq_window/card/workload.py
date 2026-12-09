"""Workload for smittix/intercept::read_iq_window (utils/subghz_inspect.py).

Mirrors the repository benchmark (peak memory of reading the longest offline
Sub-GHz inspect window): 2.0 s of a HackRF cs8 capture at the mode default
2_000_000 samples/s (8 MB on disk, 4e6 complex samples), read through
utils.subghz_inspect.read_iq_window, the first step of inspect_window.
The harness measures peak traced allocation (tracemalloc, which also tracks
numpy buffers) around run(); the returned arrays stay alive while measured.
A few small edge windows (offset start, odd tail byte, past EOF, empty,
negative start, missing file) pin behaviour and cost nothing.
"""
import hashlib
import os
import random
from pathlib import Path

import numpy as np

TARGET_MODULES = ["utils.subghz_inspect"]

SAMPLE_RATE = 2_000_000
FILE_SECONDS = 2.5
WINDOW_SECONDS = 2.0  # MAX_WINDOW_SECONDS in utils/subghz_inspect.py
MAIN = "capture.cs8"
ODD = "odd.cs8"


def _write_captures():
    n = int(SAMPLE_RATE * FILE_SECONDS)
    t = np.arange(n, dtype=np.float64)
    rng = np.random.default_rng(1234)
    noise = rng.integers(-20, 21, size=(2, n))
    # OOK-like bursts over a noise floor, covering the full int8 range incl. -128
    key = (np.sin(2.0 * np.pi * t / 400_000.0) > 0.3)
    i = np.clip(np.rint(np.sin(2.0 * np.pi * t / 80.0) * 127.0 * key) + noise[0], -128, 127)
    q = np.clip(np.rint(np.cos(2.0 * np.pi * t / 80.0) * 128.0 * key) + noise[1], -128, 127)
    raw = np.empty(n * 2, dtype=np.int8)
    raw[0::2] = i.astype(np.int8)
    raw[1::2] = q.astype(np.int8)
    raw.tofile(MAIN)
    # 1001 bytes: odd length, so a window reaching EOF ends on half a sample
    small = (np.arange(1001, dtype=np.int64) * 37 % 256 - 128).astype(np.int8)
    small.tofile(ODD)


def setup():
    global target
    from utils.subghz_inspect import read_iq_window as target
    _write_captures()
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    start = r.randrange(0, 200_000) / SAMPLE_RATE  # within the 0.5 s of slack in the file
    return [
        (MAIN, SAMPLE_RATE, start, WINDOW_SECONDS),
        (MAIN, SAMPLE_RATE, 0.0, 0.001),
        (MAIN, SAMPLE_RATE, FILE_SECONDS - 0.0004, 0.001),   # crosses EOF
        (ODD, 1000, 0.37, 1.0),                            # odd tail byte dropped
        (ODD, 1000, 0.0, 0.0),                             # empty window
        (ODD, 1000, -0.2, 0.01),                           # negative start clamps to 0
        (ODD, 1000, 5.0, 1.0),                             # past EOF
        (ODD, 1000, 0.2501, 0.0302),                       # fractional sample positions
        ("missing.cs8", 1000, 0.0, 1.0),
    ]


def run(inputs):
    outs = []
    for name, rate, start, dur in inputs:
        try:
            outs.append(target(Path(name), rate, start, dur))
        except Exception as e:  # noqa: BLE001
            outs.append(e)
    return outs


def _norm_one(a):
    if isinstance(a, BaseException):
        return {"error": type(a).__name__, "args": [repr(x) for x in a.args]}
    if not isinstance(a, np.ndarray):
        return {"type": type(a).__name__, "repr": repr(a)}
    head = a.ravel()[:4].tolist()
    tail = a.ravel()[-4:].tolist()
    return {
        "type": type(a).__name__,
        "dtype": str(a.dtype),
        "shape": list(a.shape),
        "c_contiguous": bool(a.flags.c_contiguous),
        "writeable": bool(a.flags.writeable),
        "sha256": hashlib.sha256(np.ascontiguousarray(a).view(np.uint8)).hexdigest(),  # no 32 MB copy
        "head": [[float(np.real(v)), float(np.imag(v))] for v in head],
        "tail": [[float(np.real(v)), float(np.imag(v))] for v in tail],
    }


def normalize(out):
    return [_norm_one(a) for a in out]
