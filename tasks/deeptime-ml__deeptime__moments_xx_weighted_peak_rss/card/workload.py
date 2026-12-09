"""Peak memory of weighted second moments (deeptime-ml/deeptime#346).

Mirrors the PR's benchmark: a weighted `moments_XX` call on a 200000 x 80 float64 block, plus a weighted
`moments_XXXY` call and an unweighted call (unchanged code path). The data is built before the measured region;
the evaluator reports the rise of the process peak RSS (VmHWM) while the calls run.
The target module is loaded from the candidate tree into the installed `deeptime.covariance.util` package, which
supplies the compiled `covar_c` helpers.
The output also carries the dtype of every returned array and a digest of the input arrays taken after the calls,
so a patch that writes into the caller's arrays (for example weighting X in place) does not match.
"""
import hashlib
import importlib.util
import os
import sys

import numpy as np

TARGET_MODULES = ["deeptime.covariance.util._moments"]

def setup():
    global moments
    import deeptime.covariance.util  # noqa: F401  (installed from the pinned base; provides covar_c)
    path = os.path.join(os.environ["PERFORMBENCH_TREE"], "src", "deeptime", "covariance", "util", "_moments.py")
    spec = importlib.util.spec_from_file_location("deeptime.covariance.util._moments", path)
    moments = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = moments
    spec.loader.exec_module(moments)


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    X = rng.standard_normal((200_000, 80))
    Y = rng.standard_normal((200_000, 8))
    w = rng.random(200_000) + 0.5
    small = rng.standard_normal((500, 10))
    return X, Y, w, small


def run(inputs):
    X, Y, w, small = inputs
    out = []
    out.append(moments.moments_XX(X, weights=w, sparse_mode="dense"))
    out.append(moments.moments_XXXY(X, Y, weights=w, sparse_mode="dense"))
    out.append(moments.moments_XX(X[:20_000], sparse_mode="dense"))
    out.append(moments.moments_XX(small, weights=w[:500], sparse_mode="dense", diag_only=True))
    return out, inputs


def _digest(a):
    # hashes the array's own buffer (no copy), after the measured region
    return [str(a.dtype), list(a.shape), hashlib.blake2b(np.ascontiguousarray(a), digest_size=16).hexdigest()]


def normalize(result):
    out, inputs = result
    res = []
    for item in out:
        res.append([np.asarray(v, dtype=np.float64).tolist() if not np.isscalar(v) else float(v) for v in item])
    dtypes = [[str(v.dtype) if isinstance(v, np.ndarray) else "scalar" for v in item] for item in out]
    return {"values": res, "dtypes": dtypes, "inputs_after": [_digest(a) for a in inputs]}
