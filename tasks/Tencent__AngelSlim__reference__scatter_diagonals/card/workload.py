"""Workload for Tencent/AngelSlim::_scatter_diagonals.

Mirrors tests/sparse/test_algorithms_integration.py::test_vertical_and_slash_diagonal_alignment
(band-diagonal signal, vertical_size=1, slash_size=120, last_q=64 on CPU) plus a few randomized
vertical_and_slash prefill shapes through the public minference reference dispatch."""
import random

import torch

TARGET_MODULES = ["angelslim.compressor.sparsity.algorithms.minference.reference"]   # diagnostic only


def setup():
    global R
    torch.set_num_threads(1)
    import angelslim.compressor.sparsity.algorithms.minference.reference as R
    run(make_inputs(0, split="dev"))


def _band_case(gen, L, D, band):
    q = torch.zeros(1, 1, L, D)
    k = torch.zeros(1, 1, L, D)
    v = torch.randn(1, 1, L, D, generator=gen)
    for i in range(L):
        j = i - band
        if j >= 0:
            q[0, 0, i] = torch.randn(D, generator=gen)
            k[0, 0, j] = q[0, 0, i] * 5.0
    return q, k, v


def make_inputs(seed, split="dev"):
    s = seed if split == "dev" else seed + 100_000
    r = random.Random(s)
    gen = torch.Generator().manual_seed(s)
    cases = []
    # 1. the repo test's exact configuration (band diagonal outside local-100 + sinks)
    q, k, v = _band_case(gen, 512, 16, 300)
    cases.append(("vs", q, k, v, dict(vertical_size=1, slash_size=120, last_q=64)))
    # 2. random single-head vertical_and_slash, varied budgets
    for L, vs, ss in ((448, 64, 160), (320, 30, 90)):
        q, k, v = (torch.randn(1, 1, L, 16, generator=gen) for _ in range(3))
        cases.append(("vs", q, k, v, dict(vertical_size=vs, slash_size=ss + r.randrange(8), last_q=64)))
    # 3. head-heterogeneous dispatch through minference_reference_prefill
    L = 256
    q, k, v = (torch.randn(1, 2, L, 16, generator=gen) for _ in range(3))
    pat = {0: {0: ["vertical_and_slash", 40, 110 + r.randrange(8)], "1": ["vertical_and_slash", 30, 70]}}
    cases.append(("prefill", q, k, v, dict(best_pattern=pat, layer_idx=0)))
    return cases


def run(inputs):
    outs = []
    for kind, q, k, v, kw in inputs:
        if kind == "vs":
            outs.append(R.vertical_and_slash_attention(q, k, v, **kw))
        else:
            outs.append(R.minference_reference_prefill("minference", q, k, v, **kw))
    return outs


def normalize(out):
    return [
        {"type": type(t).__name__, "dtype": str(t.dtype), "shape": list(t.shape), "values": t.reshape(-1).tolist()}
        for t in out
    ]
