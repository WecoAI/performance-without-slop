"""Mirror test_walk_steps' brief-foot-meeting case, with crossing boundary coverage.

The primary call is the test's _choose(start=10, length=15, period=15,
seam=1, run=3, view=None, bob=7.5), expanded here without importing tests.
The extra readings exercise the same production judge and its full scenario
results, including unrounded deltas, rather than checking only verdicts.
"""
import random

TARGET_MODULES = ["sprite_gen.video.crossings", "sprite_gen.video.local_cycle"]


def setup():
    global np, crossings, local_cycle, legs, loop
    import numpy as np
    from sprite_gen.video import crossings, local_cycle, legs, loop
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed)
    n = 73
    t = np.arange(n)
    angle = t * 2 * np.pi / 15
    points = np.column_stack([np.cos(angle), np.sin(angle)])
    distances = np.abs(points[:, None] - points[None, :]).mean(axis=2).astype(np.float32)
    rows = legs.band_rows(100)
    frame = np.zeros((200, 120), np.uint8)
    frame[40:140, 50:70] = 255
    body = {
        "top": [float(v) for v in 40 + 3 * np.cos(2 * np.pi * (t - 8) / 7.5)],
        "reach": [140.0] * n, "sole": [140.0] * n,
        "bands": [[20.0] * len(rows) for _ in range(n)], "band_rows": rows,
        "median_frame": frame, "edge": [0.0] * n, "height": [100.0] * n,
    }
    # Fixed pathological examples from test_crossings plus seeded, finite,
    # increasing fractional crossings. Cut coordinates remain inside the clip.
    specs = [
        (73, [(float(x), float(x)) for x in (8, 23, 38, 53, 68)], {}, 1),
        (116, [(x, x) for x in (5, 20, 35, 80, 95, 110)], {}, 1),
        (73, [(7., 8.), (23., 23.), (38., 38.), (53., 53.), (67., 69.)], {}, 1),
        (73, [(x, x) for x in (8., 23., 38., 53., 68.)], {"unconfirmed": [(0, 4), (70, 72)]}, 1),
        (73, [(x, x) for x in (8., 23., 38., 53., 68.)], {"runs": [(7, 9), (22, 24), (32, 44), (52, 54), (67, 69)]}, 1),
        (73, [(x, x) for x in (8., 23., 38., 53., 68.)], {}, 2),
        (73, [(x, x) for x in (8., 23., 38., 53., 68.)], {"head_limit": -20., "tail_limit": 92.}, 1),
        (73, [(8., 8.), (23., 23.)], {}, 1),
    ]
    at = rng.uniform(2, 10)
    pts = []
    for _ in range(5):
        pts.append((at, at))
        at += rng.uniform(9, 16)
    specs.append((90, pts, {}, rng.choice((1, 2))))
    checks = []
    for size, positions, kwargs, per in specs:
        cuts = {(0, 1), (0, 15), (0, 30), (size - 16, 15), (size - 2, 2),
                (10, 15), (10, 30), (6, 32), (20, 27), (19, 39)}
        for a, b in positions:
            for s in (max(0, int(a)), max(0, int(b) + 1)):
                cuts.add((s, min(15, size - s)))
        cuts.update((s, rng.randint(1, size - s)) for s in [rng.randrange(size) for _ in range(8)])
        checks.append((size, positions, kwargs, per, sorted(cuts)))
    return distances, body, checks


def _call(fn, *args, **kwargs):
    try:
        return ("return", fn(*args, **kwargs))
    except Exception as exc:
        return ("raise", type(exc).__module__, type(exc).__qualname__, exc.args, str(exc), vars(exc))


def run(inputs):
    distances, body, checks = inputs
    middles = (8, 23, 38, 53, 68)
    reading = crossings.Reading(73, "gap", [(float(c), float(c)) for c in middles],
                                runs=[(c - 1, c + 1) for c in middles])
    cycles = local_cycle.read_cycles(reading, distances, view=None, cue=None, signals=body)
    chosen = _call(
        local_cycle.by_steps, distances, np.zeros(73), reading,
        found={"start": 10, "length": 15}, refused=None, min_len=12, max_len=73,
        seam_flow=lambda s, L: {"off": [1.0, 1.0], "turn": [0.0, 0.0], "window": [[0, 0, 1, 1], [0, 0, 1, 1]]},
        wrap_pop=lambda s, L: {"pops": False, "pop": 0.1},
        seam_gate=lambda s, L: 1.0, flow_limit=3.0, seam_max=2.0,
        gait_floor=12, periodicity_min=loop.PERIODICITY_MIN, signals=None,
    )
    detailed = []
    for size, positions, kwargs, per, cuts in checks:
        rd = crossings.Reading(size, "points", positions, **kwargs)
        rd.per = per
        detailed.append((rd.record(), [
            (cut, _call(rd.judge, *cut), [_call(rd._scenario, c, *cut) for c in rd.scenarios()])
            for cut in cuts
        ]))
    return cycles, chosen, reading.record(), detailed


def normalize(out):
    """Lossless ordered type-tagged representation; no float rounding/tolerance."""
    typ = type(out)
    tag = typ.__module__ + "." + typ.__qualname__
    if out is None or typ in (str, bool, int):
        return [tag, out]
    if typ is float:
        return [tag, out.hex()]
    if isinstance(out, np.generic):
        return [tag, out.dtype.str, out.tobytes().hex()]
    if typ in (list, tuple):
        return [tag, [normalize(v) for v in out]]
    if typ is dict:
        return [tag, [[normalize(k), normalize(v)] for k, v in out.items()]]
    if isinstance(out, np.ndarray):
        return [tag, out.dtype.str, list(out.shape), out.tobytes().hex()]
    raise TypeError(f"unhandled observable type: {tag}")
