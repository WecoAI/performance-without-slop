"""Workload for wolph/numpy-stl::BaseMesh.is_convex.

Meshes as CAD exports produce them: boxes and octagonal prisms whose flat faces are split into a grid of triangles
(so many triangles share one face plane), plus non-convex variants (one vertex pushed inward or outward) that must
still return False. The timed set follows the validation pass of the merged pull request (a tessellated box that is
checked in full, next to real STL files of tests/test_mesh_properties.py::test_is_convex, most of which return False
after a few faces). It mixes three kinds of coordinates:
  * round sizes (exact in binary): a box turned so that its faces are slanted, and prisms; checked in full;
  * millimetre sizes with decimals and an offset (not exact in binary): axis-aligned boxes are still checked in full,
    but the triangles of one face no longer have bit-identical normals;
  * a millimetre prism and a freely rotated millimetre box: here float32 rounding decides, and the unmodified code
    usually returns False after a few faces.

Output: {"timed": one bool per timed mesh, "edge_cases": one result per edge-case mesh}. The edge-case meshes are
small (so they cost little) and are checked in normalize(), which the harness calls after the timed region: random
tetrahedra and loose triangles, boxes with few triangles per plane, unoriented, inside-out, open and dented meshes,
normals that were scaled, zeroed, negated or left stale, parallel faces at different offsets, NaN and infinite
vertices, coordinates large enough to overflow float32, an empty mesh, and small meshes with coordinates that are
not exact in binary (_rounding_cases). Three edge-case meshes are as large as the timed ones (_large_rounding_cases),
so the exact answer is also checked on large meshes where rounding decides. (A "pin" output that compared CPU time with wall time
was dropped on 5 Dec 2026: coarse CPU accounting could reject a correct fast candidate; the evaluator's one-core
pin and one-thread environment still apply, and a parallel candidate gets no credit from them.)

Rule for the answers: every bool must equal the bool of the unmodified is_convex, also where float32 rounding of a
projection decides it (the instructions ask for the exact, non-tolerant comparison). Baseline and candidate run on
the same machine with the same numpy, so the reference is the same on both sides. A candidate that computes the same
projections with a different numpy call (for example one matrix product over all normals) rounds differently and
gets a different answer on some of these meshes.
"""
import random

import numpy as np

TARGET_MODULES = ["stl.base"]


def setup():
    global Mesh
    from stl.mesh import Mesh
    run(make_inputs(0))


def _grid(p0, du, dv, k):
    tris = []
    for a in range(k):
        for b in range(k):
            q00 = p0 + du * (a / k) + dv * (b / k)
            q10 = p0 + du * ((a + 1) / k) + dv * (b / k)
            q01 = p0 + du * (a / k) + dv * ((b + 1) / k)
            q11 = p0 + du * ((a + 1) / k) + dv * ((b + 1) / k)
            tris.append((q00, q10, q11))
            tris.append((q00, q11, q01))
    return tris


def _box(r, k, mm=False):
    if mm:
        sx, sy, sz = (r.uniform(5.0, 80.0) for _ in range(3))    # millimetres with decimals: not exact in binary
    else:
        sx, sy, sz = (r.randrange(1, 9) * 0.5 for _ in range(3))  # dyadic sizes: every vertex is exact
    c = np.array([-sx / 2, -sy / 2, -sz / 2])
    X, Y, Z = np.array([sx, 0, 0]), np.array([0, sy, 0]), np.array([0, 0, sz])
    tris = []
    for p0, du, dv in ((c, X, Y), (c + Z, X, Y), (c, X, Z), (c + Y, X, Z), (c, Y, Z), (c + X, Y, Z)):
        tris += _grid(p0, du, dv, k)
    return tris


OCTAGON = [(2, 1), (1, 2), (-1, 2), (-2, 1), (-2, -1), (-1, -2), (1, -2), (2, -1)]


def _prism(r, k, mm=False):
    if mm:
        h, s = r.uniform(5.0, 80.0), r.uniform(3.0, 30.0)
    else:
        h, s = r.randrange(2, 9) * 0.5, r.randrange(1, 4) * 0.5
    ring = [np.array([x * s, y * s, 0.0]) for x, y in OCTAGON]
    n = len(ring)
    top = np.array([0, 0, h])
    tris = []
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        tris += _grid(a, b - a, top, k)                       # side wall split into k x k cells
        tris.append((np.zeros(3), a, b))                      # bottom fan
        tris.append((top, a + top, b + top))                  # top fan
    return [tuple(v - np.array([0, 0, h / 2]) for v in t) for t in tris]


# An integer matrix with orthogonal rows and columns (three times a rotation): a box with dyadic sizes turned by it has
# six slanted faces and still only coordinates, normals and projections that are exact in float32.
LATTICE_TURN = ((1, 2, 2), (2, 1, -2), (2, -2, 1))


def _lattice_turn(r):
    """LATTICE_TURN with its rows in a random order and with random signs: always the same kind of mesh."""
    return np.array([[r.choice((-1, 1)) * x for x in row] for row in r.sample(LATTICE_TURN, 3)], dtype=np.float64)


def _free_turn(r):
    """A random rotation matrix (from a random unit quaternion)."""
    q = np.array([r.gauss(0, 1) for _ in range(4)])
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _shift(r):
    return np.array([r.uniform(-100.0, 100.0) for _ in range(3)])   # the part is not at the origin


def _mesh(tris, dent=None, turn=None, shift=None):
    arr = np.array(tris, dtype=np.float64)
    if dent is not None:
        i, scale = dent
        arr[arr.reshape(-1, 3).tolist().index(arr[i // 3][i % 3].tolist()) // 3, 0] *= scale
    if turn is not None:
        arr = arr @ turn.T                                    # the origin stays inside
    cen = arr.mean(axis=1)
    nrm = np.cross(arr[:, 1] - arr[:, 0], arr[:, 2] - arr[:, 0])
    flip = (nrm * cen).sum(axis=1) < 0                        # orient every face outward (origin is inside)
    arr[flip, 1], arr[flip, 2] = arr[flip, 2].copy(), arr[flip, 1].copy()
    if shift is not None:
        arr = arr + shift
    m = Mesh(np.zeros(len(arr), dtype=Mesh.dtype))
    m.vectors[:] = arr
    m.update_normals()
    return m


class _Seeded(list):
    """A list that remembers the seed it was built from, so normalize() can vary the edge cases per sample."""
    seed = 0


def make_inputs(seed):
    r = random.Random(seed)
    meshes = _Seeded()
    meshes.seed = seed
    meshes.append(_mesh(_box(r, 8), turn=_lattice_turn(r)))          # round sizes, slanted faces: checked in full
    for _ in range(2):
        meshes.append(_mesh(_box(r, 8, mm=True), shift=_shift(r)))   # millimetre sizes: checked in full
    meshes.append(_mesh(_prism(r, 4)))                               # round sizes: checked in full
    meshes.append(_mesh(_prism(r, 4, mm=True), shift=_shift(r)))     # millimetre sizes: rounding decides
    meshes.append(_mesh(_box(r, 8, mm=True), turn=_free_turn(r), shift=_shift(r)))   # rotated: rounding decides
    t = _box(r, 8, mm=True)
    meshes.append(_mesh(t, dent=(r.randrange(len(t) * 3), 1.3), shift=_shift(r)))   # pushed outward: not convex
    t = _prism(r, 4)
    meshes.append(_mesh(t, dent=(r.randrange(len(t) * 3), 0.6)))   # pushed inward: not convex
    r.shuffle(meshes)
    return meshes


def run(meshes):
    out = _Seeded(bool(m.is_convex()) for m in meshes)
    out.seed = getattr(meshes, "seed", 0)
    return out


# ---------------------------------------------------------------------------- edge cases (not timed)
def _raw(arr, normals=None):
    """A mesh with exactly these triangles, in this order and orientation. normals=None: computed from them."""
    arr = np.asarray(arr, dtype=np.float32).reshape(-1, 3, 3)
    m = Mesh(np.zeros(len(arr), dtype=Mesh.dtype))
    m.vectors[:] = arr
    if normals is None:
        m.update_normals()
    else:
        m.normals[:] = normals
    return m


def _outward(arr):
    """Orient every triangle away from the centroid of the mesh."""
    arr = np.array(arr, dtype=np.float64).reshape(-1, 3, 3)
    nrm = np.cross(arr[:, 1] - arr[:, 0], arr[:, 2] - arr[:, 0])
    flip = (nrm * (arr.mean(axis=1) - arr.reshape(-1, 3).mean(axis=0))).sum(axis=1) < 0
    arr[flip, 1], arr[flip, 2] = arr[flip, 2].copy(), arr[flip, 1].copy()
    return arr


def _flip(arr, i):
    arr = arr.copy()
    arr[i, 1], arr[i, 2] = arr[i, 2].copy(), arr[i, 1].copy()
    return arr


def _point(r):
    return [r.randrange(-16, 17) / 4 for _ in range(3)]             # dyadic: every projection is exact


def _small_box(r):
    k = r.choice((1, 2))                                            # 2 or 8 triangles per plane
    arr = _outward(_box(r, k))
    return arr[r.sample(range(len(arr)), len(arr))]                 # triangles in random order


def _clean_normals(arr):
    return np.cross(arr[:, 1] - arr[:, 0], arr[:, 2] - arr[:, 0]).astype(np.float32)


TETRA = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


def _rounding_cases(r):
    """Small meshes with coordinates that are not exact in binary: float32 rounding of the projections decides."""
    meshes = []
    for _ in range(40):                                             # random tetrahedra
        p = [[r.uniform(-30.0, 30.0) for _ in range(3)] for _ in range(4)]
        meshes.append(_raw(_outward([(p[a], p[b], p[c]) for a, b, c in TETRA])))
    for j in range(8):                                              # millimetre boxes and prisms, few triangles
        arr = _outward(_box(r, r.choice((1, 2)), mm=True) if j % 2 else _prism(r, r.choice((1, 2)), mm=True))
        if j % 4 >= 2:
            arr = arr @ _free_turn(r).T
        meshes.append(_raw(arr + _shift(r)))
    return meshes


def edge_cases(seed):
    r = random.Random(seed * 7919 + 17)
    meshes = _rounding_cases(r)
    for j in range(12):                                             # random tetrahedra, every third unoriented
        p = [_point(r) for _ in range(4)]
        arr = _outward([(p[a], p[b], p[c]) for a, b, c in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))])
        meshes.append(_raw(_flip(arr, r.randrange(4)) if j % 3 == 2 else arr))
    for _ in range(8):                                              # loose triangles: open, mostly not convex
        meshes.append(_raw([[_point(r) for _ in range(3)] for _ in range(r.randrange(1, 5))]))
    for _ in range(2):
        arr = _small_box(r)
        n = len(arr)
        nrm = _clean_normals(arr)
        meshes.append(_raw(arr))
        meshes.append(_raw(_flip(arr, r.randrange(n))))             # one triangle facing inward
        meshes.append(_raw(arr[:, ::-1]))                           # inside out
        meshes.append(_raw(arr[r.randrange(1, 4):]))                # open: triangles missing
        for scale in (1.25, 0.5):                                   # one corner pushed outward / inward
            dented = arr.copy()
            dented[r.randrange(n), r.randrange(3)] *= scale
            meshes.append(_raw(dented))
        meshes.append(_raw(arr, nrm * np.array([2.0 ** r.randrange(-3, 4) for _ in range(n)])[:, None]))
        meshes.append(_raw(arr, np.zeros_like(nrm)))
        meshes.append(_raw(arr, -nrm))
        meshes.append(_raw(arr, nrm[r.sample(range(n), n)]))        # stale normals
        other = _small_box(r) + np.array([r.randrange(1, 17) * 0.5, 0.0, 0.0])
        both = np.concatenate([arr, other])                         # two boxes: parallel faces, different offsets
        meshes.append(_raw(both))
        meshes.append(_raw(both[r.sample(range(len(both)), len(both))]))
        meshes.append(_raw(both[::-1]))
        for bad in (np.nan, np.inf, -np.inf):                       # one non-finite coordinate
            broken = arr.copy()
            broken[r.randrange(n), r.randrange(3), r.randrange(3)] = bad
            meshes.append(_raw(broken))                             # normals computed from the broken mesh
            meshes.append(_raw(broken, nrm))                        # normals of the intact mesh
        broken = nrm.copy()
        broken[r.randrange(n), r.randrange(3)] = np.nan
        meshes.append(_raw(arr, broken))
        meshes.append(_raw(arr * 2.0 ** 100))                       # normals overflow to inf
        meshes.append(_raw(arr * 2.0 ** 80, nrm * np.float32(2.0 ** 80)))   # every projection overflows
        flat = np.array(_grid(np.zeros(3), np.array([2.0, 0, 0]), np.array([0, 1.5, 0]), 2))
        meshes.append(_raw(flat))
        meshes.append(_raw(_flip(flat, r.randrange(len(flat)))))
        loose = _outward(_box(r, 2)) * np.array([r.uniform(0.7, 1.9) for _ in range(3)])   # not dyadic
        loose[r.randrange(len(loose)), r.randrange(3)] *= 1.3       # far outside: False by a wide margin
        meshes.append(_raw(loose))
    meshes.append(_raw(np.zeros((0, 3, 3))))                        # empty mesh
    meshes.append(_raw([[_point(r) for _ in range(3)]]))            # one triangle
    return meshes + _large_rounding_cases(random.Random(seed * 7919 + 23))


def _large_rounding_cases(r):
    """Meshes as large as the timed ones where float32 rounding decides and the unmodified code is often True, so the
    exact answer is also checked on large meshes: two prisms with round sizes at a millimetre offset (272 triangles,
    True in about half) and a box with round sizes turned by LATTICE_TURN at a millimetre offset (768 triangles)."""
    meshes = [_mesh(_prism(r, 4), shift=_shift(r)) for _ in range(2)]
    meshes.append(_mesh(_box(r, 8), turn=_lattice_turn(r), shift=_shift(r)))
    return meshes


def _answer(mesh):
    try:
        return bool(mesh.is_convex())
    except Exception as e:                                          # an error is an answer too; base raises none
        return "raises " + type(e).__name__


def normalize(out):
    with np.errstate(all="ignore"):                                 # overflow in the edge cases is intended
        meshes = edge_cases(getattr(out, "seed", 0))                # fresh objects for every sample
        return {"timed": list(out), "edge_cases": [_answer(m) for m in meshes]}
