"""Dense Laplace Newton-step statistics, matching the 1000-observation intake."""
import numpy as np

TARGET_MODULES = ['GPy.inference.latent_function_inference.laplace']

def setup():
    global Laplace
    from GPy.inference.latent_function_inference.laplace import Laplace

def make_inputs(seed, reps=1, split='dev'):
    rng = np.random.RandomState(seed % (2**32))
    cases = []
    for n, concave in [(1000, True), (17, False), (9, True)]:
        factors = rng.randn(n, min(n, 16))
        K = factors.dot(factors.T)
        K.flat[::n+1] += 1.0
        W = rng.rand(n, 1) + 0.2
        if not concave:
            W[::3] = -0.5
        if n == 9:
            W[0] = 0.0
            K = np.asfortranarray(K)
        cases.append((K, W, concave))
    cases.append((np.eye(2), np.array([[float('nan')], [1.0]]), True))
    return cases

def run(inputs):
    solver = Laplace()
    results = []
    for K, W, concave in inputs:
        try:
            out = solver._compute_B_statistics(K, W, concave)
        except Exception as exc:
            out = {'exception': type(exc).__module__ + '.' + type(exc).__qualname__, 'message': str(exc)}
        results.append((out, K, W))
    return results

def normalize(out):
    if isinstance(out, np.ndarray):
        return {'type': type(out).__module__ + '.' + type(out).__qualname__, 'dtype': str(out.dtype), 'shape': list(out.shape), 'values': out.tolist()}
    if isinstance(out, np.generic):
        return {'type': type(out).__module__ + '.' + type(out).__qualname__, 'value': normalize(out.item())}
    if isinstance(out, float) and not np.isfinite(out):
        return {'nonfinite': str(out)}
    if isinstance(out, (list, tuple)):
        return {'type': type(out).__name__, 'items': [normalize(x) for x in out]}
    if isinstance(out, dict):
        return {k: normalize(v) for k, v in out.items()}
    return out

def evaluate_outputs(expected, got, inputs=None, seed=0, split='dev'):
    """Resource metric is measured by the shared child's tracemalloc boundary.

    The parent uses peak_alloc_bytes directly and compares normalized semantics;
    a custom output-derived scorer cannot reconstruct an allocation peak.
    """
    raise RuntimeError('Use the shared peak_alloc_bytes resource scorer')
