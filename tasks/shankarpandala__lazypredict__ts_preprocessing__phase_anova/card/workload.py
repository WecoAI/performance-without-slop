"""Workload for shankarpandala/lazypredict::_phase_anova.

Mirrors tests/test_timeseries.py::TestPreprocessing::test_detect_seasonal_period_with_seasonality
(10*sin(2*pi*t/12) + 0.5*noise, n=200, seed 42) and extends it to the series shapes the
detector is designed for (seasonal, seasonal random walk, white noise, AR(1), trend, mixed
periods, degenerate inputs). Every call goes through the public entry point
detect_seasonal_period, which reaches _phase_anova via _seasonal_period_of.
"""
import numpy as np

TARGET_MODULES = ["lazypredict.ts_preprocessing"]   # diagnostic only


def setup():
    global target
    from lazypredict.ts_preprocessing import detect_seasonal_period as target
    run(make_inputs(0, split="dev"))


def _series(rng, k):
    n = [200, 365, 500, 730][k % 4]
    p = [7, 12, 24, 52, 30][k % 5]
    t = np.arange(n, dtype=float)
    kind = k % 6
    if kind == 0:
        y = 10 * np.sin(2 * np.pi * t / p) + rng.randn(n) * 0.5
    elif kind == 1:
        y = np.cumsum(rng.randn(n)) + 3 * np.sin(2 * np.pi * t / p)
    elif kind == 2:
        y = rng.randn(n)
    elif kind == 3:
        y = 0.05 * t + np.sin(2 * np.pi * t / p) + rng.randn(n)
    elif kind == 4:
        y = np.sin(2 * np.pi * t / p) + 0.5 * np.sin(2 * np.pi * t / (2 * p + 1)) + rng.randn(n) * 0.3
    else:
        e = rng.randn(n)
        y = np.zeros(n)
        for i in range(1, n):
            y[i] = 0.7 * y[i - 1] + e[i]
    return y, (min(365, n // 2) if k % 7 == 3 else 365)


def make_inputs(seed, split="dev"):
    rng = np.random.RandomState((seed if split == "dev" else seed + 100_000) % 2 ** 32)
    cases = []
    # The repository benchmark series itself.
    bench = np.random.RandomState(42)
    t = np.arange(200, dtype=float)
    cases.append((10 * np.sin(2 * np.pi * t / 12) + bench.randn(200) * 0.5, 365))
    for k in range(36):
        cases.append(_series(rng, k))
    # Edge cases: short, constant, non-finite, exact periodic (zero within variance), list input.
    cases.append((np.array([1.0, 2.0, 3.0]), 365))
    cases.append((np.full(50, 3.0), 365))
    cases.append((np.r_[np.ones(20), np.nan], 365))
    cases.append((np.tile([1.0, 4.0, 2.0, -3.0, 0.5], 20), 365))
    cases.append(([float(v) for v in np.sin(np.arange(60) * 2 * np.pi / 6)], 10))
    return cases


def run(inputs):
    out = []
    for y, max_period in inputs:
        try:
            out.append(target(y, max_period=max_period))
        except Exception as e:  # pragma: no cover - captured for equality
            out.append(e)
    return out


def normalize(out):
    res = []
    for v in out:
        if isinstance(v, Exception):
            res.append(["exc", type(v).__name__, str(v)])
        else:
            res.append([type(v).__name__, None if v is None else int(v)])
    return res
