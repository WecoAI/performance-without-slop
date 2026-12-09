"""Workload for domokane/FinancePy::vectorisation_helper.wrapper (financepy/utils/date.py).

Mirrors tests/unit/test_FinBond.py::test_bloomberg_us_treasury_example: build the
2.375% UST Bond and run current yield, YTM (UK_DMO / US_STREET / US_TREASURY), dirty and
clean price, accrued interest, dollar/modified/Macaulay duration and convexity.  The
bond pricing loops compare/subtract Date objects tens of thousands of times, every one
going through the vectorisation_helper wrapper on Date.__gt__/__lt__/__ge__/__le__/
__sub__/__rsub__/__eq__.  A small probe also exercises the wrapper directly: scalar
Date operands, list/tuple/set/numpy/generator iterables and non-Date operands (errors).
"""
import random
import re

import numpy as np

TARGET_MODULES = ["financepy.utils.date"]   # diagnostic only
_ADDR = re.compile(r" at 0x[0-9a-fA-F]+")


def setup():
    global Date, Bond, YTMCalcType, DayCountTypes, FrequencyTypes
    from financepy.utils.date import Date
    from financepy.utils.day_count import DayCountTypes
    from financepy.utils.frequency import FrequencyTypes
    from financepy.products.bonds.bond import YTMCalcType, Bond
    run(make_inputs(0, split="dev"))              # warm numba / caches outside the timed region


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    # canonical Bloomberg example first, then perturbed settlement dates / prices
    cases = [((21, 7, 2017), 99.7808417)]
    for _ in range(9):
        cases.append(((r.randint(1, 28), r.randint(1, 12), r.randint(2011, 2026)),
                      round(r.uniform(92.0, 108.0), 7)))
    probe = [(r.randint(1, 28), r.randint(1, 12), r.randint(2000, 2040)) for _ in range(6)]
    return {"cases": cases, "probe": probe}


def _call(fn):
    try:
        v = fn()
    except Exception as e:  # noqa: BLE001 - errors are part of observable behaviour
        return ["EXC", type(e).__name__, _ADDR.sub(" at 0x?", str(e))]
    return _enc(v)


def _enc(v):
    if isinstance(v, np.ndarray):
        return ["ndarray", str(v.dtype), [_enc(x) for x in v.tolist()]]
    if isinstance(v, (list, tuple)):
        return [type(v).__name__, [_enc(x) for x in v]]
    if isinstance(v, (set, frozenset)):
        return [type(v).__name__, sorted(repr(x) for x in v)]
    if isinstance(v, (bool, np.bool_)):
        return [type(v).__name__, bool(v)]
    if isinstance(v, (int, float, np.integer, np.floating)):
        return [type(v).__name__, repr(float(v))]
    return [type(v).__name__, repr(v)]


def _bond_case(settle, clean_price):
    settle_dt = Date(*settle)
    issue_dt = Date(15, 5, 2010)
    maturity_dt = Date(15, 5, 2027)
    bond = Bond(issue_dt, maturity_dt, 0.02375, FrequencyTypes.SEMI_ANNUAL,
                DayCountTypes.ACT_ACT_ICMA, 0)
    out = [_call(lambda: bond.current_yield(settle_dt, clean_price))]
    ytm = None
    for t in (YTMCalcType.UK_DMO, YTMCalcType.US_STREET, YTMCalcType.US_TREASURY):
        try:
            ytm = bond.yield_to_maturity(settle_dt, clean_price, t)
            out.append(_enc(ytm))
        except Exception as e:  # noqa: BLE001
            out.append(["EXC", type(e).__name__, _ADDR.sub(" at 0x?", str(e))])
    if ytm is None:
        return out
    out.append(_call(lambda: bond.dirty_price_from_ytm(settle_dt, ytm)))
    out.append(_call(lambda: bond.clean_price_from_ytm(settle_dt, ytm)))
    out.append(_call(lambda: bond.accrued_interest(settle_dt, 100.0)))
    out.append(_enc(bond.accrued_days))
    out.append(_call(lambda: bond.dollar_duration(settle_dt, ytm)))
    out.append(_call(lambda: bond.modified_duration(settle_dt, ytm)))
    out.append(_call(lambda: bond.macaulay_duration(settle_dt, ytm)))
    out.append(_call(lambda: bond.convexity_from_ytm(settle_dt, ytm)))
    return out


def _probe(dmy):
    ds = [Date(*x) for x in dmy]
    a, rest = ds[0], ds[1:]
    ops = [
        ("gt", lambda x, y: x > y), ("lt", lambda x, y: x < y), ("ge", lambda x, y: x >= y),
        ("le", lambda x, y: x <= y), ("eq", lambda x, y: x == y), ("ne", lambda x, y: x != y),
        ("sub", lambda x, y: x - y), ("rsub", lambda x, y: x.__rsub__(y)),
    ]
    others = [
        ("date", lambda: rest[0]), ("same", lambda: Date(*dmy[0])), ("list", lambda: list(rest)),
        ("tuple", lambda: tuple(rest)), ("set", lambda: set(rest)), ("empty", lambda: []),
        ("nested", lambda: [rest[:2], rest[2:]]),
        ("ndarray", lambda: np.array(rest, dtype=object)), ("gen", lambda: (d for d in rest)),
        ("dict", lambda: {d: 1 for d in rest}), ("int", lambda: 5), ("float", lambda: 1.5),
        ("none", lambda: None), ("mixed", lambda: [rest[0], 3]),
    ]
    res = []
    for oname, f in ops:
        for name, mk in others:
            res.append([oname, name, _call(lambda: f(a, mk()))])
    return res


def run(inputs):
    return {"bonds": [_bond_case(s, p) for s, p in inputs["cases"]],
            "probe": _probe(inputs["probe"])}


def normalize(out):
    return out
