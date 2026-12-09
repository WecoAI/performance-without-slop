"""Forward Euler convergence workload, plus small derivative semantic probes.

Mirrors tests/test_ivp.py::TestConvergenceRates::test_forward_euler_first_order.
Construction and imports are outside the clock. The three forward-Euler solves
(3,497 steps of apply_to_array) are timed. The slope fit and the derivative
probes run in normalize, after the clock.
"""
import warnings

TARGET_MODULES = ["findiff.findiff"]


def setup():
    global np, Diff, BoundaryConditions, TimeDependentPDE
    import numpy as np
    from findiff import BoundaryConditions, Diff, TimeDependentPDE
    run(make_inputs(0))


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 1, 51)
    amplitude = 1.0 if seed == 0 else rng.uniform(0.9, 1.1)
    u0 = amplitude * np.sin(np.pi * x)
    operator = 0.01 * Diff(0, x[1] - x[0], acc=4) ** 2
    bc = BoundaryConditions((51,))
    bc[0] = 0
    bc[-1] = 0
    problems = [TimeDependentPDE(operator, u0.copy(), bc, np.linspace(0, 0.1, nt))
                for nt in (500, 1000, 2000)]
    exact = amplitude * np.sin(np.pi * x) * np.exp(-0.01 * np.pi**2 * 0.1)
    probes = []
    for dtype in (np.float32, np.float64, np.complex128, np.int32):
        a = rng.normal(size=(19, 23))
        if dtype == np.complex128:
            a = a + 1j * rng.normal(size=a.shape)
        elif dtype == np.int32:
            a = a * 10
        a = a.astype(dtype)
        for axis in (0, 1):
            for order, acc in ((1, 2), (2, 4), (3, 6), (4, 4)):
                # Vary dimensions, strides, contiguity and stencil sizes.
                data = a if order == 1 else a[::-1, ::-1] if order == 2 else np.asfortranarray(a)
                probes.append((f"{np.dtype(dtype).name}/{axis}/{order}/{acc}",
                               Diff(axis, 0.17, acc=acc) ** order, data))
    for axis in range(3):
        probes.append((f"3d/{axis}", Diff(axis, 0.23, acc=4) ** 2,
                       rng.normal(size=(11, 12, 13))))
    probes.extend([
        ("readonly", Diff(0, 0.2, acc=4), rng.normal(size=23)),
        ("short", Diff(0, 0.2, acc=6) ** 2, np.arange(3.0)),
        ("bad-axis", Diff(2, 0.2), np.arange(15.0)),
        ("non-array", Diff(0, 0.2), [1.0, 2.0, 3.0]),
        ("centered", Diff(0, 0.2, acc=4, boundary="centered") ** 2,
         rng.normal(size=21)),
    ])
    probes[-5][2].flags.writeable = False
    return problems, exact, probes


def _call(fn):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            result = {"return": fn()}
        except Exception as exc:
            result = {"exception": (type(exc).__module__, type(exc).__qualname__, str(exc))}
    result["warnings"] = [(w.category.__module__, w.category.__qualname__, str(w.message))
                          for w in caught]
    return result


def run(inputs):
    """Timed: TimeDependentPDE.solve (forward Euler), the upstream convergence test.

    That call is apply_to_array on every step. Derivative probes and the slope
    fit are checked in normalize; they are not the timed path.
    """
    problems, exact, probes = inputs
    solves = [_call(lambda p=p: p.solve(method="forward-euler")) for p in problems]
    return {"solutions": solves, "exact": exact, "probes": probes,
            "problem_inputs_after": [(p.u0, p.t) for p in problems]}


def _checked(payload):
    solves = payload["solutions"]
    exact = payload["exact"]
    problems_t = [t for _, t in payload["problem_inputs_after"]]
    if all("return" in result for result in solves) and len(problems_t) == len(solves):
        errors = np.array([np.max(np.abs(result["return"] - exact)) for result in solves])
        dts = np.array([t[1] - t[0] for t in problems_t])
        slope = np.polyfit(np.log(dts), np.log(errors), 1)[0]
        convergence = (dts, errors, slope, bool(slope > 0.8))
    else:
        convergence = None
    derivatives = []
    for name, operator, data in payload["probes"]:
        derivatives.append((name, _call(lambda operator=operator, data=data: operator(data)), data))
    return {"solutions": solves, "convergence": convergence,
            "problem_inputs_after": payload["problem_inputs_after"],
            "derivatives": derivatives}


def normalize(out):
    """Retain all elements, container/scalar types, shape, dtype and array order."""
    if isinstance(out, dict) and "probes" in out:
        out = _checked(out)
    cls = type(out)
    typename = cls.__module__ + "." + cls.__qualname__
    if isinstance(out, np.ndarray):
        values = np.stack((out.real, out.imag), axis=-1).tolist() if np.iscomplexobj(out) else out.tolist()
        return {"type": typename, "dtype": out.dtype.str, "shape": list(out.shape),
                "c_contiguous": bool(out.flags.c_contiguous),
                "f_contiguous": bool(out.flags.f_contiguous),
                "writeable": bool(out.flags.writeable), "values": values}
    if isinstance(out, dict):
        return {"type": typename, "items": [[key, normalize(value)] for key, value in out.items()]}
    if isinstance(out, (tuple, list)):
        return {"type": typename, "items": [normalize(value) for value in out]}
    if isinstance(out, np.generic):
        return {"type": typename, "value": out.item()}
    return {"type": typename, "value": out}
