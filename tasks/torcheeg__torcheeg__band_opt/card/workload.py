"""Workload for torcheeg/torcheeg::BandSkewness.opt.

Mirrors test/transforms/test_numpy.py::TestNumpyTransforms::test_concat:
Concatenate([BandSkewness(), BandBinPower()]) and
Concatenate([Compose([MinMaxNormalize(), BandSkewness()]), BandBinPower()])
applied to random EEG of shape (32, 128), over a batch of seeded trials.
"""
import numpy as np

TARGET_MODULES = ["torcheeg.transforms.numpy.band"]   # diagnostic only

N_TRIALS = 3


def setup():
    global Concatenate, Compose, MinMaxNormalize, BandSkewness, BandBinPower
    from torcheeg.transforms import (Concatenate, Compose, MinMaxNormalize,
                                     BandSkewness, BandBinPower)
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    rs = np.random.RandomState((seed if split == "dev" else seed + 100_000) % (2**32))
    trials = [rs.randn(32, 128) for _ in range(N_TRIALS - 2)]
    # a couple of differently scaled / shaped recordings
    trials.append(rs.randn(32, 128) * 50.0 + 3.0)
    trials.append(rs.randn(14, 256))
    return trials


def run(inputs):
    outs = []
    for eeg in inputs:
        res = []
        for t in (Concatenate([BandSkewness(), BandBinPower()]),
                  Concatenate([Compose([MinMaxNormalize(), BandSkewness()]),
                               BandBinPower()]),
                  BandSkewness(sampling_rate=256, order=3)):
            try:
                res.append(t(eeg=eeg))
            except Exception as e:  # noqa: BLE001
                res.append(e)
        outs.append(res)
    return outs


def _norm_one(r):
    if isinstance(r, BaseException):
        return {"exc": type(r).__name__, "msg": str(r)}
    out = {"keys": sorted(r.keys())}
    for k in out["keys"]:
        v = r[k]
        if isinstance(v, np.ndarray):
            out[k] = {"type": "ndarray", "dtype": str(v.dtype),
                      "shape": list(v.shape), "values": v.tolist()}
        else:
            out[k] = {"type": type(v).__name__, "repr": repr(v)}
    return out


def normalize(out):
    return [[_norm_one(r) for r in res] for res in out]
