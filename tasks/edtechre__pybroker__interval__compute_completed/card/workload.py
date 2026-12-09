"""Workload for edtechre/pybroker::_compute_completed.

Mirrors benchmarks.bench_common.IntervalCompression.time_compress_5m_large:
``compress`` of 252*390 one-minute bars into "5m" bars. A few small extra
cases (calendar/duration intervals, gaps, trailing partial bins, single bin)
pin the edge behaviour of the ``completed`` alignment map.
"""
import hashlib

import numpy as np

TARGET_MODULES = ["pybroker.interval"]   # diagnostic only

LARGE_MINUTE_BARS = 252 * 390


def setup():
    global compress
    from pybroker.interval import compress
    run(make_inputs(0, split="dev"))


def _minute_bars(start, n, rng):
    dates = (np.datetime64(start, "ns")
             + np.arange(n, dtype=np.int64) * np.timedelta64(60, "s"))
    close = np.linspace(100.0, 110.0, n) + rng.normal(0.0, 0.01, n)
    return (dates.astype("datetime64[ns]"), close, close + 0.5, close - 0.5,
            close, np.ones(n))


def make_inputs(seed, split="dev"):
    rng = np.random.default_rng(seed if split == "dev" else seed + 100_000)
    off = int(rng.integers(0, 5))
    cases = [(_minute_bars(f"2020-01-06T09:{30 + off:02d}", LARGE_MINUTE_BARS,
                           rng), "5m")]
    # gappy intraday bars (irregular spacing) with trailing partial bins
    n = 997
    steps = rng.integers(1, 7, n).astype(np.int64)
    d = (np.datetime64("2021-03-01T09:30", "ns")
         + np.cumsum(steps) * np.timedelta64(60, "s")).astype("datetime64[ns]")
    c = 50.0 + rng.normal(0, 1, n).cumsum()
    small = (d, c, c + 1.0, c - 1.0, c, rng.random(n))
    for iv in ("5m", "15m", "1h", "daily", "2h"):
        cases.append((small, iv))
    daily = np.datetime64("2020-01-02", "ns") + np.arange(400) * np.timedelta64(1, "D")
    cd = 10.0 + rng.random(400)
    dbars = (daily.astype("datetime64[ns]"), cd, cd + 1, cd - 1, cd, np.ones(400))
    for iv in ("weekly", "monthly", "quarterly", "yearly"):
        cases.append((dbars, iv))
    one = tuple(a[:3] for a in small)
    cases.append((one, "daily"))           # a single (forming) bin
    cases.append((tuple(a[:1] for a in small), "5m"))
    return cases


def run(inputs):
    out = []
    for arrays, iv in inputs:
        try:
            out.append(compress(*arrays, iv))
        except Exception as e:  # noqa: BLE001
            out.append(e)
    return out


def _arr(a):
    """Exact digest of an array: type, dtype, shape and raw bytes (NaN-safe)."""
    if a is None:
        return None
    t = type(a).__name__
    a = np.asarray(a)
    raw = np.ascontiguousarray(a).tobytes()
    return [t, str(a.dtype), list(a.shape), hashlib.sha256(raw).hexdigest(),
            a[:3].astype(str).tolist() if a.ndim == 1 else None]


def normalize(out):
    res = []
    for r in out:
        if isinstance(r, Exception):
            res.append(["exc", type(r).__name__, str(r)])
            continue
        bars, completed = r
        res.append([
            type(bars).__name__,
            {k: _arr(getattr(bars, k)) for k in
             ("open", "high", "low", "close", "volume", "dates", "vwap")},
            {k: _arr(v) for k, v in bars.custom.items()},
            type(bars.custom).__name__,
            type(completed).__name__,
            _arr(completed),
        ])
    return res
