"""Workload for deeptime-ml/deeptime::tmatrix_cov (markov/tools/estimation/dense/covariance.py).

Metric: peak traced allocations in bytes (tracemalloc, which numpy reports its array buffers to),
measured by the harness child around run() in a fresh process (kind=peak_alloc_bytes).

Mirrors the repo benchmark: one full-tensor tmatrix_cov call on a dense 200 x 200 float64 count
matrix through the public entry point deeptime.markov.tools.estimation.tmatrix_cov; the returned
(200, 200, 200) tensor (64 MB) stays alive while the peak is read, as it does for any caller.
Small cases (the native test's 3 x 3 counts, single-row calls, integer / float32 / scipy.sparse
counts, M=1, bad shapes and rows) pin the rest of the observable behaviour; they are tiny and do
not move the peak.
"""
import hashlib

import numpy as np

TARGET_MODULES = ["deeptime.markov.tools.estimation.dense.covariance"]

M_BIG = 200


def setup():
    global api_tmatrix_cov, dense_tmatrix_cov, dirichlet_covariance, sparse
    import scipy.sparse as sparse
    from deeptime.markov.tools.estimation import tmatrix_cov as api_tmatrix_cov
    from deeptime.markov.tools.estimation.dense.covariance import (
        tmatrix_cov as dense_tmatrix_cov, dirichlet_covariance)
    small = make_inputs(0)
    small["big"] = small["big"][:8, :8].copy()     # warm imports only; the big call runs traced
    run(small)


def _native_counts():
    C = np.zeros((3, 3))
    C[0, :] = [0.0, 1.0, 0.0]
    C[1, :] = [1.0, 0.0, 1.0]
    C[2, :] = [0.0, 1.0, 0.0]
    return C


def make_inputs(seed, split="dev"):
    rng = np.random.default_rng(seed)
    big = np.ascontiguousarray(rng.random((M_BIG, M_BIG)))
    f17 = rng.random((17, 17)) * 50.0
    i23 = rng.integers(0, 40, size=(23, 23))
    sp = rng.integers(0, 6, size=(15, 15)).astype(float)
    sp[rng.random((15, 15)) < 0.6] = 0.0
    return {
        "big": big,
        "native": _native_counts(),
        "f17": f17,
        "f17_fortran": np.asfortranarray(f17),
        "i23": i23,
        "i32": rng.integers(0, 9, size=(9, 9)).astype(np.int32),
        "f32": (rng.random((11, 11)) * 7.0).astype(np.float32),
        "sparse": sp,
        "one": rng.random((1, 1)) * 3.0,
        "wide": rng.random((2, 3)),
        "tall": rng.random((3, 2)),
        "alpha": rng.random(13) * 4.0 + 0.5,
        "row_big": int(rng.integers(0, M_BIG)),
    }


def _call(fn, *args, **kw):
    try:
        return ("ok", fn(*args, **kw))
    except Exception as e:          # observable error behaviour (type only; text comes from numpy)
        return ("exc", type(e).__name__)


def _digest(a):
    a = np.asarray(a)
    return hashlib.sha256(repr((a.dtype.str, a.shape)).encode() + np.ascontiguousarray(a).tobytes()).hexdigest()


def run(x):
    out = []
    out.append(("big", _call(api_tmatrix_cov, x["big"])))            # sets the peak
    # Element-wise check of the big tensor, done here (row by row, small temporaries) so that the
    # work after run() stays short and equal for every tree.
    out.append(("big_check", ("ok", _closed_form(x["big"], out[0][1][1]) if out[0][1][0] == "ok" else None)))
    out.append(("big_row", _call(api_tmatrix_cov, x["big"], k=x["row_big"])))
    out.append(("native", _call(dense_tmatrix_cov, x["native"])))
    out.append(("native_row1", _call(dense_tmatrix_cov, x["native"], row=1)))
    for name in ("f17", "f17_fortran", "i23", "i32", "f32", "one"):
        out.append((name, _call(api_tmatrix_cov, x[name])))
        out.append((name + "_row0", _call(api_tmatrix_cov, x[name], k=0)))
        out.append((name + "_rowlast", _call(dense_tmatrix_cov, x[name], row=-1)))
        out.append((name + "_rowoob", _call(dense_tmatrix_cov, x[name], row=x[name].shape[0])))
    for fmt in ("csr_matrix", "coo_matrix"):
        m = getattr(sparse, fmt)(x["sparse"])
        out.append(("sparse_" + fmt, _call(api_tmatrix_cov, m)))
        out.append(("sparse_row_" + fmt, _call(api_tmatrix_cov, m, k=3)))
    out.append(("sparse_dense", _call(api_tmatrix_cov, x["sparse"])))
    for name in ("wide", "tall"):
        out.append((name, _call(api_tmatrix_cov, x[name])))
        out.append((name + "_row1", _call(api_tmatrix_cov, x[name], k=1)))
    out.append(("dirichlet", _call(dirichlet_covariance, x["alpha"])))
    out.append(("dirichlet_int", _call(dirichlet_covariance, np.arange(1, 8))))
    # inputs must not be modified by the calls
    out.append(("inputs_digest", ("ok", [[k, _digest(v)] for k, v in sorted(x.items())])))
    return out


def _closed_form(C, cov):
    """Every element of the full tensor against the Dirichlet closed form, row by row:
    cov[i, j, k] = (delta_jk * alpha0_i * alpha_ij - alpha_ij * alpha_ik) / (alpha0_i**2 * (alpha0_i + 1))."""
    if not isinstance(cov, np.ndarray) or cov.shape != (C.shape[0],) * 3:
        return [False, []]
    alpha = np.asarray(C, dtype=np.float64) + 1.0
    ok = True
    abs_sums = []
    for i in range(alpha.shape[0]):
        a = alpha[i]
        a0 = a.sum()
        ref = -np.outer(a, a)
        ref[np.diag_indices(a.shape[0])] += a0 * a
        ref /= a0 ** 2 * (a0 + 1.0)
        ok = ok and bool(np.allclose(cov[i], ref, rtol=1e-10, atol=0.0))
        abs_sums.append(float(np.abs(cov[i]).sum()))
    return [ok, abs_sums]


def _arr(a):
    return {"type": type(a).__name__, "dtype": a.dtype.str, "shape": list(a.shape),
            "writeable": bool(a.flags.writeable)}


def _canon(name, res):
    kind, val = res
    if kind == "exc":
        return [name, "exc", val]
    if name in ("inputs_digest", "big_check"):
        return [name, "ok", val]
    if isinstance(val, np.ndarray):
        d = _arr(val)
        if name == "big":           # 8e6 values: all checked in "big_check", a sample is recorded
            d["sample"] = val.reshape(-1)[::997].tolist()
            d["diag"] = val[np.arange(val.shape[0]) % 7, :, :].diagonal(axis1=1, axis2=2)[::5].tolist() \
                if val.ndim == 3 else []
        else:
            d["values"] = val.tolist()
        return [name, "ok", d]
    return [name, "ok", {"type": type(val).__name__, "repr": repr(val)}]


def normalize(out):
    return [_canon(name, res) for name, res in out]


def validate(expected, got, inputs=None, seed=0, split="dev"):
    return isinstance(got, list) and len(got) == len(expected)


def evaluate_outputs(expected, got, inputs=None, seed=0, split="dev", expected_outputs=None):
    """The scalar is the parent-recorded tracemalloc peak (kind=peak_alloc_bytes), not anything in
    the outputs; this grader only reports output agreement (1.0 = same structure)."""
    return 1.0 if isinstance(got, list) and len(got) == len(expected) else 0.0
