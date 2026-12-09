"""Workload for lululu811/zettaranc-skill::calculate_brick_value.

Follows the upstream caller detect_four_brick_system (modules/indicators/price_patterns/brick.py:190-192 at
base_sha), which calls calculate_brick_value(klines[:i]) on every prefix of a kline series; it is reached from
detect_brick_signals (modules/strategies/sell_signals.py:280,288) in the per-day loop of detect_all_strategies
over a 120-day series (tests/test_strategies.py::TestDetectAllStrategies::test_with_data).

Timed: calculate_brick_value on the prefixes of length 0..120 of N_SERIES seeded 120-day series (uptrend,
random walk, random walk with flat HHV == LLV stretches, random walk with falling stretches that close on the
low), then on N_AGAIN of those prefixes a second time. Before each call two bars inside the prefix get new
high/low/close values (one of the first four bars and one bar anywhere in the prefix), so no two calls get
the same values, and a result remembered for the same list or bar objects is wrong and fails the output check.
run() changes the bars it is given; the harness builds new inputs for every run.
"""
import math
import os
import random
import tempfile
from datetime import datetime, timedelta

TARGET_MODULES = ["modules.indicators.price_patterns.brick"]  # diagnostic only

_TMP = tempfile.mkdtemp(prefix="pb_brick_")
os.environ.update({"DATA_MODE": "websearch", "DB_PATH": os.path.join(_TMP, "test.db"), "DATA_DIR": _TMP})
for _k in ("TUSHARE_TOKEN", "HITHINK_FINANCE_API_KEY", "HITHINK_FINANCE_API_URL"):
    os.environ.pop(_k, None)

N_SERIES = 36
MAX_LEN = 120
N_AGAIN = 8  # per series: prefixes called a second time, after their bars changed


def setup():
    global DailyData, calculate_brick_value
    from modules.indicators import DailyData
    from modules.indicators.price_patterns.brick import calculate_brick_value
    run(make_inputs(0, split="dev"))


def _uptrend(n, ts_code, start_price=100.0, daily_pct=0.5, vol_base=10000):
    # same generator as tests/conftest.py::generate_uptrend_klines
    rows = []
    dt = datetime.strptime("20250601", "%Y%m%d")
    price = start_price
    for i in range(n):
        prev_price = price
        price *= 1 + daily_pct / 100
        vol = vol_base * (1 + i * 0.01)
        prev_close = rows[-1]["close"] if rows else price * 0.995
        rows.append(_row(ts_code, dt, prev_price, price * 1.01, prev_price * 0.99, price, vol, prev_close, rows))
        dt += timedelta(days=1)
    return rows


def _walk(r, n, ts_code, flat_every=0, slide_every=0):
    rows = []
    dt = datetime.strptime("20250101", "%Y%m%d")
    price = r.uniform(5, 200)
    for i in range(n):
        o = price
        if flat_every and i % flat_every < 5:
            c = h = l = o  # flat bars -> HHV == LLV branches
        elif slide_every and i % slide_every >= slide_every // 2:
            h = o  # falling bars that close on the low -> the "brick = 0" branch on long lists
            c = l = o * math.exp(-abs(r.gauss(0, 0.025)))
        else:
            c = o * math.exp(r.gauss(0, 0.025))
            h = max(o, c) * (1 + r.random() * 0.02)
            l = min(o, c) * (1 - r.random() * 0.02)
        vol = r.uniform(5000, 50000)
        prev_close = rows[-1]["close"] if rows else o
        rows.append(_row(ts_code, dt, o, h, l, c, vol, prev_close, rows))
        price = c
        dt += timedelta(days=1)
    return rows


def _row(ts_code, dt, o, h, l, c, vol, prev_close, rows):
    prev_vol = rows[-1]["vol"] if rows else vol
    return {
        "ts_code": ts_code, "trade_date": dt.strftime("%Y%m%d"), "open": o, "high": h, "low": l, "close": c,
        "vol": vol, "amount": c * vol, "pct_chg": (c - prev_close) / prev_close * 100, "prev_close": prev_close,
        "prev_vol": prev_vol, "is_rise": c > prev_close, "is_beidou": vol >= prev_vol * 2,
        "is_suoliang": vol <= prev_vol * 0.5, "is_jiayin": c < o and c > prev_close, "is_yinxian": c < o,
        "is_fangliang_yinxian": c < o and vol > prev_vol,
    }


def _daily(rows):
    return [
        DailyData(ts_code=x["ts_code"], trade_date=x["trade_date"], open=x["open"], high=x["high"], low=x["low"],
                  close=x["close"], vol=x["vol"], amount=x["amount"], pct_chg=x["pct_chg"], prev_close=x["prev_close"])
        for x in rows
    ]


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    series = []
    for j in range(N_SERIES):
        kind = j % 4
        if kind == 0:
            rows = _uptrend(MAX_LEN, "600519.SH", start_price=r.uniform(20, 200), daily_pct=r.uniform(0.1, 0.9))
        else:
            rows = _walk(r, MAX_LEN, f"{600000 + r.randrange(1000)}.SH", flat_every=17 if kind == 2 else 0,
                         slide_every=40 if kind == 3 else 0)
        # one entry per call: prefix length, then (bar index, factor) for the two bars changed before the call
        plan = [(0, 0, 1.0, 0, 1.0)]
        for n in [*range(1, MAX_LEN + 1), *(r.randrange(12, MAX_LEN + 1) for _ in range(N_AGAIN))]:
            plan.append((n, r.randrange(min(n, 4)), r.uniform(0.97, 1.03), r.randrange(n), r.uniform(0.97, 1.03)))
        series.append((_daily(rows), plan))
    return series


def _safe(f, *a):
    try:
        v = f(*a)
        return [type(v).__name__, v]
    except Exception as e:  # noqa: BLE001
        return ["EXC", type(e).__name__, str(e)]


def run(inputs):
    out = []
    for k, plan in inputs:
        vals = []
        for n, p, f, q, g in plan:
            if n:
                bar = k[p]
                bar.high *= f; bar.low *= f; bar.close *= f  # noqa: E702
                bar = k[q]
                bar.high *= g; bar.low *= g; bar.close *= g  # noqa: E702
            vals.append(_safe(calculate_brick_value, k[:n]))
        out.append(vals)
    return out


def normalize(out):
    def conv(v):
        if isinstance(v, float):
            return ["f", repr(v)]
        if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
            return [type(v).__name__, v]
        if isinstance(v, dict):
            return ["d", [[str(k), conv(x)] for k, x in v.items()]]
        if isinstance(v, (list, tuple)):
            return [type(v).__name__, [conv(x) for x in v]]
        return [type(v).__name__, repr(v)]
    return conv(out)
