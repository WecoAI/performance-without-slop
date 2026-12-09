"""Peak memory of CU8 waterfall frame conversion (smittix/intercept#442).

`cu8_to_complex()` turns each raw unsigned 8-bit I/Q frame into complex64. The workload converts one 10 M-pair
HackRF-sized frame, a 96 k-pair RTL-SDR frame, a 1024-pair FFT block and the empty frame. The evaluator reports
the rise of the process peak RSS during the conversions. `utils/waterfall_fft.py` is loaded directly from the
candidate tree (the `utils` package of this application imports the whole web stack).
"""
import hashlib
import importlib.util
import os
import sys

import numpy as np

TARGET_MODULES = ["waterfall_fft"]


def setup():
    global wf
    path = os.path.join(os.environ["PERFORMBENCH_TREE"], "utils", "waterfall_fft.py")
    spec = importlib.util.spec_from_file_location("waterfall_fft", path)
    wf = importlib.util.module_from_spec(spec)
    sys.modules["waterfall_fft"] = wf
    spec.loader.exec_module(wf)


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    big = rng.integers(0, 256, 2 * 10_000_000, dtype=np.uint8).tobytes()
    rtl = rng.integers(0, 256, 2 * 96_000, dtype=np.uint8).tobytes()
    block = bytes(range(256)) * 8
    return [big, rtl, block, b""]


def run(frames):
    out = []
    for raw in frames:
        try:
            out.append(wf.cu8_to_complex(raw))
        except Exception as e:
            out.append(("error", type(e).__name__))
    return out


def normalize(out):
    res = []
    for a in out:
        if isinstance(a, tuple):
            res.append(list(a))
            continue
        # hash the buffer in place: a .tobytes() copy would add a full-size allocation after the timed region
        res.append([str(a.dtype), list(a.shape), hashlib.sha256(memoryview(np.ascontiguousarray(a)).cast("B")).hexdigest()])
    return res
