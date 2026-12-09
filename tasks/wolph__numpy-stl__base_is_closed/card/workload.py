"""Workload for wolph/numpy-stl::Mesh.is_closed. Mirrors the repository benchmark
tests/test_mesh_properties.py::test_mass_properties_with_distant_small_component
(compound of Cube.stl plus a distant thin cuboid; check(exact=True) followed by
get_mass_properties_with_density, which itself calls check(True) -> is_closed)."""
import logging
import os
import random

import numpy as np

TARGET_MODULES = ["stl.base"]   # diagnostic only

# (length, thickness, distance, cube_distance) from the benchmark parametrization
PARAMS = [
    (20, 2e-8, 500000, 0),
    (1e10, 3.16e-14, 1e15, 0),
    (1e6, 2e-9, 0, 1e6),
    (1e15, 3.162e-14, -1e15, 0),
]
ITERS = 3


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append((record.levelname, record.getMessage()))


def setup():
    global Mesh, CUBE, HANDLER
    from stl.mesh import Mesh
    import stl
    root = os.path.dirname(os.path.dirname(os.path.abspath(stl.__file__)))
    CUBE = Mesh.from_file(os.path.join(root, "tests", "stl_binary", "Cube.stl")).data.copy()
    HANDLER = _ListHandler()
    lg = Mesh.logger
    lg.addHandler(HANDLER)
    lg.setLevel(logging.DEBUG)
    lg.propagate = False
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    cases = []
    for length, thickness, distance, cube_distance in PARAMS:
        for axis in (0, 1, 2):
            for tiny_first in (False, True):
                scale = 1.0 + r.randrange(8) / 8.0
                cases.append((length * scale, thickness, distance * scale, cube_distance,
                              axis, tiny_first, r.randrange(24), r.randrange(1, 24)))
    r.shuffle(cases)
    return cases


def _build(case):
    length, thickness, distance, cube_distance, axis, tiny_first = case[:6]
    cube = Mesh(CUBE.copy(), remove_empty_areas=False)
    tiny_data = cube.data.copy()
    cube_offset = np.zeros(3)
    cube_offset[axis] = cube_distance
    cube.translate(cube_offset)
    sides = np.full(3, thickness)
    sides[axis] = length
    offset = np.zeros(3)
    offset[axis] = distance
    if distance < 0:
        offset[np.arange(3) != axis] = -thickness
    tiny_data['vectors'] = tiny_data['vectors'] * sides / 2 + offset
    parts = [tiny_data, cube.data] if tiny_first else [cube.data, tiny_data]
    return Mesh(np.concatenate(parts))


def _f(a):
    a = np.asarray(a)
    return [str(a.dtype), list(a.shape), [repr(float(x)) for x in a.ravel()]]


def _safe(fn):
    try:
        r = fn()
        return ["ok", type(r).__name__, repr(r)]
    except Exception as e:  # noqa: BLE001
        return ["exc", type(e).__name__, str(e)]


def run(inputs):
    out = []
    for _ in range(ITERS):
        for case in inputs:
            HANDLER.records.clear()
            compound = _build(case)
            drop, nflip = case[6], case[7]
            res = {"check": _safe(lambda: compound.check(exact=True))}
            # open mesh (one facet dropped) and flipped-winding / non-exact variants
            open_mesh = Mesh(np.delete(compound.data, drop), remove_empty_areas=False)
            res["open_exact"] = _safe(lambda: open_mesh.is_closed(exact=True))
            flipped = Mesh(compound.data.copy(), remove_empty_areas=False)
            flipped.vectors[:nflip] = flipped.vectors[:nflip, ::-1]
            res["flipped_exact"] = _safe(lambda: flipped.is_closed(exact=True))
            # signed zeros on some facets: float equality must still pair the edges
            signed = Mesh(compound.data.copy(), remove_empty_areas=False)
            sub = signed.vectors[:nflip]
            sub[sub == 0] = -0.0
            res["signed_zero_exact"] = _safe(lambda: signed.is_closed(exact=True))
            # one shared vertex replaced by NaN everywhere: NaN never matches
            nan_mesh = Mesh(compound.data.copy(), remove_empty_areas=False)
            vertex = nan_mesh.vectors[drop, nflip % 3].copy()
            nan_mesh.vectors[(nan_mesh.vectors == vertex).all(axis=-1)] = np.nan
            res["nan_exact"] = _safe(lambda: nan_mesh.is_closed(exact=True))
            # extra degenerate facet (repeated vertex) far from the rest
            degen_data = np.zeros(len(compound.data) + 1, dtype=compound.data.dtype)
            degen_data[1:] = compound.data
            degen_data['vectors'][0] = [[7, 7, 7], [7, 7, 7], [7, 8 + drop, 9]]
            degen = Mesh(degen_data, remove_empty_areas=False)
            res["degenerate_exact"] = _safe(lambda: degen.is_closed(exact=True))
            res["inexact"] = _safe(lambda: compound.is_closed())
            volume, mass, cog, inertia = compound.get_mass_properties_with_density(2.3)
            res["mass"] = [_f(volume), _f(mass), _f(cog), _f(inertia)]
            res["data_unchanged"] = _f(compound.vectors)[2][:6]
            res["log"] = list(HANDLER.records)
            out.append(res)
    return out


def normalize(out):
    return out
