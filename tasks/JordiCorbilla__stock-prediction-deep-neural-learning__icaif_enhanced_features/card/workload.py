"""Workload for JordiCorbilla/stock-prediction-deep-neural-learning::enhanced_features.

Mirrors tests/test_icaif.py::test_features_cannot_see_future_steps: 30 stocks x 20 steps x 3 base
features (normal(0, .1), float32), full history plus its 10-step prefix, repeated over several
seeds, plus the sequence_features lookbacks and a few edge/error inputs.
"""
import hashlib

import numpy as np

TARGET_MODULES = ["quant_forecast_lab.icaif"]   # diagnostic only


def setup():
    global target, sequence
    from quant_forecast_lab.icaif import enhanced_features as target
    from quant_forecast_lab.icaif import sequence_features as sequence
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    base_seed = 7 + seed if split == "dev" else 100_000 + seed
    cases = []
    for k in range(10):
        rng = np.random.default_rng(base_seed + 1000 * k)
        base = rng.normal(0, .1, (30, 20, 3)).astype("float32")
        cases.append(("f", base))
        cases.append(("f", base[:, :10]))
    rng = np.random.default_rng(base_seed + 77)
    long = rng.normal(0, .1, (30, 40, 3)).astype("float32")
    cases.append(("s", long, 20))
    cases.append(("s", long, 15))
    cases.append(("s", long, 10))
    cases.append(("f", rng.normal(0, .3, (5, 60, 3))))            # float64 input, longer history
    cases.append(("f", np.zeros((30, 20, 3), dtype="float32")))   # constant -> volatility floor
    cases.append(("f", rng.normal(0, .1, (30, 2, 3)).astype("float32")))  # shortest valid history
    bad = rng.normal(0, .1, (30, 20, 3)).astype("float32")
    bad[3, 5, 1] = np.nan
    cases.append(("f", bad))                                      # non-finite
    cases.append(("f", rng.normal(0, .1, (30, 1, 3))))            # too short
    neg = rng.normal(0, .1, (4, 12, 3))
    neg[2, 7, 0] = -60.0
    cases.append(("f", neg))                                      # invalid return
    return cases


def run(inputs):
    out = []
    for case in inputs:
        try:
            if case[0] == "f":
                out.append(target(case[1]))
            else:
                out.append(sequence(case[1], case[2]))
        except Exception as exc:  # noqa: BLE001
            out.append(exc)
    return out


def normalize(out):
    res = []
    for r in out:
        if isinstance(r, BaseException):
            res.append({"exc": type(r).__name__, "msg": str(r)})
        else:
            # Input passthrough, cumulative logs and the zero acceleration warm-up are compared bit-exactly
            # (SHA-256 of the float32 bytes). Trend bands lie in [-1, 1] and can flip one float32 ulp under a
            # reordered (still correct) prefix regression, so they are hashed on a 1e-5 grid (-0.0 folded
            # into 0.0). Acceleration from step 9 on (window sums) is compared within the card tolerance.
            bands = np.round(r[..., 4].astype(float), 5) + 0.0
            res.append({"type": type(r).__name__, "dtype": str(r.dtype), "shape": list(r.shape),
                        "exact_sha256": hashlib.sha256(np.ascontiguousarray(r[..., :4]).tobytes()).hexdigest(),
                        "bands_sha256": hashlib.sha256(bands.tobytes()).hexdigest(),
                        "warmup_sha256": hashlib.sha256(np.ascontiguousarray(r[:, :9, 5]).tobytes()).hexdigest(),
                        "acceleration": np.round(r[:, 9:, 5].astype(float), 7).ravel().tolist()})
    return res
