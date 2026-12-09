"""Workload for PINA-org/PINA::fast_grad.

Mirrors tests/test_operator.py::test_gradient (scalar_vector case weighted
most heavily; the other three parametrizations are included so that both the
scalar and vector branches of fast_grad are exercised). The production entry
point is pina.operator.grad, which validates and then calls fast_grad.
"""
import gc

import torch

TARGET_MODULES = ["pina._src.core.operator", "pina.operator"]

N_SCALAR_VECTOR = 120
N_OTHER = 10


def _scalar_scalar(x):
    return x**2


def _scalar_vector(x):
    u = x**2
    v = x**3 + x
    return torch.cat((u, v), dim=-1)


def _vector_scalar(x):
    return torch.prod(x**2, dim=-1, keepdim=True)


def _vector_vector(x):
    u = torch.prod(x**2, dim=-1, keepdim=True)
    v = torch.sum(x**2, dim=-1, keepdim=True)
    return torch.cat((u, v), dim=-1)


CASES = {
    "scalar_scalar": (_scalar_scalar, 1, ["x"]),
    "scalar_vector": (_scalar_vector, 1, ["x"]),
    "vector_scalar": (_vector_scalar, 2, ["x", "yy"]),
    "vector_vector": (_vector_vector, 2, ["x", "yy"]),
}


def setup():
    global LabelTensor, grad
    torch.set_num_threads(1)
    from pina import LabelTensor
    from pina.operator import grad

    run(make_inputs(0))
    # Move the large torch/pina import heap out of the collector's view so a
    # full collection triggered mid-sample does not dominate its timing.
    gc.collect()
    gc.freeze()


def make_inputs(seed, split="dev"):
    g = torch.Generator().manual_seed(seed if split == "dev" else seed + 100_000)
    names = ["scalar_vector"] * N_SCALAR_VECTOR
    for name in ("scalar_scalar", "vector_scalar", "vector_vector"):
        names += [name] * N_OTHER
    return [(name, torch.rand((20, CASES[name][1]), generator=g)) for name in names]


class _Raised(tuple):
    pass


def _try(fn):
    try:
        return fn()
    except Exception as e:
        # Keep only type and message: holding the exception would keep its
        # traceback frames (and their autograd graphs) alive in a cycle.
        return _Raised((type(e).__name__, str(e)))


def run(inputs):
    outs = []
    for name, x in inputs:
        func, _, in_labels = CASES[name]
        # Same construction as test_gradient: labelled leaf input, function
        # evaluated on it, output wrapped in a LabelTensor.
        input_ = LabelTensor(x.clone().requires_grad_(True), in_labels)
        output_ = func(input_)
        labels = [f"u{i}" for i in range(output_.shape[-1])]
        output_ = LabelTensor(output_, labels)
        res = [
            grad(output_=output_, input_=input_),
            grad(output_=output_, input_=input_, components=output_.labels[0]),
            grad(output_=output_, input_=input_, d=input_.labels[0]),
            _try(lambda: grad(output_=output_, input_=input_.tensor)),
            _try(lambda: grad(output_=output_.tensor, input_=input_)),
            _try(lambda: grad(output_=output_, input_=input_, d=["x", "y"])),
            _try(
                lambda: grad(
                    output_=output_, input_=input_, components=["a", "b", "c"]
                )
            ),
        ]
        outs.append((name, res))
    return outs


def _norm_one(r):
    if isinstance(r, _Raised):
        return {"exc": r[0], "msg": r[1]}
    d = {
        "type": type(r).__name__,
        "dtype": str(r.dtype),
        "shape": list(r.shape),
        "requires_grad": bool(r.requires_grad),
        "has_grad_fn": r.grad_fn is not None,
        "values": r.detach().tolist() if isinstance(r, torch.Tensor) else repr(r),
    }
    if hasattr(r, "full_labels"):
        d["labels"] = list(r.labels)
        d["full_labels"] = {
            str(k): {"dof": list(v["dof"]), "name": str(v["name"])}
            for k, v in r.full_labels.items()
        }
    return d


def normalize(out):
    return [[name, [_norm_one(r) for r in res]] for name, res in out]
