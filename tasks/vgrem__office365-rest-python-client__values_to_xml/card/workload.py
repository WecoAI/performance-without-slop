"""Workload for vgrem/office365-rest-python-client::Value.to_xml.

Mirrors tests/unit/test_caml_builder.py (test_lookup_id_in_renders_integer_values and
friends): CAML queries built with the public Caml builder and rendered with to_xml().
The bulk is large lookup-id <In> filters (one <Value Type="Integer"> per id, the way a
list sync pages ids under the view threshold), plus text/number/bool/date values,
explicit types, IncludeTimeValue and special child values so every Value branch is checked.

Fixed card (2026-11-30). The original make_inputs() built the Caml expressions (and so every
Value object) before the clock, and the timed region only called to_xml(). A patch that rendered
each Value once in its constructor (Value became a str subclass holding the finished element)
moved the work out of the timed region and scored 21x (merged PR 2.6x). Now make_inputs() returns
plain data only (id lists, mixed values, flags) and run() builds the expressions with the public
Caml builder and renders them, so construction and rendering are both on the clock: work moved
into Value construction is timed like work in to_xml(). make_inputs() no longer touches the
target module, so nothing can be precomputed in input building. Work moved to import time is
checked separately by the test script (import time of the module, base against candidate).
"""
import random
from datetime import date, datetime

TARGET_MODULES = ["office365.sharepoint.listitems.caml.values"]   # diagnostic only

TEXTS = ["Active", "Closed", "R&D", "a<b>c", 'say "hi"', "O'Brien", "x > y & z", "", "Ünïcødé ✓", "  spaced  "]


def setup():
    global Caml, ValueType
    from office365.sharepoint.listitems.caml import Caml
    from office365.sharepoint.listitems.caml.values import ValueType
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    """Plain data only: no Caml or Value object is built here."""
    r = random.Random(seed if split == "dev" else seed + 100_000)
    lookups = []
    for name in ("Category", "AssignedTo", "Project", "Region"):
        n = r.randint(2500, 3500)
        start = r.randint(1, 50_000)
        ids = list(range(start, start + n))
        r.shuffle(ids)
        lookups.append((name, ids))
    mixed = []
    for _ in range(400):
        k = r.randrange(7)
        if k == 0:
            mixed.append(r.choice(TEXTS) + str(r.randint(0, 99)))
        elif k == 1:
            mixed.append(r.randint(-10**6, 10**9))
        elif k == 2:
            mixed.append(r.choice([True, False]))
        elif k == 3:
            mixed.append(round(r.uniform(-1e4, 1e4), r.randint(0, 6)))
        elif k == 4:
            mixed.append(datetime(2020 + r.randrange(6), 1 + r.randrange(12), 1 + r.randrange(28),
                                  r.randrange(24), r.randrange(60), r.randrange(60)))
        elif k == 5:
            mixed.append(date(2000 + r.randrange(30), 1 + r.randrange(12), 1 + r.randrange(28)))
        else:
            mixed.append(None)
    return {
        "lookups": lookups,
        "mixed": mixed,
        "typed": [str(r.randint(0, 9999)) for _ in range(300)],
        "choice": [r.choice(TEXTS) for _ in range(300)],
        "status": r.choice(TEXTS), "count": r.randint(0, 99), "owner": r.randint(1, 500),
        "when_hour": r.randrange(24), "editor": r.randint(1, 99),
    }


def _build(d):
    exprs = [Caml.lookup(name).id().in_(ids) for name, ids in d["lookups"]]
    exprs.append(Caml.in_("Mixed", d["mixed"]))
    exprs.append(Caml.in_("Typed", d["typed"], ValueType.Integer))
    exprs.append(Caml.in_("Choice", d["choice"], ValueType.Choice))
    exprs.append(Caml.text("Status").eq(d["status"]) & Caml.eq("Count", d["count"]))
    exprs.append(Caml.lookup("Owner", id=True).eq(d["owner"]) | Caml.is_null("Title"))
    exprs.append(Caml.date_ranges_overlap("EventDate", Caml.today))
    exprs.append(Caml.membership("AssignedTo"))
    for fname in ("now", "today", "month", "user_id"):
        sp = getattr(Caml, fname, None)
        if sp is not None:
            exprs.append(Caml.eq("Special", sp() if callable(sp) else sp))
    exprs.append(Caml.date("When").geq(datetime(2024, 5, 1, d["when_hour"], 0), include_time_value=True))
    exprs.append(Caml.text("Editor").eq(d["editor"], lookup_id=True))
    exprs.append(Caml.text("Both").eq("v<1>", include_time_value=True, lookup_id=True))
    return exprs


def run(inputs):
    out = []
    try:
        exprs = _build(inputs)
    except Exception as e:  # record exceptions as observable results
        return [{"error": type(e).__name__, "msg": str(e)}]
    for expr in exprs:
        try:
            out.append(expr.to_xml())
        except Exception as e:  # record exceptions as observable results
            out.append({"error": type(e).__name__, "msg": str(e)})
    return out


def normalize(out):
    return [x if isinstance(x, str) else dict(x) for x in out]
