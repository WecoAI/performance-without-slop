"""Gram matrix allocation workload; native harness owns peak measurement."""
import hashlib
import numpy as np

TARGET_MODULES = ["GPy.util.linalg"]


def setup():
    global target
    from GPy.util.linalg import tdot_blas
    target = tdot_blas
    target(np.ones((3, 2)))


def make_inputs(seed, reps=1, split="dev"):
    rng = np.random.RandomState(seed % (2**32))
    cases = [(np.ascontiguousarray(rng.randn(3600, 8)), None)]
    for shape, dtype, layout in [((17, 8), 'float64', 'C'), ((9, 3), 'float64', 'F'),
                                  ((5, 7), 'float32', 'C'), ((4, 2), 'int64', 'C'),
                                  ((1, 6), 'float64', 'C'), ((0, 3), 'float64', 'C'),
                                  ((8, 0), 'float64', 'C')]:
        a = np.array(rng.randn(*shape), dtype=dtype, order=layout)
        cases.append((a, None))
    cases.append((rng.randn(12, 10)[::2, ::2], None))
    cases.append((rng.randn(7), None))
    for order in ('C', 'F'):
        cases.append((rng.randn(11, 4), np.full((11, 11), 3.5, order=order)))
    cases.append((rng.randn(6, 2), np.ones((5, 5))))
    cases.append((rng.randn(6, 2), np.ones((6, 6), dtype=np.float32)))
    return cases


def run(inputs):
    results = []
    for mat, out in inputs:
        try:
            result = target(mat, out=out)
            results.append((result, mat, out, None,
                            bool(out is not None and np.shares_memory(result, out)),
                            bool(np.shares_memory(result, mat))))
        except Exception as exc:
            results.append((None, mat, out, (type(exc).__module__, type(exc).__qualname__, str(exc)), False, False))
    return results


def _array(value):
    if value is None:
        return None
    a = np.asarray(value)
    return {'type': type(value).__module__ + '.' + type(value).__qualname__,
            'dtype': a.dtype.str, 'shape': list(a.shape),
            'c_contiguous': bool(a.flags.c_contiguous),
            'f_contiguous': bool(a.flags.f_contiguous),
            'writeable': bool(a.flags.writeable),
            'sha256': hashlib.sha256(a if a.flags.c_contiguous else a.tobytes(order='C')).hexdigest()}


def normalize(outputs):
    return [dict(result=_array(result), input=_array(mat), out=_array(out),
                 exception=exc, aliases_out=alias_out, aliases_input=alias_in)
            for result, mat, out, exc, alias_out, alias_in in outputs]


def evaluate_outputs(inputs, outputs, expected_outputs=None, **kwargs):
    """Peak bytes come from the harness's trusted peak_alloc_bytes collector.

    Output data alone cannot reveal transient allocations; the native memory
    scorer verifies normalize() against its oracle and supplies this scalar.
    """
    return float(outputs['peak_alloc_bytes'])
