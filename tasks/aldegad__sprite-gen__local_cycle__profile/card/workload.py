"""The walk-steps search benchmark, including its exception diagnostics.

Input construction matches tests/video/test_walk_steps.py::_distances. The first
case is the named [None] benchmark, unchanged; the second is its [5] sibling.
Additional seeded clips exercise different lag spans and clipped observations.
"""
import random

TARGET_MODULES = ["sprite_gen.video.local_cycle"]


def setup():
    global np, target, defaults
    import numpy as np
    from sprite_gen.video import local_cycle, loop
    target = local_cycle.detect
    defaults = dict(periodicity_min=loop.PERIODICITY_MIN,
                    double_tolerance=loop.GAIT_DOUBLE_TOL,
                    double_search=loop.GAIT_DOUBLE_SEARCH)
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed)
    cases = []
    specifications = [
        (13, 120, 12, 14, 8, None, np.float32),
        (13, 120, 12, 14, 8, 5, np.float32),
        (rng.choice([9, 11, 15]), 67, 6, 24, 8, 3, np.float32),
        (rng.choice([12, 17, 19]), 81, 10, 28, 10, None, np.float64),
        (13, 24, 20, 22, 8, None, np.float32),
    ]
    for period, frames, lo, hi, floor, uncertain, dtype in specifications:
        t = np.arange(frames)
        angle = t * 2 * np.pi / period
        points = np.column_stack([np.cos(angle), np.sin(angle)])
        distances = np.abs(points[:, None] - points[None, :]).mean(axis=2).astype(dtype)
        cases.append((distances, np.zeros(frames),
                      dict(min_len=lo, max_len=hi, gait_floor=floor, **defaults), uncertain))
    # A still clip exercises the no-measurable-motion refusal path.
    cases.append((np.zeros((32, 32), dtype=np.float32), np.zeros(32),
                  dict(min_len=6, max_len=12, gait_floor=8, **defaults), None))
    return cases


def run(inputs):
    results = []
    for distances, trajectory, kwargs, uncertain_from in inputs:
        calls = []

        def judge(start, length):
            calls.append((start, length))
            if uncertain_from is not None and start >= uncertain_from:
                return {"verdict": "uncertain", "code": "partial", "k": [],
                        "why": "plays frames no crossing confirms"}
            return {"verdict": "refuted", "code": "refuted", "k": [1], "why": "one step, each seen"}

        try:
            result = ("return", target(distances, trajectory, judge=judge, **kwargs))
        except Exception as exc:
            result = ("raise", exc)
        results.append((result, calls))
    return results


def normalize(out):
    """Lossless tagged encoding: mapping order, container/scalar types and floats.

    Exceptions include their complete public payload (args and attributes), not
    merely the message tested by pytest. Traceback addresses are not semantics.
    """
    def encode(value):
        typ = type(value)
        name = typ.__module__ + "." + typ.__qualname__
        if isinstance(value, BaseException):
            return [name, encode(value.args), encode(vars(value)),
                    encode(value.__cause__), encode(value.__context__), value.__suppress_context__]
        if value is None or typ in (bool, int, str):
            return [name, value]
        if typ is float:
            return [name, value.hex()]
        if isinstance(value, dict):
            return [name, [[encode(k), encode(v)] for k, v in value.items()]]
        if isinstance(value, (list, tuple)):
            return [name, [encode(v) for v in value]]
        if isinstance(value, np.generic):
            return [name, value.dtype.str, value.tobytes().hex()]
        if isinstance(value, np.ndarray):
            return [name, value.dtype.str, list(value.shape), value.tobytes().hex()]
        raise TypeError(f"unhandled observable type: {name}")
    return encode(out)
