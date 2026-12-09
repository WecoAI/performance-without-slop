"""Workload for deeptime-ml/deeptime::finite_difference_operator_midpoints.

Mirrors tests/util/test_diff.py: tv_derivative builds the finite difference operator on the extrapolated midpoint
grid of linspace(0, 2*pi, 400) and linspace(0, 2*pi, 200) with fd_window_radius=5. The workload calls the public
finite_difference_operator_midpoints directly on those midpoint grids (the TV solve loop would otherwise hide it),
plus non-uniform grids, other window radii and derivative orders, float32 input, the minimal grid size and the
error cases, and two short tv_derivative runs (sparse and dense) for the production path."""
import numpy as np

TARGET_MODULES = ["deeptime.util.diff"]   # diagnostic only


def setup():
    global fdm, tvd
    from deeptime.util.diff import finite_difference_operator_midpoints as fdm, tv_derivative as tvd
    run(make_inputs(0, split="dev"))


def _midpoints(xs):
    return np.concatenate(([xs[0] - .5 * (xs[1] - xs[0])], .5 * (xs[1:] + xs[:-1]),
                           [xs[-1] + .5 * (xs[-1] - xs[-2])]))


def make_inputs(seed, split="dev"):
    rng = np.random.default_rng((seed if split == "dev" else seed + 100_000) % (2**32))
    m400 = _midpoints(np.linspace(0, 2.0 * np.pi, 400))
    m200 = _midpoints(np.linspace(0, 2.0 * np.pi, 200))
    nonuni = np.sort(rng.uniform(-3.0, 5.0, size=300))
    nonuni2 = np.cumsum(rng.uniform(0.01, 0.2, size=160))
    calls = [(m400, 1, 5), (m200, 1, 5), (m400, 1, 2), (nonuni, 1, 2), (nonuni, 2, 3), (nonuni2, 3, 4),
             (nonuni2, 1, 1), (np.arange(41, dtype=np.float32), 1, 2), (np.linspace(0., 1., 11), 1, 5),
             (np.linspace(0., 1., 12), 2, 5), (np.linspace(0., 1., 8), 1, 5), (np.linspace(0., 1., 30), 5, 2),
             (np.linspace(0., 1., 20), 1, 0), (list(np.linspace(0., 1., 20)), 1, 2)]
    x0 = np.linspace(0, 2.0 * np.pi, 60)
    y = np.sin(x0) + rng.normal(0.0, 0.05, x0.shape)
    tv_calls = [(x0, y, dict(alpha=0.01, maxit=3, fd_window_radius=5, sparse=True)),
                (x0, y, dict(alpha=0.01, maxit=3, fd_window_radius=3, sparse=False))]
    return calls, tv_calls


def run(inputs):
    calls, tv_calls = inputs
    out = []
    for xs, k, r in calls:
        try:
            out.append(("ok", fdm(xs, k=k, window_radius=r)))
        except Exception as e:
            out.append(("err", type(e).__name__, str(e)))
    for xs, ys, kw in tv_calls:
        try:
            out.append(("ok", tvd(xs, ys, **kw)))
        except Exception as e:
            out.append(("err", type(e).__name__, str(e)))
    return out


def _norm(v):
    if hasattr(v, "tocoo") and hasattr(v, "nnz"):
        coo = v.tocoo()
        order = np.lexsort((coo.row, coo.col))
        return {"t": type(v).__name__, "format": v.format, "dtype": str(v.dtype), "shape": list(v.shape),
                "nnz": int(v.nnz), "row": coo.row[order].tolist(), "col": coo.col[order].tolist(),
                "v": coo.data[order].astype(float).tolist()}
    if isinstance(v, np.ndarray):
        return {"t": "ndarray", "dtype": str(v.dtype), "shape": list(v.shape), "v": v.astype(float).ravel().tolist()}
    return {"t": type(v).__name__, "v": repr(v)}


def normalize(out):
    return [[r[0]] + ([_norm(r[1])] if r[0] == "ok" else list(r[1:])) for r in out]
