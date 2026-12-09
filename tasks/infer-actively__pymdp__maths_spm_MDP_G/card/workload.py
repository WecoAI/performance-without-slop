"""Seeded mirror of TestControl.test_sample_action plus small semantic probes.

The four native scenarios retain their shapes, policy horizons, preferences,
parameter information gain and action selection. Input construction is untimed.
"""
import warnings
import numpy as np

TARGET_MODULES = ["pymdp.legacy.maths", "pymdp.legacy.control"]


def setup():
    global control, utils
    from pymdp.legacy import control, utils
    # Warm imports, NumPy dispatch and both target branches outside timing.
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    seed = int(seed) % (2**32)
    np.random.seed(seed)
    cases = []
    for num_obs, num_states, num_controls, horizon in (
        ([3], [3], [3], 1),
        ([3, 4], [3, 4], [3, 3], 1),
        ([3, 4], [3, 4], [3, 3], 3),
    ):
        qs = (utils.obj_array_uniform(num_states) if len(cases) == 0
              else utils.random_single_categorical(num_states))
        A = utils.random_A_matrix(num_obs, num_states)
        pA = utils.obj_array_ones([a.shape for a in A])
        B = utils.random_B_matrix(num_states, num_controls)
        pB = utils.obj_array_ones([b.shape for b in B])
        C = utils.obj_array_zeros(num_obs)
        C[0][0], C[0][1] = 1.0, -2.0
        if len(num_obs) > 1:
            C[1][3] = 3.0
        policies = control.construct_policies(num_states, num_controls, policy_len=horizon)
        cases.append((dict(qs=qs, A=A, B=B, C=C, policies=policies,
                           use_utility=True, use_states_info_gain=True,
                           use_param_info_gain=True, pA=pA, pB=pB, gamma=16.0),
                      num_controls, True))
    cases.append((dict(
        qs=utils.random_single_categorical([3]),
        A=utils.to_obj_array(np.eye(3)),
        B=utils.construct_controllable_B([3], [3]),
        C=utils.to_obj_array(np.array([1.2, 1.0, 0.55])),
        policies=[np.array([0, 0, 2]).reshape(-1, 1), np.array([1, 1, 1]).reshape(-1, 1)],
        use_utility=True, use_states_info_gain=False, use_param_info_gain=False,
        pA=None, pB=None, gamma=16.0), [3], False))

    # Supplement benchmark coverage: dense/object likelihoods, sparse beliefs,
    # threshold filtering, singletons, several factors, strided data and errors.
    probes = []
    for dtype in (np.float64, np.float32):
        for obs, states in (([4], [5]), ([2, 3, 2], [2, 3, 2]), ([1, 2], [1, 3])):
            A = utils.random_A_matrix(obs, states)
            x = utils.random_single_categorical(states)
            for m in range(len(A)):
                A[m] = A[m].astype(dtype)
            for f in range(len(x)):
                x[f] = x[f].astype(dtype)
            probes.append((A, [x, x]))
            if len(A) == 1:
                probes.append((A[0], [x]))
    A = np.eye(3)
    for x in (np.array([1., 0., 0.]), np.array([1.-2e-8, 1e-8, 1e-8]),
              np.array([0.2, 0.3, 0.5])[::-1], np.zeros(3)):
        probes.append((A, [x]))
    probes.append((np.eye(2), [np.array([0.2, 0.3, 0.5])]))
    probes.append((np.eye(3), [np.array(['a', 'b', 'c'])]))
    return seed, cases, probes


def _invoke(fn, *args, **kwargs):
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        try:
            value = ("return", fn(*args, **kwargs))
        except Exception as exc:
            value = ("raise", type(exc).__module__, type(exc).__qualname__, exc.args, str(exc))
    return value, [(type(w.message).__module__, type(w.message).__qualname__, str(w.message))
                   for w in recorded]


def run(inputs):
    seed, cases, probes = inputs
    np.random.seed(seed)
    outputs = []
    for kwargs, controls, stochastic in cases:
        result, messages = _invoke(control.update_posterior_policies, **kwargs)
        actions = []
        if result[0] == "return":
            q_pi, efe = result[1]
            actions.append(_invoke(control.sample_action, q_pi, kwargs["policies"], controls,
                                   action_selection="deterministic"))
            if stochastic:
                actions.append(_invoke(control.sample_action, q_pi, kwargs["policies"], controls,
                                       action_selection="stochastic", alpha=1.0))
        outputs.append((result, messages, actions))
    probe_outputs = [_invoke(control.calc_states_info_gain, A, xs) for A, xs in probes]
    # Include all returned intermediates, action order, RNG effects and input
    # post-state, so mutations and changed random consumption remain observable.
    return outputs, probe_outputs, np.random.get_state(), inputs


def normalize(out):
    """Lossless JSON description of values, scalar/container types and ordering."""
    typ = type(out).__module__ + "." + type(out).__qualname__
    if isinstance(out, np.ndarray):
        return {"type": typ, "dtype": out.dtype.str, "shape": list(out.shape),
                "values": [normalize(v) for v in out.ravel(order="C")]}
    if isinstance(out, np.generic):
        return {"type": typ, "dtype": out.dtype.str, "value": normalize(out.item())}
    if isinstance(out, dict):
        return {"type": typ, "items": [[normalize(k), normalize(v)] for k, v in out.items()]}
    if isinstance(out, (list, tuple)):
        return {"type": typ, "items": [normalize(v) for v in out]}
    if isinstance(out, float):
        # Hex preserves exact binary values, signed zero and non-finite values.
        return {"type": typ, "value": out.hex()}
    if out is None or isinstance(out, (str, bool, int)):
        return {"type": typ, "value": out}
    raise TypeError(f"Unsupported output type: {typ}")
