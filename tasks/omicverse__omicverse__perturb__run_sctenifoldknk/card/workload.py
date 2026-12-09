"""Workload for omicverse/omicverse::_run_sctenifoldknk.

Mirrors tests/single/test_perturb.py::test_sctenifoldknk_backend_ko (and the
kd/oe/layer variants next to it): a fake ``scTenifold`` module is injected into
``sys.modules`` exactly like ``_install_fake_sctenifoldknk`` does, then the public
entry point ``omicverse.single.perturb(..., backend='sctenifoldknk')`` is called.
The tiny 8-gene fixture is scaled up (more genes / cells / edges) so the backend
work dominates the sample instead of fixed call overhead.
"""
import hashlib
import sys
import types

import numpy as np
import pandas as pd

TARGET_MODULES = ["omicverse.single._perturb"]   # diagnostic only

N_GENES = 160
N_CELLS = 300
EDGE_P = 0.06


def _install_fake_sctenifoldknk(genes, wt):
    """Same API/semantics as the test fake: WT/KO tensors as gene x gene DataFrames,
    KO zeroes the target rows."""
    fake = types.ModuleType("scTenifold")
    idx = {g: i for i, g in enumerate(genes)}

    class _FakeKnk:
        def __init__(self, data=None, ko_genes=None, **kwargs):
            self.data = data
            self.ko_genes = list(ko_genes or [])
            self.shared_gene_names = list(genes)
            self.tensor_dict = {}
            self.d_regulation = None

        def build(self):
            ko = wt.copy()
            for g in self.ko_genes:
                if g in idx:
                    ko[idx[g], :] = 0.0
            self.tensor_dict = {
                key: pd.DataFrame(value, index=self.shared_gene_names,
                                  columns=self.shared_gene_names)
                for key, value in {"WT": wt.copy(), "KO": ko}.items()
            }

    fake.scTenifoldKnk = _FakeKnk
    sys.modules["scTenifold"] = fake
    return fake


def setup():
    global perturb, AnnData
    from anndata import AnnData
    from omicverse.single import perturb
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    rng = np.random.default_rng(seed if split == "dev" else seed + 100_000)
    genes = [f"G{i}" for i in range(N_GENES)]
    X = rng.poisson(2.0, size=(N_CELLS, N_GENES)).astype(float)
    mask = rng.random((N_GENES, N_GENES)) < EDGE_P
    np.fill_diagonal(mask, False)
    wt = np.where(mask, rng.uniform(0.001, 1.0, size=(N_GENES, N_GENES)), 0.0)
    # a few near-zero edges below the display threshold (as in the tests)
    small = rng.random((N_GENES, N_GENES)) < 0.01
    wt = np.where(small & ~mask, 0.001, wt)
    np.fill_diagonal(wt, 0.0)
    cases = [
        dict(target="G0", mode="ko"),
        dict(target=["G1", "G5", "G7"], mode="ko"),
        dict(target="G2", mode="kd", fold_change=3.0, layer="counts"),
        dict(target="G3", mode="oe", fold_change=3.0, grn_output=False),
        dict(target="G4", mode="ko", reverse=True, layer="counts"),
    ]
    return {"genes": genes, "X": X, "wt": wt, "cases": cases}


def _make_adata(X, genes, reverse):
    adata = AnnData(
        X=X.copy(),
        var=pd.DataFrame(index=list(genes)),
        obs=pd.DataFrame(index=[f"C{i}" for i in range(X.shape[0])]),
    )
    if reverse:
        adata = adata[:, ::-1].copy()
    adata.layers["counts"] = adata.X * 2
    return adata


def run(inputs):
    _install_fake_sctenifoldknk(inputs["genes"], inputs["wt"])
    out = []
    for case in inputs["cases"]:
        case = dict(case)
        adata = _make_adata(inputs["X"], inputs["genes"], case.pop("reverse", False))
        target = case.pop("target")
        try:
            out.append(perturb(adata, target=target, backend="sctenifoldknk", **case))
        except Exception as exc:  # captured as observable result
            out.append(exc)
    return out


def _f(x):
    x = float(x)
    if x != x:
        return "nan"
    return repr(x)


def _graph(G):
    if G is None:
        return None
    return {
        "type": type(G).__name__,
        "nodes": [str(n) for n in G.nodes],
        "edges": [f"{u!r}|{v!r}|{sorted((k, (type(w).__name__, _f(w)) if isinstance(w, (float, int, np.number)) else repr(w)) for k, w in d.items())!r}"
                  for u, v, d in G.edges(data=True)],
    }


def _df(df):
    if df is None:
        return None
    return {
        "type": type(df).__name__,
        "columns": [str(c) for c in df.columns],
        "dtypes": [str(t) for t in df.dtypes],
        "index": [repr(i) for i in df.index],
        "values": [repr(row) for row in df.itertuples(index=False, name=None)],
    }


def _arr(a):
    if a is None:
        return None
    a = np.asarray(a)
    # exact bit-level digest (C order) keeps the output small; values must match bit for bit
    return {"type": type(a).__name__, "dtype": str(a.dtype), "shape": list(a.shape),
            "sha256": hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
            if a.dtype != object else repr(a.tolist())}


def normalize(out):
    res = []
    for r in out:
        if isinstance(r, BaseException):
            res.append({"exc": type(r).__name__, "msg": str(r)})
            continue
        res.append({
            "cls": type(r).__name__,
            "target": r.target,
            "mode": r.mode,
            "backend": r.backend,
            "adata_perturbed": repr(r.adata_perturbed),
            "grn": _graph(r.grn),
            "grn_base": _graph(r.grn_base),
            "delta_grn": _df(r.delta_grn),
            "delta_expr": _df(r.delta_expr),
            "trajectory_shift": _arr(r.trajectory_shift),
            "delta_X": _arr(r.delta_X),
            "cell_names": None if r.cell_names is None else [type(r.cell_names).__name__, list(map(str, r.cell_names))],
            "gene_names": None if r.gene_names is None else [type(r.gene_names).__name__, list(map(str, r.gene_names))],
            "embedding": _arr(r.embedding),
            "meta": repr(sorted(r.meta.items())),
        })
    return res
