"""Workload for fasouto/termaid::find_path.

Mirrors tests/test_corner_cases.py::TestRenderingStress::test_bidirectional_and_cycle:
render() of a cycle with bidirectional edges, whose edge routing is dominated by the
A* search in termaid.routing.pathfinder.find_path. A few sibling variants (direction,
ASCII mode, a longer cycle) widen coverage of the same code path.
"""

TARGET_MODULES = ["termaid.routing.pathfinder"]   # diagnostic only

import random
import string


def _cases(a, b, c, d):
    bench = f"graph LR\n  {a} <--> {b}\n  {b} <--> {c}\n  {c} <--> {a}"
    return [
        (bench, {}),
        (bench, {"use_ascii": True}),
        (f"graph TD\n  {a} <--> {b}\n  {b} <--> {c}\n  {c} <--> {a}", {}),
        (f"graph LR\n  {a} <--> {b}\n  {b} <--> {c}\n  {c} <--> {d}\n  {d} <--> {a}", {}),
    ]


def setup():
    global target
    from termaid import render as target            # imported from the tree the parent selected
    run(make_inputs(0, split="dev"))                # warm caches outside the timed region


def make_inputs(seed, split="dev"):
    """Seed 0 is the repo benchmark verbatim; other seeds rename the (single-letter) nodes."""
    if seed == 0:
        return _cases("A", "B", "C", "D")
    r = random.Random(seed if split == "dev" else seed + 100_000)
    return _cases(*r.sample(string.ascii_uppercase, 4))


def run(inputs):
    out = []
    for source, kwargs in inputs:
        try:
            out.append(("ok", target(source, **kwargs)))
        except Exception as e:  # render() normally swallows errors; record any that escape
            out.append(("err", type(e).__name__, str(e)))
    return out


def normalize(out):
    return [[type(item[1]).__name__] + list(item) for item in out]
