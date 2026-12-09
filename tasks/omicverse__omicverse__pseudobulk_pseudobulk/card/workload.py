"""Workload for omicverse/omicverse::pseudobulk.

Mirrors tests/single/test_pseudobulk.py (per-sample, per-sample x per-celltype,
constant obs carried over / non-constant dropped, mode='mean', min_cells filter,
bad-argument errors) through the public entry point ``omicverse.single.pseudobulk``.
The 600-cell fixture is scaled to a cohort shape (sparse counts, many donor x
cell-type profiles, donor-level clinical columns) so the function body dominates.
"""
import contextlib
import hashlib
import io

import numpy as np
import pandas as pd

TARGET_MODULES = ["omicverse.single._pseudobulk"]   # diagnostic only


def setup():
    global target, ad, sp
    import anndata as ad
    import scipy.sparse as sp
    import omicverse as ov
    target = ov.single.pseudobulk
    run(make_inputs(0, split="dev"))


def _cohort(rng, n_cells, n_genes, n_donors, n_types, sparse):
    nnz = int(n_cells * n_genes * 0.10)
    rows = rng.integers(0, n_cells, nnz)
    cols = rng.integers(0, n_genes, nnz)
    data = rng.integers(1, 12, nnz).astype(np.float32)
    X = sp.csr_matrix((data, (rows, cols)), shape=(n_cells, n_genes))
    if not sparse:
        X = X.toarray()
    adata = ad.AnnData(X=X)
    donors = np.array([f"d{i}" for i in range(n_donors)])
    types = np.array([f"t{i}" for i in range(n_types)])
    adata.obs["donor"] = rng.choice(donors, n_cells)
    adata.obs["celltype"] = rng.choice(types, n_cells)
    for k in range(12):
        donor_val = {d: f"v{k}_{i % 7}" for i, d in enumerate(donors)}
        adata.obs[f"meta{k}"] = adata.obs["donor"].map(donor_val)
    # Mixed dtypes: categorical, integer, float with NaN (str 'nan') per donor.
    adata.obs["batch"] = pd.Categorical(adata.obs["donor"].map(
        {d: f"b{i % 5}" for i, d in enumerate(donors)}))
    adata.obs["age"] = adata.obs["donor"].map(
        {d: 20 + i for i, d in enumerate(donors)}).astype(np.int64)
    adata.obs["bmi"] = adata.obs["donor"].map(
        {d: (np.nan if i % 9 == 0 else 18.5 + i * 0.1) for i, d in enumerate(donors)})
    # Constant within (donor, celltype) but not within donor.
    adata.obs["lineage"] = adata.obs["celltype"].map(
        {t: f"L{i % 3}" for i, t in enumerate(types)})
    # Almost-constant: a single cell breaks it -> must be dropped.
    nearly = adata.obs["meta0"].to_numpy().copy()
    nearly[int(rng.integers(0, n_cells))] = "odd"
    adata.obs["nearly"] = nearly
    # Pandas nullable extension dtypes with missing values, constant per donor.
    adata.obs["visits"] = pd.array(adata.obs["donor"].map(
        {d: (None if i % 4 == 0 else i % 6) for i, d in enumerate(donors)}).tolist(), dtype="Int64")
    adata.obs["smoker"] = pd.array(adata.obs["donor"].map(
        {d: (None if i % 5 == 0 else bool(i % 2)) for i, d in enumerate(donors)}).tolist(),
        dtype="boolean")
    adata.obs["site"] = adata.obs["donor"].map(
        {d: (None if i % 6 == 0 else f"s{i % 4}") for i, d in enumerate(donors)}).astype("string")
    # Per-cell nullable values: never constant.
    adata.obs["umi_rank"] = pd.array(rng.integers(0, 50, n_cells), dtype="Int64")
    # Per-cell values: never constant.
    adata.obs["qc"] = rng.random(n_cells)
    adata.layers["counts"] = X.copy()
    # Non-integer values: aggregation must match bit for bit, not just in sum.
    norm = X.multiply(1.0 / 3.7) if sparse else X / 3.7
    adata.layers["lognorm"] = (norm.log1p() if sparse else np.log1p(norm)).astype(np.float32)
    adata.var_names = [f"g{i}" for i in range(n_genes)]
    adata.var["gene_kind"] = np.where(np.arange(n_genes) % 2 == 0, "a", "b")
    return adata


def make_inputs(seed, split="dev"):
    rng = np.random.default_rng(seed if split == "dev" else seed + 100_000)
    big = _cohort(rng, 30_000, 800, 200, 40, sparse=True)
    dense = _cohort(rng, 4_000, 120, 30, 8, sparse=False)
    return [
        (big, dict(sample_col="donor", groups_col="celltype", mode="sum")),
        (big, dict(sample_col="donor", mode="sum", layer="counts")),
        (dense, dict(sample_col="donor", groups_col="celltype", mode="mean",
                     layer="counts")),
        (dense, dict(sample_col="donor", groups_col="celltype", min_cells=20,
                     min_counts=400)),
        (dense, dict(sample_col="donor", groups_col="celltype", min_cells=10_000)),
        (big, dict(sample_col="donor", groups_col="celltype", mode="mean",
                   layer="lognorm")),
        (dense, dict(sample_col="age", groups_col="lineage", layer="lognorm")),
        (dense, dict(sample_col="celltype", mode="median")),
        (dense, dict(sample_col="not_a_col")),
        (dense, dict(sample_col="donor", mode="bogus")),
        (dense, dict(sample_col="donor", layer="missing")),
    ]


def run(inputs):
    outs = []
    for adata, kw in inputs:
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                res = target(adata, **kw)
            outs.append(("ok", res, buf.getvalue()))
        except Exception as e:  # noqa: BLE001
            outs.append(("err", f"{type(e).__name__}: {e}", buf.getvalue()))
    return outs


def _arr(a):
    kind = "sparse" if sp.issparse(a) else type(a).__name__
    if sp.issparse(a):
        a = a.toarray()
    a = np.ascontiguousarray(a)
    return [kind, str(a.dtype), list(a.shape), hashlib.sha256(a.tobytes()).hexdigest()]


def _frame(df):
    cols = []
    for c in df.columns:
        s = df[c]
        vals = [repr(v) for v in s.tolist()]
        cols.append([str(c), str(s.dtype), hashlib.sha256("\x1f".join(vals).encode()).hexdigest(),
                     vals[:3]])
    return {"index": [str(df.index.name), str(df.index.dtype),
                      hashlib.sha256("\x1f".join(map(str, df.index)).encode()).hexdigest(),
                      list(map(str, df.index[:3]))],
            "columns": cols}


def normalize(out):
    res = []
    for status, val, stdout in out:
        if status == "err":
            res.append({"err": val, "stdout": stdout})
            continue
        res.append({
            "type": type(val).__name__,
            "shape": list(val.shape),
            "X": _arr(val.X),
            "layers": [[repr(k), _arr(val.layers[k])] for k in val.layers.keys()],
            "obs": _frame(val.obs),
            "var": _frame(val.var),
            "uns": repr(sorted(val.uns.items())),
            "obsm": [repr(k) for k in val.obsm.keys()],
            "is_view": bool(val.is_view),
            "stdout": stdout,
        })
    return res
