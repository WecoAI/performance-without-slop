"""Repository normalizer regression benchmark, including full posterior draws."""
import numpy as np

TARGET_MODULES = ['GPy.likelihoods.gaussian']

def setup():
    global GPy, model, x_new, y_new
    import GPy
    np.random.seed(0)
    x = np.random.uniform(0, 10, (30, 1))
    y = 50 + 10 * np.sin(x) + np.random.randn(30, 1)
    x_new = np.linspace(0, 10, 4)[:, None]
    y_new = 50 + 10 * np.sin(x_new)
    model = GPy.models.GPRegression(x, y, normalizer=True)
    model.optimize()

def make_inputs(seed, split='dev'):
    return seed

def run(inputs):
    np.random.seed(inputs % (2 ** 32))
    mu, var = model.predict(x_new)
    samples = model.posterior_samples(x_new, size=40000)
    density = model.log_predictive_density(x_new, y_new)
    sampled_density = model.log_predictive_density_sampling(x_new, y_new, num_samples=20000)
    # Small semantic cases supplement the real caller: shapes, layout, dtype,
    # empty arrays, link transformations, and RNG consumption.
    cases = []
    for link in (GPy.likelihoods.link_functions.Identity(), GPy.likelihoods.link_functions.Log()):
        likelihood = GPy.likelihoods.Gaussian(gp_link=link, variance=0.7)
        for gp in (np.array(1.0), np.empty((0, 2)), np.arange(12.).reshape(3, 4).T,
                   np.arange(12, dtype=np.float32).reshape(2, 2, 3), np.array([-1, 0, 2])):
            before = gp.copy()
            try:
                result = ('return', likelihood.samples(gp))
            except Exception as exc:
                result = ('exception', type(exc).__module__, type(exc).__qualname__, str(exc))
            cases.append((result, gp, before))
    return (mu, var, samples, density, sampled_density, cases, np.random.get_state())

def normalize(out):
    if isinstance(out, np.ndarray):
        return {'type': type(out).__module__ + '.' + type(out).__qualname__,
                'dtype': str(out.dtype), 'shape': list(out.shape), 'bytes_c_order': out.tobytes(order='C').hex()}
    if isinstance(out, (tuple, list)):
        return {'type': type(out).__name__, 'items': [normalize(v) for v in out]}
    if isinstance(out, np.generic):
        return {'type': str(type(out)), 'value': out.item()}
    return out
