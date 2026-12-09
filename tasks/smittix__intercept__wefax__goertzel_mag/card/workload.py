"""Workload for smittix/intercept::_goertzel_mag (utils/wefax.py).

Mirrors tests/test_wefax.py::TestWeFaxDecoder::test_goertzel_mag_detects_tone,
test_goertzel_mag_rejects_wrong_freq and test_detect_tone_start, scaled up to what the live
decoder loop (WeFaxDecoder._decode_thread) does: 100 ms chunks of 22050 Hz int16 PCM,
converted to float64, are passed to _detect_tone(START_TONE_FREQ, threshold=2.5) while
scanning and _detect_tone(STOP_TONE_FREQ, threshold=2.5) while receiving. Every
_detect_tone call runs _goertzel_mag five times. The simulated broadcast is: noise /
carrier, a 300 Hz start tone, frequency-modulated image audio, a 450 Hz stop tone.
A few direct _goertzel_mag probes (edge lengths, the repo-test tones) and the
_estimate_frequency fallback of _decode_line on short pixel windows are recorded too.
"""
import math
import random

import numpy as np

TARGET_MODULES = ["utils.wefax"]   # diagnostic only

SR = 22050
CHUNK = SR // 10       # 2205 samples, the live read size
SCAN_CHUNKS = 120      # 12 s searching for the start tone
IMAGE_CHUNKS = 120     # 12 s receiving the image, checking for the stop tone
PROBES = 16
PIXEL_WINDOWS = 8


def setup():
    global wefax
    import utils.wefax as wefax
    run(make_inputs(0))


def _pcm(audio):
    # Same int16 -> float64 conversion as the decoder loop.
    raw = np.clip(np.rint(audio * 32767.0), -32768, 32767).astype(np.int16)
    return raw.astype(np.float64) / 32768.0


def _stream(r, rng):
    t = np.arange(CHUNK) / SR
    scan, image = [], []
    start_at = r.randrange(SCAN_CHUNKS // 4, SCAN_CHUNKS // 2)
    stop_at = r.randrange(IMAGE_CHUNKS // 2, 3 * IMAGE_CHUNKS // 4)
    for i in range(SCAN_CHUNKS):
        phase = r.uniform(0.0, 2 * math.pi)
        if i >= start_at:
            audio = r.uniform(0.4, 0.8) * np.sin(2 * np.pi * 300.0 * t + phase)
            audio = audio + r.uniform(0.0, 0.08) * np.sin(2 * np.pi * 1900.0 * t)
        else:
            audio = r.uniform(0.1, 0.5) * np.sin(2 * np.pi * r.uniform(1450.0, 2350.0) * t + phase)
        audio = audio + rng.normal(scale=r.choice([0.0, 0.01, 0.05]), size=CHUNK)
        scan.append(_pcm(audio))
    for i in range(IMAGE_CHUNKS):
        if i >= stop_at:
            audio = r.uniform(0.4, 0.8) * np.sin(2 * np.pi * 450.0 * t + r.uniform(0.0, 6.0))
        else:
            freqs = 1900.0 + 400.0 * np.sin(2 * np.pi * r.uniform(1.0, 40.0) * t + r.uniform(0.0, 6.0))
            audio = r.uniform(0.3, 0.7) * np.sin(np.cumsum(2 * np.pi * freqs / SR))
        audio = audio + rng.normal(scale=r.choice([0.0, 0.02]), size=CHUNK)
        image.append(_pcm(audio))
    return scan, image


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    rng = np.random.default_rng(r.randrange(2 ** 32))
    scan, image = _stream(r, rng)
    tt = np.arange(SR) / SR
    probes = [
        (np.sin(2 * np.pi * 1900.0 * tt)[:2205], 1900.0, SR),
        (np.sin(2 * np.pi * 1900.0 * tt)[:2205], 300.0, SR),
        (np.sin(2 * np.pi * 300.0 * tt)[:2205], 300.0, SR),
        (np.zeros(0), 300.0, SR),
        (np.zeros(2205), 1500.0, SR),
    ]
    for _ in range(PROBES):
        n = r.choice([1, 2, 7, 64, 441, 2205, 4410])
        probes.append((rng.uniform(-1.0, 1.0, size=n), r.uniform(200.0, 2600.0), r.choice([SR, 11025, 48000])))
    windows = []
    for _ in range(PIXEL_WINDOWS):
        n = r.choice([6, 7, 64])
        f = r.uniform(1400.0, 2400.0)
        windows.append(np.sin(2 * np.pi * f * np.arange(n) / SR + r.uniform(0.0, 6.0)))
    return {"scan": scan, "image": image, "probes": probes, "windows": windows}


def run(inputs):
    detect = wefax._detect_tone
    scan = [detect(s, wefax.START_TONE_FREQ, SR, threshold=2.5) for s in inputs["scan"]]
    image = [detect(s, wefax.STOP_TONE_FREQ, SR, threshold=2.5) for s in inputs["image"]]
    probes = []
    for samples, freq, sr in inputs["probes"]:
        try:
            probes.append(("ok", wefax._goertzel_mag(samples, freq, sr)))
        except Exception as e:  # noqa: BLE001
            probes.append(("err", type(e).__name__, str(e)))
    freqs = [wefax._estimate_frequency(w, SR, wefax.BLACK_FREQ - 200, wefax.WHITE_FREQ + 200) for w in inputs["windows"]]
    return scan, image, probes, freqs


def _num(x):
    if isinstance(x, float):   # np.float64 is a float subclass
        return ["float", float(x)]
    return [type(x).__name__, repr(x)]


def _flag(x):
    if isinstance(x, (bool, np.bool_)):
        return ["bool", bool(x)]
    return [type(x).__name__, repr(x)]


def normalize(out):
    scan, image, probes, freqs = out
    return {
        "scan": [_flag(x) for x in scan],
        "image": [_flag(x) for x in image],
        "probes": [[p[0], _num(p[1])] if p[0] == "ok" else list(p) for p in probes],
        "freqs": [_num(f) for f in freqs],
    }
