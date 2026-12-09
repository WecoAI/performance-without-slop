"""Workload for domokane/FinancePy::black_scholes_fd.
Mirrors tests/unit/test_finite_difference.py::test_american_put (plus small coverage cases
from the same test module so every branch a fix might touch is checked)."""
import math
import random

TARGET_MODULES = ["financepy.models.finite_difference"]   # diagnostic only


def setup():
    global target, OptionTypes, Date, G_DAYS_IN_YEAR
    import os, tempfile
    # fresh per-process numba cache: no stale cache entries shared between trees
    os.environ["NUMBA_CACHE_DIR"] = tempfile.mkdtemp(prefix="pb-numba-")
    from financepy.models.finite_difference import black_scholes_fd as target
    from financepy.utils.global_types import OptionTypes
    from financepy.utils.date import Date
    from financepy.utils.global_vars import G_DAYS_IN_YEAR
    run(make_inputs(0, split="dev"))              # numba compile outside the timed region


def make_inputs(seed, split="dev"):
    from financepy.utils.global_types import OptionTypes
    from financepy.utils.date import Date
    from financepy.utils.global_vars import G_DAYS_IN_YEAR
    tte = (Date(1, 1, 2021) - Date(1, 1, 2016)) / G_DAYS_IN_YEAR
    r = random.Random(seed if split == "dev" else seed + 100_000)
    s_main = 50.0 * (0.9 + 0.2 * r.random())   # seed-dependent spot around the test's 50.0
    s_cov = 0.9 + 0.2 * r.random()
    cases = []
    # the repo benchmark: test_american_put
    cases.append(dict(spot_price=s_main, volatility=0.40, time_to_expiry=tte, strike_price=50.0,
                      risk_free_rate=0.06, dividend_yield=0.05, digital=0,
                      opt_type_value=OptionTypes.AMERICAN_PUT.value, smooth=0, theta=0.5, wind=0,
                      num_std=5, num_steps_per_year=100, num_samples=10000, update=False))
    # small coverage cases (cheap): option types, smooth/digital, theta, wind, update
    base = dict(spot_price=s_cov, volatility=0.2, time_to_expiry=5, strike_price=1.025,
                risk_free_rate=0.04, dividend_yield=0.07, digital=False, smooth=False,
                theta=0.5, wind=0, num_std=5, num_steps_per_year=10, num_samples=100, update=False)
    for ot in (OptionTypes.EUROPEAN_CALL, OptionTypes.EUROPEAN_PUT,
               OptionTypes.AMERICAN_CALL, OptionTypes.AMERICAN_PUT):
        for extra in ({}, {"smooth": True}, {"digital": True}, {"digital": True, "smooth": True},
                      {"theta": 1.0}, {"theta": 0.0, "num_samples": 40}, {"wind": -1}, {"wind": 1},
                      {"wind": 2}, {"update": True}, {"num_steps_per_year": None},
                      {"time_to_expiry": 0.0}, {"risk_free_rate": 0.0, "dividend_yield": 0.0}):
            c = dict(base, opt_type_value=ot.value)
            c.update(extra)
            cases.append(c)
    # error paths
    cases.append(dict(base, opt_type_value=OptionTypes.EUROPEAN_CALL.value, spot_price=-1.0))
    cases.append(dict(base, opt_type_value=OptionTypes.EUROPEAN_CALL.value, theta=1.5))
    cases.append(dict(base, opt_type_value=OptionTypes.EUROPEAN_CALL.value, num_samples=2))
    return cases


def run(inputs):
    out = []
    for kw in inputs:
        try:
            out.append(("ok", target(**kw)))
        except Exception as e:  # noqa: BLE001
            out.append(("err", type(e).__name__, str(e)))
    return out


def _norm(v):
    if isinstance(v, float) or type(v).__module__ == "numpy":
        f = float(v)
        return [type(v).__name__, "nan" if math.isnan(f) else f.hex()]
    return [type(v).__name__, repr(v)]


def normalize(out):
    res = []
    for item in out:
        if item[0] == "ok":
            res.append(["ok", _norm(item[1])])
        else:
            res.append(list(item))
    return res
