"""Workload for Unidata/netcdf4-python::_StartCountStride.

Mirrors test/test_empty_indexing.py::EmptyIndexingTestCase::test_multifile_selected_decoding:
three NETCDF4_CLASSIC files aggregated with MFDataset(check=True), read with
record selections combined with empty selections (plus nonempty controls), under
every auto_scale / auto_mask combination.  Each MFDataset read calls
_StartCountStride for the aggregate and again for every contributing file.
"""
import os
import random
import tempfile

import numpy as np

TARGET_MODULES = ["netCDF4.utils"]   # diagnostic only

EMPTY = np.array([], dtype=np.intp)
ATTRIBUTES = {
    'first_float': ({'scale_factor': np.float64(0.5)}, {}, {}),
    'last_float': ({}, {}, {'scale_factor': np.float32(0.5)}),
    'unsigned': ({'_Unsigned': 'true'}, {}, {'_Unsigned': 'true'}),
}
SELECTIONS = (
    2, 4, -1,
    slice(None), slice(2, 6), slice(1, 5), slice(None, None, 3),
    [0, 4, 2], [4, 0, 4], [0, 0, 0], [4, 4, 4],
    np.array([True, False, True, False, True, False]),
    EMPTY, slice(0),
)
EXTRA_KEYS = (
    (slice(None), [2, 0]), ([1, 3, 5], [0, 2]), (np.int64(3), slice(None, None, -1)),
    (Ellipsis, 1), (slice(None, None, -2), Ellipsis), ([5, 4, 3], 1),
    (np.array([0, 1, 2], dtype=np.int32), slice(1, 3)), (-6, [-1, 0]),
    (2.0, slice(None)), (np.zeros(6, dtype=bool), [1]),
    # invalid selections: exceptions are part of the observable result
    (EMPTY, 5), (6, slice(None)), ([7], slice(None)), (0.5, slice(None)),
    (Ellipsis, Ellipsis), (np.zeros((2, 2), dtype=int), 0), (0, 0, 0),
    (np.zeros(4, dtype=bool), slice(None)), ('x', 0), ('1', [0, 2]),
)

_ds = None


def _build():
    from netCDF4 import Dataset, MFDataset
    directory = tempfile.mkdtemp(prefix='pb_nc_')
    raw = np.arange(18, dtype='i2').reshape(6, 3)
    paths = []
    for number in range(3):
        path = os.path.join(directory, 'different%d.nc' % number)
        paths.append(path)
        with Dataset(path, 'w', format='NETCDF4_CLASSIC') as ds:
            ds.createDimension('time', None)
            ds.createDimension('y', 3)
            for name, attrs in ATTRIBUTES.items():
                variable = ds.createVariable(name, 'i2', ('time', 'y'))
                variable.setncatts(attrs[number])
                variable.set_auto_maskandscale(False)
                variable[:] = raw[number * 2:(number + 1) * 2]
    return MFDataset(paths, check=True)


def setup():
    global _ds
    _ds = _build()
    run(make_inputs(0, split="dev"))              # warm caches outside the timed region


def make_inputs(seed, split="dev"):
    keys = []
    for records in SELECTIONS:
        for empty in (EMPTY, slice(0)):
            keys.append((records, empty))
            keys.append((Ellipsis, records, empty))
            if isinstance(records, slice) and records == slice(None):
                keys.append((Ellipsis, empty))
        if isinstance(records, (int, np.integer)):
            keys.append((records, slice(None)))
    keys.extend(EXTRA_KEYS)
    # Same work for every seed; the seed only permutes the read order.
    r = random.Random(seed if split == "dev" else seed + 100_000)
    cases = []
    for name in ATTRIBUTES:
        for scale in (True, False):
            for mask in (True, False):
                order = list(keys)
                r.shuffle(order)
                cases.append((name, scale, mask, order))
    r.shuffle(cases)
    return cases


def run(inputs):
    out = []
    for name, scale, mask, keys in inputs:
        variable = _ds[name]
        variable.set_auto_scale(scale)
        variable.set_auto_mask(mask)
        for key in keys:
            try:
                out.append(('ok', variable[key]))
            except Exception as exc:              # production errors are observable
                out.append(('err', type(exc).__name__, str(exc)))
    return out


def normalize(out):
    res = []
    for item in out:
        if item[0] != 'ok':
            res.append(list(item))
            continue
        a = item[1]
        res.append(['ok', type(a).__name__, str(a.dtype), list(a.shape),
                    np.ma.getdata(a).tolist(), np.ma.getmaskarray(a).tolist()])
    return res
