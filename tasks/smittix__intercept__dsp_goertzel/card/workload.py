"""Workload for smittix/intercept::goertzel (utils/sstv/dsp.py).

Mirrors tests/test_sstv_decoder.py::TestVISDetector::test_preamble_tone_before_leader: a
VIS header (optionally preceded by a 1500 Hz preamble, every tone shifted by an SSB tuning
offset) is fed in 100 ms chunks to VISDetector, whose per-window tone classification calls
goertzel(). Seeds vary the VIS code, offset, preamble and a little additive noise. A few
direct goertzel() probes on assorted window lengths/frequencies are recorded too.
"""
import math
import random

import numpy as np

TARGET_MODULES = ["utils.sstv.dsp", "utils.sstv.vis"]   # diagnostic only

CASES = 2       # VIS headers per sample
PROBES = 24     # direct goertzel() calls per sample


def setup():
    global goertzel, VISDetector, C
    from utils.sstv import constants as C
    from utils.sstv.dsp import goertzel
    from utils.sstv.vis import VISDetector
    run(make_inputs(0))


def _shifted_vis(vis_code, offset, preamble_s, noise, rng):
    # Same construction as generate_shifted_vis() in the repo test (lead_samples=4800).
    sr = C.SAMPLE_RATE
    bits = [(vis_code >> i) & 1 for i in range(8)]
    seq = [(C.FREQ_BLACK, preamble_s)] if preamble_s else []
    seq += [(C.FREQ_LEADER, 0.300), (C.FREQ_SYNC, 0.010), (C.FREQ_LEADER, 0.300), (C.FREQ_SYNC, 0.030)]
    seq += [(C.FREQ_VIS_BIT_1 if b else C.FREQ_VIS_BIT_0, 0.030) for b in bits]
    seq += [(C.FREQ_VIS_BIT_1 if sum(bits) % 2 else C.FREQ_VIS_BIT_0, 0.030), (C.FREQ_SYNC, 0.030), (C.FREQ_BLACK, 0.2)]
    freqs = np.concatenate([np.full(int(d * sr), f + offset, dtype=np.float64) for f, d in seq])
    tones = 0.5 * np.sin(np.cumsum(2 * np.pi * freqs / sr))
    audio = np.concatenate([np.zeros(4800), tones])
    if noise:
        audio = audio + rng.normal(scale=noise, size=len(audio))
    return audio


def make_inputs(seed):
    r = random.Random(seed)
    rng = np.random.default_rng(seed)
    codes = sorted(C.VIS_CODES)
    cases = []
    for i in range(CASES):
        code = 60 if i == 0 else r.choice(codes)
        offset = float(r.choice([0, 100, 200, -150]) if i == 0 else r.uniform(-200.0, 200.0))
        preamble = 0.5 if i == 0 else r.choice([0.0, 0.25, 0.5])
        noise = 0.0 if i == 0 else r.choice([0.0, 0.02, 0.05])
        cases.append(_shifted_vis(code, offset, preamble, noise, rng))
    probes = []
    for _ in range(PROBES):
        n = r.choice([0, 1, 13, 16, 100, 480, 480, 1440])
        freq = r.uniform(900.0, 2600.0)
        sr = r.choice([C.SAMPLE_RATE, C.SAMPLE_RATE, 8000, 11025])
        probes.append((rng.uniform(-1.0, 1.0, size=n), freq, sr))
    return {"cases": cases, "probes": probes}


def run(inputs):
    chunk = C.SAMPLE_RATE // 10
    results = []
    for audio in inputs["cases"]:
        det = VISDetector()
        res = None
        for i in range(0, len(audio), chunk):
            res = det.feed(audio[i:i + chunk])
            if res is not None:
                break
        buf = det.remaining_buffer
        results.append((res, det.freq_offset, det.state.value, len(buf), float(np.sum(buf)) if len(buf) else 0.0))
    probes = []
    for samples, freq, sr in inputs["probes"]:
        try:
            probes.append(("ok", goertzel(samples, freq, sr)))
        except Exception as e:  # noqa: BLE001
            probes.append(("err", type(e).__name__, str(e)))
    return results, probes


def _num(x):
    if isinstance(x, float):   # np.float64 is a float subclass
        return ["float", float(x)]
    return [type(x).__name__, repr(x)]


def normalize(out):
    results, probes = out
    norm_cases = []
    for res, off, state, nbuf, bufsum in results:
        norm_cases.append([None if res is None else [type(res).__name__, int(res[0]), type(res[0]).__name__, str(res[1])],
                           _num(off), state, nbuf, bufsum])
    norm_probes = [[p[0], _num(p[1])] if p[0] == "ok" else list(p) for p in probes]
    return {"cases": norm_cases, "probes": norm_probes}
