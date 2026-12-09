"""Workload for domokane/FinancePy::Calendar.holiday_target.

Mirrors tests/unit/test_calendar.py::test_target_additional_closing_days and
::test_get_holiday_list_contains_only_holidays for the TARGET calendar, scaled up:
the hot part marks every weekday of a multi-decade window as a TARGET business
day via Calendar.is_business_day (EUR swap schedule adjustment), plus is_holiday
on all days (weekends included), get_holiday_list over many years, a joint
calendar containing TARGET, intraday dates on holiday days, and out-of-range
errors.
"""
import contextlib
import io
import random

TARGET_MODULES = ["financepy.utils.calendar"]


def setup():
    global Calendar, CalendarTypes, Date
    with contextlib.redirect_stdout(io.StringIO()):
        from financepy.utils.calendar import Calendar, CalendarTypes
        from financepy.utils.date import Date
    run(make_inputs(0, split="dev"))
    import gc
    gc.collect()


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    y0 = r.randint(1996, 2000)
    years = 40 + r.randint(0, 3)
    hl_years = sorted(r.sample(range(1901, 2101), 25)) + [1999, 2000, 2001, 2002]
    intraday_years = [r.randint(1950, 2090) for _ in range(30)]
    times = [(r.randint(0, 23), r.randint(0, 59), r.randint(0, 59)) for _ in range(30)]
    return {"y0": y0, "years": years, "reps": 4, "hl_years": hl_years,
            "intraday_years": intraday_years, "times": times}


def _try(f, *a):
    try:
        return ("ok", f(*a))
    except Exception as e:
        return ("exc", type(e).__name__, str(e))


def run(x):
    cal = Calendar(CalendarTypes.TARGET)
    # Dates built inside run (cheap relative to the scan) so each sample is self-contained.
    days = []
    dt = Date(1, 1, x["y0"])
    end = Date(1, 1, x["y0"] + x["years"]).excel_dt
    while dt.excel_dt < end:
        days.append(dt)
        dt = dt.add_days(1)
    weekdays = [d for d in days if not d.is_weekend()]

    # hot path: business-day scan over weekdays, repeated
    bus = None
    for _ in range(x["reps"]):
        bus = [cal.is_business_day(d) for d in weekdays]
    # is_holiday on every day (weekend holidays included)
    hol = [cal.is_holiday(d) for d in days]

    hl = {y: cal.get_holiday_list(y) for y in x["hl_years"]}

    # intraday dates on Good Friday / Easter Monday / fixed holidays
    intr = []
    for y, (hh, mm, ss) in zip(x["intraday_years"], x["times"]):
        em = cal.easter_monday(y)
        gf = em.add_days(-3)
        for base in (em, gf, Date(1, 1, y), Date(26, 12, y), Date(2, 3, y)):
            idt = Date(base.d, base.m, base.y, hh, mm, ss)
            intr.append((cal.is_holiday(idt), _try(cal.is_business_day, idt),
                         cal.is_holiday(base)))

    # boundaries / errors
    edge = [
        _try(cal.is_holiday, Date(31, 12, 1999)),
        _try(cal.is_business_day, Date(31, 12, 1999)),
        _try(cal.is_holiday, Date(31, 12, 2001)),
        _try(cal.is_business_day, Date(31, 12, 2002)),
        _try(cal.is_business_day, Date(31, 12, 2026)),
        _try(cal.is_holiday, Date(1, 1, 1901)),
        _try(cal.is_holiday, Date(31, 12, 2100)),
        _try(cal.is_holiday, Date(31, 12, 1900)),
        _try(cal.is_holiday, Date(1, 1, 2101)),
        _try(cal.holiday_target, Date(5, 4, 1900), 1),
        _try(cal.holiday_target, Date(1, 1, 1900), 1),
        _try(cal.holiday_target, Date(10, 4, 2101), 1),
        _try(cal.holiday_target, Date(1, 5, 2150), 1),
        _try(cal.holiday_target, Date(15, 6, 1900), 1),
        _try(cal.holiday_target, Date(25, 12, 2101), 1),
        _try(cal.holiday_target, Date(1, 1, 2101), 1),
        _try(cal.get_holiday_list, 1900),
        _try(cal.easter_monday, 1900),
        _try(cal.easter_monday, 2101),
    ]
    # joint calendar containing TARGET
    joint = Calendar([CalendarTypes.TARGET, CalendarTypes.LONDON])
    jt = [joint.is_business_day(d) for d in weekdays[:3000]]
    return {"n": len(days), "bus": bus, "hol": hol, "hl": hl, "intr": intr,
            "edge": edge, "jt": jt}


def _n(v):
    if type(v).__name__ == "Date":
        return ["Date", v.d, v.m, v.y, v.hh, v.mm, v.ss, repr(v.excel_dt), v.weekday]
    if isinstance(v, bool) or v is None:
        return repr(v)
    if isinstance(v, int):
        return "int:" + repr(v)
    if isinstance(v, float):
        return "float:" + float.hex(v)
    if isinstance(v, str):
        return "str:" + v
    if isinstance(v, (list, tuple)):
        return [type(v).__name__] + [_n(e) for e in v]
    if isinstance(v, dict):
        return [[_n(k), _n(e)] for k, e in v.items()]
    return type(v).__module__ + "." + type(v).__name__ + ":" + repr(v)


def normalize(out):
    return _n(out)
