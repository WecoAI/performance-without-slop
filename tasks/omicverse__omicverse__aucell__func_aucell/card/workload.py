"""Workload for omicverse/omicverse::_func_aucell.

Mirrors tests/test_es_methods.py (``-k "aucell or test_decoupler_dispatcher"``):
ov.es.aucell(..., engine='cpu') on a Poisson AnnData with binary + weighted
signatures, and ov.es.decoupler(method='aucell') against the direct call.
The 20x20 fixture is kept, and scaled cases (dense and CSR count matrices,
default and explicit n_up, DataFrame input, bad n_up) make _func_aucell, the
numba CPU kernel behind ov.es.aucell, dominate the run.
"""
import contextlib
import hashlib
import io

import numpy as np

TARGET_MODULES = ["omicverse.es._aucell"]   # diagnostic only


def setup():
    global ov, ad, sp, pd
    import anndata as ad
    import pandas as pd
    import scipy.sparse as sp
    import omicverse as ov
    run(make_inputs(0, split="dev"))


def _genes(n):
    return [f"G{i:04d}" for i in range(n)]


def _sigs(rng, genes, n_sig, size_lo, size_hi):
    sigs = {}
    for s in range(n_sig):
        k = int(rng.integers(size_lo, size_hi))
        pick = rng.choice(len(genes), k, replace=False)
        if s % 4 == 3:
            sigs[f"sig{s:02d}_w"] = {genes[j]: float(rng.choice([-1.0, 0.5, 1.0, 2.0])) for j in pick}
        else:
            sigs[f"sig{s:02d}"] = [genes[j] for j in pick]
    return sigs


def _adata(rng, n_cells, n_genes, sparse, lam=2.0):
    X = rng.poisson(lam, size=(n_cells, n_genes)).astype(np.float32)
    # zero-inflate like scRNA counts: many ties at zero and small integers
    X[rng.random(X.shape) < 0.5] = 0.0
    if sparse:
        X = sp.csr_matrix(X)
    a = ad.AnnData(X)
    a.var_names = _genes(n_genes)
    a.obs_names = [f"C{i:05d}" for i in range(n_cells)]
    return a


def make_inputs(seed, split="dev"):
    rng = np.random.default_rng(seed if split == "dev" else seed + 100_000)
    cases = []
    # the test fixture: 20 x 20 Poisson(3), 3 binary + 1 weighted signature
    r0 = np.random.default_rng(0)
    X = r0.poisson(3.0, size=(20, 20)).astype(np.float32)
    small = ad.AnnData(X)
    small.var_names = [f"G{i:02d}" for i in range(20)]
    small.obs_names = [f"C{i:02d}" for i in range(20)]
    g = list(small.var_names)
    small_sigs = {
        "sig_A": g[0:8], "sig_B": g[6:14], "sig_C": g[12:20],
        "sig_weighted": {x: (1.0 if i % 2 == 0 else -1.0) for i, x in enumerate(g[2:12])},
    }
    cases.append(("aucell", small, small_sigs, {"tmin": 3}))
    cases.append(("decoupler", small, small_sigs, {"tmin": 3}))
    # scaled dense, default n_up (top 5%)
    big = _adata(rng, 1600, 3000, sparse=False)
    cases.append(("aucell", big, _sigs(rng, list(big.var_names), 40, 8, 120), {"tmin": 5}))
    # scaled CSR, explicit n_up, signatures larger than n_up
    sbig = _adata(rng, 1200, 2500, sparse=True, lam=1.5)
    cases.append(("aucell", sbig, _sigs(rng, list(sbig.var_names), 30, 5, 300), {"tmin": 5, "n_up": 180}))
    # dispatcher on the dense matrix, float n_up
    cases.append(("decoupler", big, _sigs(rng, list(big.var_names), 12, 10, 60), {"tmin": 5, "n_up": 77.3}))
    # DataFrame input (returns scores), continuous values, n_up == nvar
    df_X = rng.lognormal(0.0, 1.0, size=(300, 400))
    df_X[rng.random(df_X.shape) < 0.3] = 0.0
    df = pd.DataFrame(df_X, index=[f"c{i}" for i in range(300)], columns=_genes(400))
    cases.append(("aucell_df", df, _sigs(rng, _genes(400), 10, 5, 60), {"tmin": 5, "n_up": 400}))
    cases.append(("aucell_df", df, _sigs(rng, _genes(400), 6, 5, 30), {"tmin": 5, "n_up": 2}))
    # non-finite values are rejected before the kernel
    bad = small.copy()
    bad.X = bad.X.copy()
    bad.X[3, 5] = np.nan
    cases.append(("aucell", bad, small_sigs, {"tmin": 3}))
    # bad n_up values
    cases.append(("aucell", small, small_sigs, {"tmin": 3, "n_up": 1}))
    cases.append(("aucell", small, small_sigs, {"tmin": 3, "n_up": 21}))
    cases.append(("aucell", small, small_sigs, {"tmin": 3, "n_up": "5"}))
    return cases


def _call(kind, data, sigs, kw):
    if kind == "aucell_df":
        return ov.es.aucell(data, signatures=sigs, engine="cpu", verbose=False, **kw)
    a = data.copy()
    if kind == "aucell":
        ret = ov.es.aucell(a, signatures=sigs, engine="cpu", verbose=False, **kw)
    else:
        ret = ov.es.decoupler(a, signatures=sigs, engine="cpu", method="aucell", verbose=False, **kw)
    return ret, a.obsm["score_aucell"]


def run(inputs):
    outs = []
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        for kind, data, sigs, kw in inputs:
            try:
                outs.append(("ok", _call(kind, data, sigs, kw)))
            except Exception as e:  # noqa: BLE001
                outs.append(("err", (type(e).__name__, str(e))))
    return outs


def _frame(df):
    if df is None:
        return None
    if isinstance(df, tuple):
        return [_frame(x) for x in df]
    if not hasattr(df, "columns"):
        return {"type": type(df).__name__, "repr": repr(df)[:200]}
    vals = np.ascontiguousarray(df.to_numpy())
    return {
        "type": type(df).__name__,
        "index": [str(x) for x in df.index],
        "columns": [str(x) for x in df.columns],
        "dtypes": [str(x) for x in df.dtypes],
        "shape": list(vals.shape),
        "sha": hashlib.sha256(vals.tobytes()).hexdigest(),
        "head": [repr(float(x)) for x in vals.ravel()[:16]],
        "sum": repr(float(np.nansum(vals))) if vals.dtype.kind == "f" else None,
    }


def normalize(out):
    res = []
    for status, v in out:
        if status == "err":
            res.append(["err", v[0], v[1]])
        elif isinstance(v, tuple):
            ret, obsm = v
            res.append(["ok", _frame(ret) if ret is not None else None, _frame(obsm)])
        else:
            res.append(["ok", _frame(v)])
    return res
