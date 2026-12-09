"""n-additions via Möbius scalar multiplication, following test_gyrovector_math.

The first case mirrors [30-float64-negative-1]: 100x10 projected normal points,
scalar zero curvature, n=1, one mobius_add accumulation, mobius_scalar_mul and
a summed backward pass. Companion cases cover the same test's other curvature
fixtures (scalar/broadcast, negative/positive/zero), n in {1, 2}, mixed-sign
broadcast curvature, a broadcast scalar and dim=0.
"""
TARGET_MODULES = ["geoopt.manifolds.stereographic.math"]

# (dtype, curvature c (k = -c), broadcast c, n, broadcast r, dim)
SPECS = [
    ("float64", 0.0, False, 1, False, -1),     # benchmark case
    ("float64", 1.0, False, 1, False, -1),
    ("float64", "rand", False, 1, False, -1),
    ("float64", "rand", True, 1, False, -1),
    ("float64", "zeros", True, 1, False, -1),
    ("float64", "-rand", False, 1, False, -1),  # positive curvature
    ("float64", "-rand", True, 2, False, -1),
    ("float64", -1.0, False, 1, False, -1),     # unit positive curvature
    ("float64", "rand", False, 2, False, -1),
    ("float64", "rand", True, 1, True, -1),
    ("float64", "mixed", True, 1, False, -1),   # zero, negative and positive rows
    ("float64", "rand", False, 1, False, 0),
]
REPEAT = 4


def setup():
    global torch, Stereographic
    import gc
    import torch
    from geoopt.manifolds.stereographic import Stereographic
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    for i in range(10):
        run(make_inputs(30 + i))
    # Move warm-up objects out of the collected generations so cyclic GC
    # pauses stay small and comparable between trees.
    gc.collect()
    gc.freeze()


def _curvature(spec, broadcast, dtype, gen):
    shape = (100, 1) if broadcast else ()
    if spec == "mixed":
        c = 2 * torch.rand(shape, dtype=dtype, generator=gen) - 1
        c[::4] = 0.0
        return c
    if spec == "zeros":
        return torch.zeros(shape, dtype=dtype)
    if spec in ("rand", "-rand"):
        c = torch.rand(shape, dtype=dtype, generator=gen)
        return -c if spec == "-rand" else c
    return torch.full(shape, float(spec), dtype=dtype)


def make_inputs(seed):
    gen = torch.Generator().manual_seed(seed)
    cases = []
    for dname, cspec, cb, n, rb, dim in SPECS:
        dtype = getattr(torch, dname)
        c = _curvature(cspec, cb, dtype, gen)
        manifold = Stereographic(k=-c, learnable=True)
        radius = manifold.radius
        a = torch.empty(100, 10, dtype=dtype).normal_(-1, 1, generator=gen)
        a /= a.norm(dim=-1, keepdim=True)
        a *= torch.where(torch.isfinite(radius), radius, torch.ones((), dtype=dtype)).clamp_max_(100)
        a *= torch.rand(a.shape, dtype=dtype, generator=gen)
        a = manifold.projx(a).detach()
        if dim == 0:
            a = a.T.contiguous()
            if cb:
                manifold = Stereographic(k=(-c).T.contiguous(), learnable=True)
        if rb:
            r = float(n) + 0.5 * torch.rand(100, 1, dtype=dtype, generator=gen)
        else:
            r = torch.as_tensor(n, dtype=dtype)
        cases.append((manifold, a.requires_grad_(True), r.requires_grad_(True), dim))
    return cases


def run(inputs):
    return [_run_once(inputs) for _ in range(REPEAT)]


def _run_once(inputs):
    results = []
    for manifold, a, r, dim in inputs:
        a.grad = r.grad = manifold.k.grad = None
        try:
            n = int(r.max().item())
            y = torch.zeros_like(a)
            for _ in range(n):
                y = manifold.mobius_add(a, y, dim=dim)
            ny = manifold.mobius_scalar_mul(r, a, dim=dim)
            ny.sum().backward()
            results.append(("ok", _snap(y), _snap(ny), _snap(a.grad), _snap(r.grad),
                            _snap(manifold.k.grad)))
        except Exception as exc:
            results.append(("exception", type(exc).__module__, type(exc).__qualname__, str(exc)))
    return results


def _snap(t):
    # Capture all metadata in the timed region, release the autograd graph.
    if t is None:
        return None
    return (type(t).__module__ + "." + type(t).__qualname__, str(t.dtype), str(t.device),
            str(t.layout), list(t.shape), t.requires_grad, t.detach())


def _identical(a, b):
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_identical(x, y) for x, y in zip(a, b))
    if isinstance(a, torch.Tensor) or isinstance(b, torch.Tensor):
        return (isinstance(a, torch.Tensor) and isinstance(b, torch.Tensor)
                and a.dtype == b.dtype and a.shape == b.shape and bool(torch.equal(a, b)))
    return type(a) is type(b) and a == b


def _data(out):
    if isinstance(out, (list, tuple)):
        return [_data(x) for x in out]
    if isinstance(out, torch.Tensor):
        return out.tolist()
    return out


def normalize(out):
    # A repeat bit-identical to the first one (same types, metadata and values,
    # NaN never compares equal) is recorded by reference; anything else is
    # serialized in full.
    first = out[0]
    return [_data(first)] + [
        "identical_to_repeat_0" if _identical(rep, first) else _data(rep) for rep in out[1:]
    ]
