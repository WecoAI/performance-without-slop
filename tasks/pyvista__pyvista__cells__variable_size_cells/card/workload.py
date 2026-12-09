"""Mirror test_create_mixed_cells; add small API semantic probes.

The two large cases use the benchmark's 2,000 ragged polygons of 3--7 ids.
The first is verbatim; the second varies ids and row lengths with the pair seed.
Inputs are prepared outside timing, as in the repository benchmark.
"""
TARGET_MODULES = ['pyvista.core.utilities.cells']


def setup():
    global np, pv, target, warnings, base64, json, zlib
    import json
    import zlib
    import base64
    import warnings
    import numpy as np
    import pyvista as pv
    from pyvista.core.utilities.cells import create_mixed_cells as target
    run(make_inputs(0))


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    polygon = pv.CellType.POLYGON
    cases = [
        ({polygon: [np.arange(i % 5 + 3) for i in range(2000)]}, None),
        ({polygon: [rng.integers(0, 500, size=int(n), dtype=np.int64)
                    for n in rng.integers(3, 8, size=2000)]}, 500),
    ]
    for dtype in (np.int8, np.int16, np.int32, np.int64, np.uint8,
                  np.uint16, np.uint32, np.uint64, '>i4'):
        rows = [np.asarray([2, 0, 1], dtype=dtype),
                np.asarray([5, 4, 3, 2], dtype=dtype)]
        cases.append(({polygon: rows}, 6))
        cases.append(({polygon: np.asarray([[0, 2, 1], [4, 3, 5]], dtype=dtype)}, 6))
    cases.extend([
        ({polygon: []}, 0),
        ({polygon: ()}, None),
        ({polygon: [[1, 2, 0], (2, 3, 4, 5)]}, 6),
        ({polygon: [np.arange(10)[::-2], np.arange(12)[::3]]}, 12),
        ({polygon: [np.array([0, 1], dtype=np.int16), np.array([2, 3, 4], dtype=np.uint32)]}, None),
        ({polygon: np.asfortranarray(np.arange(12).reshape(3, 4))}, 12),
        ({polygon: np.arange(30).reshape(5, 6)[::2, ::2]}, 30),
        ({polygon: np.empty((0, 3), dtype=np.int32)}, 0),
        ({polygon: np.empty((3, 0), dtype=np.int32)}, 0),
        ({polygon: np.empty((0, 0), dtype=np.int64)}, None),
        ({polygon: [np.array([2**32, 2**32 + 1, 0], dtype=np.int64)]}, None),
        ({polygon: [np.array([2**63, 0], dtype=np.uint64)]}, None),
        ({polygon: [np.array([1], dtype=np.uint64), np.array([2], dtype=np.int64)]}, None),
        ({polygon: [np.arange(3)], pv.CellType.TRIANGLE: np.array([[2, 1, 0]], dtype=np.int32)}, 3),
        ({pv.CellType.TRIANGLE: np.array([[2, 1, 0]], dtype=np.int32), polygon: [np.arange(3)]}, 3),
    ])
    for cell_type in (pv.CellType.POLY_VERTEX, pv.CellType.POLY_LINE,
                      pv.CellType.TRIANGLE_STRIP, pv.CellType.LAGRANGE_TRIANGLE,
                      pv.CellType.BEZIER_TRIANGLE, pv.CellType.CONVEX_POINT_SET):
        cases.extend([({cell_type: [[0, 1, 2], [3, 2, 1, 0]]}, 4),
                      ({cell_type: np.arange(6).reshape(2, 3)}, None)])
    bad_rows = [[], [1.5, 2.5], [True, False], [[0, 1]], 3,
                np.array([1, 2], dtype=object), ['1', '2'], [1 + 2j],
                [-1, 0, 1], [0, 1, 6]]
    for row in bad_rows:
        cases.append(({polygon: [np.arange(3), row]}, 6))
    for arr in (np.arange(3), np.array(1), np.zeros((2, 2, 2), dtype=int),
                np.ones((2, 3), dtype=float), np.ones((2, 3), dtype=bool),
                np.array([[-1, 0, 1]]), np.array([[0, 1, 6]])):
        cases.append(({polygon: arr}, 6))
    # Validation precedence, invalid type, and unsupported polyhedral representation.
    cases.extend([
        ({polygon: [np.array([-1, 0]), np.array([1.5])]}, 6),
        ({polygon: [np.array([-1, 7])]}, 6),
        ({polygon: None}, None),
        ({pv.CellType.POLYHEDRON: [[0, 1, 2, 3]]}, 4),
        ({999: [[0, 1, 2]]}, None),
        ({}, None),
    ])
    for dtype in ('m8[D]', 'm8[ns]', 'M8[D]'):
        cases.extend([
            ({polygon: [np.array([0, 1, 2], dtype=dtype)]}, None),
            ({polygon: np.array([[0, 1, 2]], dtype=dtype)}, 6),
            ({polygon: [np.array([-1, 0, 2], dtype=dtype)]}, 6),
        ])
    readonly = np.arange(6).reshape(2, 3)
    readonly.flags.writeable = False
    cases.append(({polygon: readonly}, 6))
    return cases


def run(inputs):
    results = []
    warning_boundaries = []
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter('always')
        for cells, nr_points in inputs:
            try:
                value = target(cells, nr_points=nr_points)
            except Exception as exc:
                results.append(('exception', type(exc).__module__, type(exc).__qualname__, str(exc)))
            else:
                results.append(('return', value))
            warning_boundaries.append(len(seen))
    observed_warnings = [(w.category.__module__, w.category.__qualname__, str(w.message))
                         for w in seen]
    return results, inputs, observed_warnings, warning_boundaries



def normalize(out):
    """Lossless compact type-tagged encoding of values, errors, warnings and inputs.

    Array dtype and base64 bytes retain every bit; shape, strides and writeability
    retain layout semantics. Builtin type tags avoid repeating long field names.
    Object arrays recurse because their raw bytes contain process-local pointers.
    """
    def encode(value):
        cls = type(value)
        if cls is np.ndarray:
            name = 'ndarray'
        else:
            name = cls.__module__ + '.' + cls.__qualname__
        if isinstance(value, np.ndarray):
            data = (encode(value.tolist()) if value.dtype.hasobject else
                    base64.b64encode(value.tobytes()).decode('ascii'))
            return [name, value.dtype.str, list(value.shape), list(value.strides),
                    bool(value.flags.writeable), data]
        if isinstance(value, dict):
            return [name, [[encode(k), encode(v)] for k, v in value.items()]]
        if isinstance(value, (tuple, list)):
            if value and all(type(v) is np.ndarray and not v.dtype.hasobject for v in value):
                # Columnar encoding retains every row's metadata and bytes without
                # thousands of tiny base64 strings and nested JSON allocations.
                # The descriptor table is local to this sequence, never a cache
                # of values or inputs across calls.
                descriptors = []
                descriptor_ids = {}
                rows = []
                buffers = []
                for array in value:
                    descriptor = (array.dtype.str, array.shape, array.strides,
                                  bool(array.flags.writeable))
                    index = descriptor_ids.get(descriptor)
                    if index is None:
                        index = len(descriptors)
                        descriptor_ids[descriptor] = index
                        descriptors.append(descriptor)
                    rows.append(index)
                    buffers.append(array.tobytes())
                return [name, 'ndarray-sequence-v1', descriptors, rows,
                        base64.b64encode(b''.join(buffers)).decode('ascii')]
            return [name, [encode(v) for v in value]]
        if isinstance(value, complex):
            return [name, value.real, value.imag]
        if isinstance(value, np.generic):
            return [name, encode(value.item())]
        if isinstance(value, int):
            return [name, int(value)]
        return [name, value]
    serialized = json.dumps(encode(out), separators=(',', ':'), ensure_ascii=True).encode('ascii')
    # Lossless compression keeps full semantic evidence cheap to transfer to the parent.
    return {'encoding': 'base64-zlib-json-v2',
            'payload': base64.b64encode(zlib.compress(serialized, level=1)).decode('ascii')}
