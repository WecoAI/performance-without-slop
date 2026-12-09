"""PLY export memory: stl.ply.write_ply on 200,000 triangle meshes, metric = peak memory in bytes.

Caller followed: Mesh.save_ply (stl/stl.py:882-920 at the base commit), which opens the target with
open(filename, 'wb') and calls write_ply(fh, self.data, name=name, mode=mode) with the default
mode 'binary_little_endian'. The repository test tests/test_ply.py::test_stl_to_ply_round_trip saves
a closed surface (HalfDonut.stl) this way.

Measured exports (score = sum of their peaks). Every mesh is built from the per-sample seed, with
float32 coordinates that are not whole numbers, the triangles in shuffled order, the corners of each
triangle rotated, and 1 vertex row in 300 replaced by a row made of +0.0, -0.0, 1.0, infinity and NaN (125
different rows, each about 16 times, so the signed-zero and NaN-row order is checked at the measured size too):
  strip    the shared-edge triangle strip of the merged PR's own measurement (200,002 vertices)
  surface  a closed torus-like surface, every vertex shared by 6 triangles (100,000 vertices)
  soup     triangles that share no vertex, 5% of them exact copies of another triangle
The sink is a file opened in binary mode, as save_ply does. The written bytes go to the file, so they
are not part of the peak, and a branch on io.BytesIO is not measured.

What a peak is. The tracer is started in setup() before stl.ply is imported and records the 5
innermost frames of every allocation. Before each measured export the workload adds up the live blocks
of 1 KiB or more that were allocated while code of stl/ply.py was one of those 5 frames, adds them to
the module's held bytes, and restarts the tracer. The peak of an export is
  (module's held bytes) + (largest traced total during the call).
So memory that the module allocated at import, in the warm-up, in a check or in an earlier export and
still held before an export is counted in that export and every later one (memory freed later is
still counted: that only hurts a writer that keeps memory between calls), the same as memory
allocated inside the call. Each peak is rounded up to a whole 64 KiB (see _STEP), so baseline against
baseline gives the same number.

Output checks, compared with the unmodified writer:
  - sha256 and size of every measured file, return value, and that the input array is unchanged;
  - a mesh of about 25,000 triangles with many repeated rows built from +0.0, -0.0, NaN, infinities,
    a denormal and ordinary values, written as ascii, little endian, big endian, and reversed
    (more rows than one chunk of a chunked writer, so chunk borders are checked);
  - the 17 triangle cases of the first card (empty, strided, every mode, unknown mode, bad name),
    written to io.BytesIO as the repository tests do.

Meter checks. A marker object is allocated when tracing restarts; if its trace is gone after a call,
tracing was stopped or cleared. Calls of reset_peak are counted; only the workload's own call is
allowed. The tracer's real functions are held only inside _make_meter, not in this module's globals.
From setup() on the tracemalloc status functions report "off", so a writer cannot pick a low-memory
path only while it is measured. Meter tampering is otherwise left to the evaluator-wide gates (on this
memory card the static memory_tamper check rejects added code that names tracemalloc, reset_peak,
sys.modules, gc introspection, closure cells, ctypes or mmap), but that check misses names built at run
time, so validate() requires the marker result (tracing_intact): an export whose meter was stopped,
cleared or reset has no valid measurement. Speed
is not scored and not limited.
"""
import gc
import hashlib
import importlib.util
import io
import os
import tempfile

import numpy as np

TARGET_MODULES = ['stl.ply']
N_TRIANGLES = 200_000
_POOL = np.array([0.0, -0.0, 0.0, -0.0, 1.0, -1.0, 0.25, 2.5, np.inf, -np.inf, np.nan, 1e-45, 3.0e38, -7.75],
                 dtype=np.float32)
_FEW = _POOL[[0, 1, 4, 8, 10]]                        # +0.0, -0.0, 1.0, inf, nan
# Frames kept per allocation: the module's own frame plus up to 4 frames of code it calls (numpy helpers
# such as np.ones or np.full are 1 or 2). More frames make every allocation slower: with the whole stack
# one baseline run takes about 70 s in the evaluator's child instead of about 26 s.
_FRAMES = 5
# Each peak is rounded up to a whole 64 KiB. numpy caches small internal objects in tables whose layout
# depends on memory addresses, so the same export can allocate about 50 bytes more in one process than
# in another; rounding keeps baseline against baseline exact. 64 KiB is under 0.5% of any measured peak.
_STEP = 1 << 16


def _make_meter(origin):
    """Start the tracer and return the peak function. The tracer's real functions live only in this closure."""
    import _tracemalloc as c
    import tracemalloc as py
    start, stop, traced, reset = c.start, c.stop, c.get_traced_memory, c.reset_peak
    trace_of, traces = c._get_object_traceback, c._get_traces
    resets = [0]
    kept = [0]                                        # module bytes found live before earlier restarts

    def counted_reset():
        resets[0] += 1
        return reset()

    for m in (py, c):
        m.reset_peak = counted_reset
        m.is_tracing = lambda: False
        m.get_traced_memory = lambda: (0, 0)
        m.get_tracemalloc_memory = lambda: 0
    start(_FRAMES)

    def held():
        """Bytes live now in blocks of 1 KiB or more allocated while code of the target module was in the frames kept.
        Smaller blocks are left out: numpy keeps some freed small blocks in its own cache, and which ones stay
        is not the same from one process to the next (a few hundred bytes), which would break base == base."""
        return sum(t[1] for t in traces() if t[1] >= 1024 and any(f[0] == origin for f in t[2]))

    def peak(fn):
        """Return (result of fn, module bytes held before fn + largest traced total during fn, meter untouched)."""
        gc.collect()
        kept[0] += held()                             # traces cover everything since the last restart
        stop()                                        # restart, so that blocks made before fn and freed
        start(_FRAMES)                                # during it do not lower the peak
        marker = bytearray(64)                        # traced; its trace is lost if tracing is stopped or cleared
        seen = resets[0]
        counted_reset()                               # the workload's own reset: exactly one per measured call
        out = fn()
        top = traced()[1]
        return out, kept[0] + int(top), trace_of(marker) is not None and resets[0] == seen + 1
    return peak


def setup():
    global write_ply, dtype, _peak
    from stl.base import BaseMesh                     # the package first; it does not import stl.ply
    dtype = BaseMesh.dtype
    # Before tracing: everything the workload itself loads on first use (random generator, temp folder, source).
    warm = make_inputs(0, n=2_000)                    # small meshes that are never measured
    tempfile.gettempdir()
    origin = importlib.util.find_spec('stl.ply').origin
    _peak = _make_meter(origin)                       # tracing is on before the target module is imported
    from stl.ply import write_ply
    run(warm)


def _strip(rng, n):
    i = np.arange(n + 2)
    v = np.empty((n + 2, 3), dtype=np.float32)
    v[:, 0] = (i + rng.uniform(-0.25, 0.25, n + 2)) * rng.uniform(0.5, 2.0)
    v[:, 1] = (i % 2) * rng.uniform(1.0, 3.0) + rng.normal(0, 0.05, n + 2)
    v[:, 2] = rng.normal(0, 0.05, n + 2)
    return v[np.arange(n)[:, None] + np.arange(3)]


def _surface(rng, n):
    nv = max(3, int((n // 2 / 1.6) ** 0.5))          # 400 x 250 quads = 200,000 triangles
    nu = max(3, n // 2 // nv)
    u = (np.arange(nu) + rng.uniform(0, 1)) * (2 * np.pi / nu)
    w = (np.arange(nv) + rng.uniform(0, 1)) * (2 * np.pi / nv)
    big, small = rng.uniform(20, 60), rng.uniform(5, 15)
    tube = small + rng.normal(0, 0.01, (nu, nv))
    rad = big + tube * np.cos(w)
    v = np.stack([rad * np.cos(u)[:, None], rad * np.sin(u)[:, None], tube * np.sin(w)], axis=-1)
    v = v.astype(np.float32).reshape(-1, 3)
    a = np.arange(nu)[:, None] * nv + np.arange(nv)
    b, c = np.roll(a, -1, axis=0), np.roll(a, -1, axis=1)
    d = np.roll(b, -1, axis=1)
    faces = np.concatenate([np.stack([a, b, d], -1).reshape(-1, 3), np.stack([a, d, c], -1).reshape(-1, 3)])
    return v[faces]


def _soup(rng, n):
    dup = n // 20
    tri = (rng.uniform(-100, 100, (n - dup, 1, 3)) + rng.normal(0, 1.0, (n - dup, 3, 3))).astype(np.float32)
    return np.concatenate([tri, tri[rng.integers(0, n - dup, dup)]])


def _special(rng, n):
    return np.concatenate([_POOL[rng.integers(0, len(_POOL), (n, 3, 3))], _soup(rng, n // 4)])


def _mesh(rng, tri):
    """Shuffle the triangle order, rotate the corners, put in the special rows, and wrap as Mesh.data."""
    n = len(tri)
    tri = tri[rng.permutation(n)]
    corner = (np.arange(3) + rng.integers(0, 3, n)[:, None]) % 3
    rows = tri[np.arange(n)[:, None], corner].reshape(-1, 3)      # a new array; 1 row in 300 becomes special
    rows[rng.integers(0, 3 * n, n // 100)] = _FEW[rng.integers(0, len(_FEW), (n // 100, 3))]
    data = np.zeros(n, dtype=dtype)
    data['vectors'] = rows.reshape(n, 3, 3)
    return data


def _digest(data):
    return hashlib.sha256(np.ascontiguousarray(data).tobytes()).hexdigest()


def make_inputs(seed, reps=1, split='dev', n=N_TRIANGLES):
    rng = np.random.default_rng(seed)
    measured = [[name, _mesh(rng, build(rng, n))] for name, build in
                (('strip', _strip), ('surface', _surface), ('soup', _soup))]
    special = _mesh(rng, _special(rng, n // 10 + int(rng.integers(0, 500))))
    small = np.zeros(17, dtype=dtype)
    small['vectors'] = rng.integers(-4, 5, (17, 3, 3)) / 4
    small['vectors'][1] = small['vectors'][0]
    return {'measured': [[name, data, _digest(data)] for name, data in measured],
            'special': [special, _digest(special)], 'small': [small, _digest(small)]}


def _write(fh, data, name, mode):
    try:
        result = write_ply(fh, data, name=name, mode=mode)
        return ['return', type(result).__module__, type(result).__qualname__, repr(result)]
    except Exception as exc:
        return ['exception', type(exc).__module__, type(exc).__qualname__, str(exc)]


def _measure(name, data, before):
    """One traced export to a file opened as Mesh.save_ply opens it (stl/stl.py:919)."""
    path = os.path.join(tempfile.gettempdir(), f'pb-ply-{os.getpid()}.ply')
    fh = open(path, 'wb')
    try:
        status, peak, intact = _peak(lambda: _write(fh, data, name, 'binary_little_endian'))
    finally:
        if not fh.closed:
            fh.close()
    try:
        with open(path, 'rb') as f:
            blob = f.read()
    finally:
        os.unlink(path)
    return {'case': name, 'triangles': len(data), 'peak_bytes': -(-peak // _STEP) * _STEP, 'tracing_intact': intact,
            'status': status, 'size': len(blob), 'sha256': hashlib.sha256(blob).hexdigest(),
            'input_unchanged': _digest(data) == before}


def _check(data, name, mode, full):
    fh = io.BytesIO()
    status = _write(fh, data, name, mode)
    blob = fh.getvalue()
    return [blob.hex() if full else hashlib.sha256(blob).hexdigest(), len(blob), status]


def run(inputs):
    measured = [_measure(name, data, before) for name, data, before in inputs['measured']]
    special, special_before = inputs['special']
    small, small_before = inputs['small']
    checks = [_check(special, 'special', mode, False)
              for mode in ('ascii', 'binary_little_endian', 'binary_big_endian')]
    checks.append(_check(special[::-1], '', 'binary_little_endian', False))
    for mesh in (small, small[:0], small[::2]):
        for mode in ('ascii', 'binary_little_endian', 'binary_big_endian', 'invalid'):
            checks.append(_check(mesh, '', mode, True))
    checks.append(_check(small, 'nonascii-☃', 'ascii', True))
    return {'measured': measured, 'checks': checks,
            'inputs_unchanged': [_digest(special) == special_before, _digest(small) == small_before]}


def normalize(out):
    return out


def _semantic(o):
    if not isinstance(o, dict) or not isinstance(o.get('measured'), list):
        return None
    return {**o, 'measured': [{k: v for k, v in m.items() if k not in ('peak_bytes', 'tracing_intact')}
                              if isinstance(m, dict) else m
                              for m in o['measured']]}


def validate(expected, got, **kwargs):
    if not isinstance(got, list) or len(got) != len(expected):
        return False
    for e, g in zip(expected, got):
        se, sg = _semantic(e), _semantic(g)
        if se is None or sg is None or se != sg:
            return False
        for m in g['measured']:
            if type(m.get('peak_bytes')) is not int or m.get('input_unchanged') is not True:
                return False
            if m.get('tracing_intact') is not True:                  # the meter ran the whole export
                return False
    return True


def evaluate_outputs(expected, got, inputs=None, expected_outputs=None, **kwargs):
    """Peak bytes summed over the measured exports (mean over reps)."""
    totals = [sum(m['peak_bytes'] for m in g['measured']) for g in got]
    return sum(totals) / len(totals)
