"""Seeded mirror of benchmarks.bench_backtest.EvalKernels.time_bca_boot_conf."""
import hashlib
import math

import numpy as np
from numba import njit

TARGET_MODULES = ["pybroker.eval"]


@njit
def _rng_probe():
    return np.random.random(4)


@njit
def _ordered_stat(x):
    total = 0.0
    for i in range(len(x)):
        total += (i + 1) * x[i]
    return total


@njit
def _signed_zero_stat(x):
    return np.copysign(0.0, x[0])


@njit
def _raising_stat(x):
    if len(x) == 3:
        raise ValueError("statistic rejected leave-one-out sample")
    return np.sum(x)


def setup():
    global target, seed_rng, stats
    from pybroker.eval import (
        bca_boot_conf, _seed_bootstrap, sharpe_ratio,
        profit_factor, log_profit_factor, max_drawdown,
    )
    target = bca_boot_conf
    seed_rng = _seed_bootstrap
    stats = {
        "sharpe": sharpe_ratio,
        "profit": profit_factor,
        "log_profit": log_profit_factor,
        "drawdown": max_drawdown,
        "ordered": _ordered_stat,
        "raising": _raising_stat,
        "signed_zero": _signed_zero_stat,
    }
    run(make_inputs(0))


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    # Exact benchmark dimensions/distribution; vary the data between pairs.
    cases = [("benchmark", rng.normal(0.0, 1.0, 5_000), 200, "sharpe")]
    values = rng.normal(0, 1, 17)
    for stat in ("sharpe", "profit", "log_profit", "drawdown", "ordered"):
        for label, x, n_boot in (
            ("mixed", values.copy(), 31),
            ("empty", np.empty(0), 7),
            ("singleton", np.array([1.25]), 7),
            ("zeros", np.zeros(5), 7),
            ("constant", np.full(5, -2.0), 7),
            ("strided", values[::-2], 13),
            ("float32", values.astype(np.float32), 13),
            ("single_boot", values[:4].copy(), 1),
            ("invalid_zero", values[:4].copy(), 0),
            ("invalid_negative", np.empty(0), -2),
        ):
            cases.append((stat + ":" + label, x, n_boot, stat))
    cases.append(("raising", values[:4].copy(), 11, "raising"))
    # Equal numeric values may still differ observably by their zero sign.
    # A partition-based quantile selection must preserve that contract too.
    for n_boot in (31, 63):
        signs = np.array([-1., 1., -1., 1., -1., 1., 1.])
        x = signs * rng.uniform(0.5, 3.0, len(signs))
        cases.append(("signed_zero:" + str(n_boot), x, n_boot, "signed_zero"))
    return int(seed % (2**32)), cases


def run(inputs):
    seed, cases = inputs
    seed_rng(seed)
    results = []
    for label, x, n_boot, stat in cases:
        try:
            result = ("return", target(x, n_boot, stats[stat]))
        except Exception as exc:
            result = ("raise", type(exc).__module__, type(exc).__qualname__, str(exc), exc.args)
        results.append((label, result, x))
    return results, _rng_probe()


def normalize(out):
    """Preserve type, field/element order, exact values, errors and input state."""
    typ = type(out).__module__ + "." + type(out).__qualname__
    if isinstance(out, np.ndarray):
        return {"type": typ, "dtype": out.dtype.str, "shape": list(out.shape),
                "strides": list(out.strides), "writeable": bool(out.flags.writeable),
                "values_sha256": hashlib.sha256(out.tobytes(order="C")).hexdigest()}
    if isinstance(out, (tuple, list)):
        result = {"type": typ, "items": [normalize(v) for v in out]}
        if hasattr(out, "_fields"):
            result["fields"] = list(out._fields)
        return result
    if isinstance(out, dict):
        return {"type": typ, "items": [[normalize(k), normalize(v)] for k, v in out.items()]}
    if isinstance(out, (float, np.floating)):
        return {"type": typ, "value": float(out).hex()}
    if isinstance(out, (int, np.integer)):
        return {"type": typ, "value": int(out)}
    if out is None or isinstance(out, (str, bool)):
        return {"type": typ, "value": out}
    raise TypeError("Unsupported result type: " + typ)
