"""Workload for hildensia/bayesian_changepoint_detection::online_changepoint_detection.

Mirrors tests/test_integration.py::TestPerformanceIntegration::test_large_dataset_online
(5 mean-shift segments of 200 points, constant hazard lam=500, StudentT likelihood,
default device), plus a few small cases covering the other input shapes and the
error path exercised by tests/test_online_detection.py.
"""
import math

TARGET_MODULES = ["bayesian_changepoint_detection.bayesian_models"]   # diagnostic only


def setup():
    global torch, partial, bcd
    import torch
    from functools import partial
    import bayesian_changepoint_detection as bcd    # imported from the tree the parent selected
    torch.set_num_threads(1)
    run(make_inputs(0, split="dev"))              # warm caches outside the timed region


def _mean_shift(num_segments, segment_length, seed, shift=3.0, offset=0.0):
    # Same construction as generate_data.generate_mean_shift_example, built here
    # so the inputs do not depend on code in the candidate tree.
    g = torch.Generator().manual_seed(seed)
    parts = []
    for i in range(num_segments):
        mean = offset + (i % 2) * shift if i else offset
        parts.append(torch.randn(segment_length, generator=g) + mean)
    return torch.cat(parts)


def make_inputs(seed, split="dev"):
    import torch as _t  # noqa: F401  (make_inputs may run before setup)
    globals()["torch"] = _t
    s = 42 + seed if split == "dev" else 100_042 + seed
    return [
        # the benchmark case
        {"data": _mean_shift(5, 200, s), "lam": 500.0,
         "lik": dict(alpha=0.1, beta=0.01, kappa=1, mu=0)},
        # [T, 1] input, different prior and hazard, data far from zero
        {"data": _mean_shift(3, 40, s + 1, shift=2.0, offset=1000.0).unsqueeze(1), "lam": 30.0,
         "lik": dict(alpha=1.0, beta=1.0, kappa=0.5, mu=1000.0)},
        # single observation
        {"data": _mean_shift(1, 1, s + 2), "lam": 10.0, "lik": dict()},
        # constant data, lam = 1 (changepoint before every observation)
        {"data": torch.full((25,), 2.5), "lam": 1.0, "lik": dict(alpha=0.5, beta=0.5)},
        # invalid input: must raise
        {"data": torch.tensor([0.0, float("nan"), 1.0]), "lam": 10.0, "lik": dict()},
    ]


def run(inputs):
    out = []
    for case in inputs:
        lik = bcd.StudentT(**case["lik"])
        try:
            R, m = bcd.online_changepoint_detection(
                case["data"], partial(bcd.constant_hazard, case["lam"]), lik)
            out.append(("ok", R, m, lik))
        except Exception as e:  # noqa: BLE001
            out.append(("err", type(e).__name__, str(e), lik))
    return out


def _tensor(x):
    x = x.detach().cpu()
    return {"dtype": str(x.dtype), "shape": list(x.shape), "values": x.reshape(-1).tolist()}


def _lik_state(lik):
    return {
        "t": lik.t,
        "shift": lik._shift,
        "alpha": _tensor(lik.alpha), "beta": _tensor(lik.beta),
        "kappa": _tensor(lik.kappa), "mu_c": _tensor(lik._mu_c),
    }


def normalize(out):
    res = []
    for item in out:
        if item[0] == "err":
            res.append({"error": item[1], "msg": item[2], "lik": _lik_state(item[3])})
            continue
        _, R, m, lik = item
        Rc = R.detach().cpu()
        n = Rc.shape[1]
        # R[r, t] is 0 for r > t; record that exactly and only ship the upper triangle.
        cols = [Rc[: t + 1, t].tolist() for t in range(n)]
        below = bool((Rc.tril(-1) == 0).all())
        res.append({
            "R_type": type(R).__name__, "R_dtype": str(R.dtype), "R_shape": list(R.shape),
            "R_device": str(R.device), "R_cols": cols, "R_below_diag_zero": below,
            "map_type": type(m).__name__, "map_dtype": str(m.dtype),
            "map": [int(v) for v in m.tolist()],
            "lik": _lik_state(lik),
        })
    return res
