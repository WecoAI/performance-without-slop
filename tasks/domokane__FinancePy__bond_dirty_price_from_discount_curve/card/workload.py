"""Workload for domokane/FinancePy::Bond.dirty_price_from_discount_curve.

Mirrors the bond leg of tests/unit/test_model_rates_bdt.py::test_bdt_example_two:
a coupon bond is priced off a DiscountCurve built from knot dates and
exp(-r t) discount factors, through Bond.clean_price_from_discount_curve and
Bond.dirty_price_from_discount_curve. Curves and bonds are built in
make_inputs (outside the timed region); run() only makes the pricing calls.
Every bond is priced exactly once per run, so its post-call state is captured
losslessly in normalize().
"""
from array import array
import contextlib
import gc
from operator import attrgetter
import hashlib
import io
import random
import warnings
from enum import Enum

TARGET_MODULES = ["financepy.products.bonds.bond"]
_DATE_XL = attrgetter("excel_dt")


def setup():
    global np, Bond, Date, DiscountCurve, FlatDiscountCurve, InterpTypes
    global FrequencyTypes, DayCountTypes, CalendarTypes, G_DAYS_IN_YEAR
    with contextlib.redirect_stdout(io.StringIO()):
        import numpy as np
        from financepy.products.bonds.bond import Bond
        from financepy.utils.date import Date
        from financepy.utils.global_vars import G_DAYS_IN_YEAR
        from financepy.utils.frequency import FrequencyTypes
        from financepy.utils.day_count import DayCountTypes
        from financepy.utils.calendar import CalendarTypes
        from financepy.market.curves.discount_curve import DiscountCurve
        from financepy.market.curves.flat_discount_curve import FlatDiscountCurve
        from financepy.market.curves.interpolator import InterpTypes
    run(make_inputs(0, split="dev"))
    # Move the imported modules (numpy, scipy, numba, financepy: ~160k objects)
    # into the permanent GC generation so that a full collection landing in a
    # sample walks only the per-sample inputs (~2 ms) instead of the whole
    # interpreter heap (~35 ms). Same for baseline and candidate; GC stays on.
    gc.collect()
    gc.freeze()


def _knot_curve(anchor, years, rate, n_knots=11, interp=None, slope=0.0):
    # Same construction as the repository benchmark.
    times = np.linspace(0, years, n_knots)
    dates = anchor.add_years(times)
    dfs = np.exp(-(rate + slope * times) * times)
    if interp is None:
        return DiscountCurve(anchor, dates, dfs)
    return DiscountCurve(anchor, dates, dfs, interp)


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    semi, annual, quarterly = (FrequencyTypes.SEMI_ANNUAL, FrequencyTypes.ANNUAL,
                               FrequencyTypes.QUARTERLY)
    icma = DayCountTypes.ACT_ACT_ICMA
    cases = []

    # 1. The repository benchmark case itself (Hull fig. 28.11 bond).
    settle = Date(1, 12, 2019)
    issue = Date(1, 12, 2015)
    maturity = settle.add_tenor("10Y")
    t_mat = (maturity - settle) / G_DAYS_IN_YEAR
    curve = _knot_curve(settle, t_mat, 0.05)
    cases.append(("clean_price_from_discount_curve", Bond(issue, maturity, 0.05, semi, icma), settle, curve))
    cases.append(("dirty_price_from_discount_curve", Bond(issue, maturity, 0.05, semi, icma), settle, curve))

    # 2. A book of bonds off one curve, anchored a few days before settlement.
    anchor = Date(r.randint(1, 28), r.randint(1, 12), r.randint(2018, 2024))
    settle = anchor.add_days(r.randint(0, 5))
    book_curve = _knot_curve(anchor, 42.0, r.uniform(0.01, 0.07), 43, slope=r.uniform(-0.0002, 0.0004))
    for years in range(2, 32):
        for _ in range(3):
            issue = Date(r.randint(1, 28), r.randint(1, 12), anchor.y - r.randint(1, 6))
            maturity = Date(issue.d, issue.m, anchor.y + years)
            bond = Bond(issue, maturity, r.choice((0.015, 0.025, 0.035, 0.045, 0.055)),
                        r.choice((semi, semi, semi, annual, quarterly)),
                        r.choice((icma, icma, DayCountTypes.THIRTY_E_360, DayCountTypes.ACT_365F)))
            method = "clean_price_from_discount_curve" if r.random() < 0.25 else "dirty_price_from_discount_curve"
            cases.append((method, bond, settle, book_curve))

    # 3. Other curve interpolation schemes and curve classes.
    rate = r.uniform(0.02, 0.06)
    for curve in (
        _knot_curve(anchor, 12.0, rate, 13, InterpTypes.LINEAR_ZERO_RATES),
        _knot_curve(anchor, 12.0, rate, 13, InterpTypes.LINEAR_DISCOUNT),
        _knot_curve(anchor, 12.0, rate, 13, InterpTypes.PCHIP_ZERO_RATES, slope=0.0003),
        _knot_curve(anchor, 12.0, rate, 13, InterpTypes.NATCUBIC_LOG_DISCOUNT, slope=0.0003),
        _knot_curve(anchor, 4.0, rate, 5),                      # flows beyond the last knot
        FlatDiscountCurve(anchor, rate),
        FlatDiscountCurve(anchor, rate, semi, DayCountTypes.ACT_ACT_ISDA),
    ):
        issue = Date(r.randint(1, 28), r.randint(1, 12), anchor.y - 2)
        bond = Bond(issue, Date(issue.d, issue.m, anchor.y + r.randint(5, 10)), 0.04, semi, icma)
        cases.append(("dirty_price_from_discount_curve", bond, settle, curve))

    # 4. Ex-dividend periods, coupon-date and maturity settlements, calendars.
    issue = Date(15, 5, anchor.y - 3)
    maturity = Date(15, 5, anchor.y + 6)
    for ex_div_days, cal in ((7, CalendarTypes.UNITED_KINGDOM), (5, CalendarTypes.WEEKEND),
                             (10, CalendarTypes.NONE), (0, CalendarTypes.UNITED_STATES)):
        probe = Bond(issue, maturity, 0.0425, semi, icma, ex_div_days, cal)
        future = [d for d in probe.cpn_dts if d > settle]
        ncd = future[0]
        # Settling on the maturity date only prices cleanly (to 0.0) through the
        # dirty price with no ex-dividend period; the other combinations stop
        # one day earlier.
        last = future[-1] if ex_div_days == 0 else future[-1].add_days(-1)
        for s in (ncd.add_days(-r.randint(1, 4)), ncd.add_days(-12), ncd, ncd.add_days(1),
                  future[-1].add_days(-3), last):
            if s < anchor:
                s = settle
            bond = Bond(issue, maturity, 0.0425, semi, icma, ex_div_days, cal)
            method = r.choice(("clean_price_from_discount_curve", "dirty_price_from_discount_curve"))
            if s == maturity:
                method = "dirty_price_from_discount_curve"
            cases.append((method, bond, s, book_curve))

    # 5. Validation errors, in every order the checks can fire.
    def fresh():
        return Bond(Date(15, 5, anchor.y - 3), maturity, 0.0425, semi, icma)
    late_curve = _knot_curve(maturity.add_days(30), 5.0, rate)
    for method in ("dirty_price_from_discount_curve", "clean_price_from_discount_curve"):
        cases.append((method, fresh(), Date(14, 5, anchor.y - 3), book_curve))     # before issue
        cases.append((method, fresh(), anchor.add_days(-1), book_curve))           # before anchor
        cases.append((method, fresh(), Date(1, 1, anchor.y - 4), late_curve))      # before issue + before anchor
    method = "dirty_price_from_discount_curve"
    cases.append((method, fresh(), maturity.add_days(1), book_curve))              # after maturity
    cases.append((method, fresh(), maturity.add_days(1), late_curve))              # before anchor + after maturity
    return cases


def run(inputs):
    results = []
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout), warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for method, bond, settle, curve in inputs:
            try:
                results.append(("return", getattr(bond, method)(settle, curve)))
            except Exception as exc:
                results.append(("exception", type(exc).__module__, type(exc).__qualname__,
                                [repr(a) for a in exc.args], str(exc)))
    return (results, inputs, stdout.getvalue(),
            [(type(w.message).__module__, type(w.message).__qualname__, str(w.message)) for w in caught])


def normalize(out):
    """Lossless typed encoding of every observable result, kept cheap: return
    values and their types, exceptions, order, printed output, warnings and the
    full post-call state of each bond, settlement date and curve. Scalars are
    encoded explicitly (float via repr, which round-trips bit-exactly); long
    sequences (coupon/payment date lists, flow amounts, curve knot arrays) are
    encoded as type + length + sha256 of their element encodings, and each
    object's full field encoding is reduced to one sha256 digest."""
    results, inputs, printed, caught = out
    memo = {}
    sha = hashlib.sha256

    def tname(v):
        t = type(v)
        return t.__module__ + "." + t.__qualname__

    def enc(v):
        t = type(v)
        if v is None or t is bool:
            return repr(v)
        if t is Date:
            return "D%r.%r.%r.%r.%r.%r.%r.%r" % (v.d, v.m, v.y, v.hh, v.mm, v.ss, v.excel_dt, v.weekday)
        if t is float or t is int or t is str:
            return t.__name__[0] + repr(v)
        if isinstance(v, np.ndarray):
            body = v.dtype.str + str(v.shape) + ":" + ",".join(map(repr, v.ravel().tolist()))
            return "A" + tname(v) + "#" + sha(body.encode()).hexdigest()
        if isinstance(v, np.generic):
            return "G" + tname(v) + v.dtype.str + ":" + repr(v.item())
        if isinstance(v, Enum):
            return "E" + tname(v) + "." + v.name
        if isinstance(v, (list, tuple)):
            types = set(map(type, v))
            if types == {Date}:
                # Date equality (and every derived slot: d/m/y, weekday) follows
                # from the serial excel_dt, which includes the time of day; the
                # scalar Date attributes keep their full slot encoding.
                xl = list(map(_DATE_XL, v))
                h = sha(array("d", xl).tobytes())
                h.update(repr(set(map(type, xl))).encode())
                body = "D#" + h.hexdigest()
            elif types == {float}:
                body = "f#" + sha(array("d", v).tobytes()).hexdigest()
            else:
                body = ",".join(map(enc, v))
            if len(v) > 8:
                body = "#" + sha(body.encode()).hexdigest()
            return "L" + tname(v) + str(len(v)) + "[" + body + "]"
        if isinstance(v, dict):
            return "M" + tname(v) + "{" + ",".join(enc(k) + ":" + enc(x) for k, x in v.items()) + "}"
        if hasattr(v, "__dict__") and type(v).__module__.startswith("financepy."):
            return state(v)
        # opaque third-party helpers (scipy spline interpolators): type only
        return "O" + tname(v)

    def state(obj):
        # Curves are shared between cases; encode each once, after all calls.
        key = id(obj)
        if key not in memo:
            memo[key] = "@%d" % len(memo)
            fields = ";".join(name + "=" + enc(value) for name, value in vars(obj).items())
            return "S" + memo[key] + tname(obj) + "#" + sha(fields.encode()).hexdigest()
        return "R" + memo[key]

    rows = []
    for result, (method, bond, settle, curve) in zip(results, inputs):
        rows.append(method + "|" + enc(result) + "|" + state(bond) + "|" + enc(settle) + "|" + state(curve))
    return {"rows": rows, "n": len(results), "stdout": printed, "warnings": enc(caught)}
