"""Workload for rgaveiga/optionlab::ranges.

Mirrors tests/test_benchmarks.py::test_benchmark_run_strategy_array_model: run_strategy
with model="array" (1M lognormal terminal prices) on the covered-call strategy, which reaches
optionlab.profit.ranges via support.get_pop -> _get_profit_range. A few small extra payloads
(multi-range strategies, profit target, loss limit) widen semantic coverage at negligible cost.
"""
import datetime as dt
import hashlib

import numpy as np

TARGET_MODULES = ["optionlab.profit", "optionlab.support"]   # diagnostic only

REPS = 2

COVERED_CALL_LEGS = [
    {"type": "stock", "n": 100, "action": "buy"},
    {"type": "call", "strike": 185.0, "premium": 4.1, "n": 100, "action": "sell"},
]

STRANGLE_LEGS = [
    {"type": "call", "strike": 185.0, "premium": 4.1, "n": 100, "action": "buy"},
    {"type": "put", "strike": 150.0, "premium": 3.0, "n": 100, "action": "buy"},
]

BUTTERFLY_LEGS = [
    {"type": "call", "strike": 160.0, "premium": 13.0, "n": 100, "action": "buy"},
    {"type": "call", "strike": 170.0, "premium": 7.5, "n": 200, "action": "sell"},
    {"type": "call", "strike": 180.0, "premium": 4.0, "n": 100, "action": "buy"},
]


def _nvidia():
    stockprice = 168.99
    return dict(
        stock_price=stockprice,
        volatility=0.483,
        start_date=dt.date(2023, 1, 16),
        target_date=dt.date(2023, 2, 17),
        interest_rate=0.045,
        min_stock=stockprice - 100.0,
        max_stock=stockprice + 100.0,
    )


def _terminal(nvidia, rng, size):
    time_to_target = 24 / 252
    log_mean = (
        np.log(nvidia["stock_price"])
        + (nvidia["interest_rate"] - 0.5 * nvidia["volatility"] ** 2) * time_to_target
    )
    log_sigma = nvidia["volatility"] * np.sqrt(time_to_target)
    return rng.lognormal(log_mean, log_sigma, size)


def setup():
    global run_strategy
    from optionlab import run_strategy
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    nvidia = _nvidia()
    rng = np.random.default_rng(42 + seed + (0 if split == "dev" else 100_000))
    main = nvidia | {
        "strategy": COVERED_CALL_LEGS,
        "model": "array",
        "array": _terminal(nvidia, rng, 1_000_000),
    }
    extras = [
        nvidia | {"strategy": STRANGLE_LEGS, "model": "array",
                  "array": _terminal(nvidia, rng, 2_000),
                  "profit_target": 500.0, "loss_limit": -300.0, "price_step": 0.37},
        nvidia | {"strategy": BUTTERFLY_LEGS, "model": "array",
                  "array": _terminal(nvidia, rng, 2_000),
                  "profit_target": 200.0, "loss_limit": -100.0, "price_step": 0.5},
        nvidia | {"strategy": COVERED_CALL_LEGS, "model": "array",
                  "array": _terminal(nvidia, rng, 2_000),
                  "profit_target": 1500.0, "loss_limit": -2000.0,
                  "min_stock": 150.0, "max_stock": 160.0, "price_step": 0.01},
    ]
    return [main] * REPS + extras


def run(inputs):
    out = []
    for payload in inputs:
        try:
            out.append(run_strategy(payload))
        except Exception as exc:  # noqa: BLE001 - exceptions are observable results
            out.append(exc)
    return out


def _value(x):
    if isinstance(x, np.ndarray):
        a = np.ascontiguousarray(x)
        return ["ndarray", str(a.dtype), list(a.shape), hashlib.sha256(a.tobytes()).hexdigest()]
    if isinstance(x, (list, tuple)):
        return [type(x).__name__, [_value(v) for v in x]]
    if isinstance(x, dict):
        return ["dict", [[str(k), _value(v)] for k, v in x.items()]]
    if isinstance(x, (float, np.floating)):
        return [type(x).__name__, repr(float(x))]
    if isinstance(x, (bool, int, str, type(None), np.integer, np.bool_)):
        return [type(x).__name__, repr(x)]
    if isinstance(x, (dt.date, dt.datetime)):
        return [type(x).__name__, x.isoformat()]
    if hasattr(x, "__dict__"):
        return [type(x).__name__, _value(dict(vars(x)))]
    return [type(x).__name__, repr(x)]


def normalize(out):
    res = []
    for o in out:
        if isinstance(o, Exception):
            res.append(["exception", type(o).__name__, str(o)])
        else:
            res.append(_value(o))
    return res
