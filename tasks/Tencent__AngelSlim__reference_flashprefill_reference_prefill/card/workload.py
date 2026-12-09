"""FlashPrefill dispatcher policy and realistic CPU reference-prefill workload.

Policy mirrors test_flashprefill_dense_path_without_flash_attn_takes_policy.
The 2k prefill reflects the intake's model-sized shape; extra cases exercise
partial blocks, noncontiguous tensors, batches, dtypes and sparse peaked keys.
Input creation, imports and lossless serialization are outside timing.
"""
import base64
import warnings

TARGET_MODULES = ["angelslim.compressor.sparsity.algorithms.flashprefill.reference"]


def setup():
    global torch, fp, kc
    import torch
    import angelslim.compressor.sparsity.algorithms.flashprefill.prefill as fp
    from angelslim.compressor.sparsity import _kernel_check as kc
    torch.set_num_threads(1)
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    g = torch.Generator().manual_seed(seed + (100000 if split == "test" else 0))
    cases = []
    specs = [
        (1, 2, 8, 64, torch.bfloat16, 0.0, 128, 4, 4, 1, False),
        (1, 8, 2048, 128, torch.bfloat16, 0.5, 128, 128, 256, 2, False),
        (2, 2, 257, 64, torch.float32, 0.6, 64, 64, 64, 0, True),
        (1, 2, 129, 256, torch.bfloat16, 0.8, 128, 128, 128, 0, True),
        (1, 1, 65, 32, torch.float64, 0.0, 32, 0, 0, 0, False),
    ]
    for b, h, length, d, dtype, alpha, bs, sink, window, last, peaked in specs:
        tensors = [torch.randn(b, h, length, d, generator=g, dtype=dtype) for _ in range(3)]
        if peaked:
            u = torch.randn(1, h, 1, d, generator=g, dtype=dtype)
            tensors[0] = u * 2 + tensors[0] * 0.3
            tensors[1] *= 0.3
            tensors[1][:, :, :bs] = u * 3
            tensors = [t.transpose(-1, -2).contiguous().transpose(-1, -2) for t in tensors]
        kw = dict(alpha=alpha, block_size=bs, sink=sink, window=window,
                  last_n_block_full=last, head_dim=d, allow_pseudo_sparse=True)
        cases.append((tensors, kw))
    return cases


def run(inputs):
    results = []
    orig_kernels, orig_avail = fp.kernels_available, kc.kernel_available
    try:
        for i, (tensors, kw) in enumerate(inputs):
            # First case is the native policy test. Others model absent sparse
            # kernels, the supported reference path on CPU and head_dim=256.
            fp.kernels_available = (lambda head_dim=None: True) if i == 0 else (lambda head_dim=None: False)
            kc.kernel_available = lambda name: False if name == "flash_attn" else orig_avail(name)
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                try:
                    out = fp.flashprefill_prefill(*tensors, **kw)
                    result = ("return", out)
                except Exception as exc:
                    result = ("raise", type(exc).__module__, type(exc).__qualname__, str(exc))
            results.append((result, [(w.category.__module__, w.category.__qualname__, str(w.message)) for w in caught]))
            if i == 0:
                try:
                    out = fp.flashprefill_prefill(*tensors, **dict(kw, allow_pseudo_sparse=False))
                    results.append(("unexpected_return", out))
                except Exception as exc:
                    results.append(("raise", type(exc).__module__, type(exc).__qualname__, str(exc)))
    finally:
        fp.kernels_available, kc.kernel_available = orig_kernels, orig_avail
    return results


def normalize(out):
    if isinstance(out, torch.Tensor):
        return {"type": type(out).__module__ + "." + type(out).__qualname__,
                "dtype": str(out.dtype), "shape": list(out.shape),
                "device": str(out.device), "requires_grad": out.requires_grad,
                "values": base64.b64encode(out.detach().contiguous().view(torch.uint8).numpy().tobytes()).decode("ascii")}
    if isinstance(out, (list, tuple)):
        return {"type": type(out).__name__, "items": [normalize(x) for x in out]}
    return out
