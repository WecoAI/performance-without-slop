"""Mirror TimeEndToEndWorkflowNetlist['mzi_fiber_array'] with small semantic guards.

Construction and warmup are outside timing. The benchmark has no random input:
seeds intentionally select the same fixed routed MZI, as in the upstream ASV case.
"""
TARGET_MODULES = ["gdsfactory.serialization"]


def setup():
    global component, clean_value_json, np, fixed_probes
    import numpy as np
    from gdsfactory.serialization import clean_value_json
    from benchmarks.bench_end_to_end_workflows import TimeEndToEndWorkflowNetlist
    benchmark = TimeEndToEndWorkflowNetlist()
    benchmark.setup("mzi_fiber_array")
    component = benchmark.component
    fixed_probes = _make_probes()
    run(make_inputs(0))


class SpecInt(int):
    def get_component_spec(self):
        return {"component": "straight"}


class DictString(str):
    def to_dict(self):
        return {"text": "custom", "value": 1.2345}


def _make_probes():
    from functools import partial
    from pathlib import Path
    from gdsfactory.gpdk import LAYER
    import kfactory as kf
    probes = [
        (value, {}) for value in (
            None, False, True, 0, -1, 2**100, "", "ascii", "λ光", "\ud800",
            -0.0, 1.0, 1.2345, -1.2345, float("inf"), float("nan"),
            np.int64(4), np.float64(2.3456), np.float32(2.3456), 1 + 2j,
            np.array([1.2345, -2.3456]), [1, 2],
            ("one", None), SpecInt(2), DictString("custom"),
            Path("/tmp/test.gds"), LAYER.WG, kf.kdb.LayerInfo(1, 0), abs,
        )
    ]
    probes.extend([
        (1.23456, {"serialization_max_digits": 5}),
        (abs, {"include_module": False}),
        (abs, {"serialize_function_as_dict": False}),
        (partial(pow, 2), {"include_module": False}),
        (partial(pow, 2), {"serialize_function_as_dict": False}),
    ])
    return probes


def make_inputs(seed):
    # Keep inputs deepcopyable for the standard duplicate-work control. Layout
    # handles and KeysView objects stay in setup/run, outside the input payload.
    import random
    r = random.Random(seed)
    return {"z": [r.uniform(-100, 100), None, True], "a": (1, "test")}


def _netlist(component):
    try:
        return ("return", component.get_netlist(
            recursive=True,
            on_multi_connect="ignore",
            on_dangling_port="ignore",
        ))
    except Exception as exc:
        return ("raise", type(exc).__module__, type(exc).__qualname__, str(exc), exc.args)


def run(inputs):
    probes = fixed_probes + [
        (inputs, {}), (inputs, {"serialization_max_digits": 1}), (inputs.keys(), {})
    ]
    netlist = _netlist(component)
    results = []
    for value, kwargs in probes:
        try:
            results.append(("return", clean_value_json(value, **kwargs)))
        except Exception as exc:
            results.append(("raise", type(exc).__module__, type(exc).__qualname__, str(exc), exc.args))
    return netlist, results


def normalize(out):
    """Lossless JSON encoding of netlist values, concrete types and iteration order."""
    t = type(out)
    tag = t.__module__ + "." + t.__qualname__
    if out is None or t in (bool, int, str):
        return [tag, out]
    if isinstance(out, np.generic):
        return [tag, normalize(out.item())]
    if t is float:
        return [tag, out.hex()]
    if isinstance(out, dict):
        return [tag, [[normalize(k), normalize(v)] for k, v in out.items()]]
    if isinstance(out, (tuple, list)):
        return [tag, [normalize(v) for v in out]]
    raise TypeError(f"Unexpected netlist result type: {tag}")
