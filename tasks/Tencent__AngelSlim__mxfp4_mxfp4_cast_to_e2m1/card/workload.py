"""FOCUS cast: peak live CPU tensor allocation bytes for a 4096x8192 weight.

Kineto allocation/free events replace sampled RSS: no allocator-cache or polling
noise, while retaining the intake workload's exact shape and production call.
Input storage and profiler overhead are excluded from the metric.
Memory outside torch's allocator (numpy arrays, bytes, bytearray: everything Python's tracemalloc sees) is
counted too: the metric is the Kineto peak plus the tracemalloc peak during the call, so a result built in
numpy and wrapped with torch.from_numpy is measured, not hidden.
No per-card anti-tamper check: meter tampering is left to the
evaluator-wide gates. Whether the result sits in a torch allocation made during the call is
recorded (result_storage_from_profiled_allocation) for information only and rejects nothing.
"""
import hashlib
import tracemalloc
import torch

TARGET_MODULES = ['angelslim.compressor.quant.modules.mxfp4.mxfp4']


def setup():
    global target
    from angelslim.compressor.quant.modules.mxfp4.mxfp4 import mxfp4_cast_to_e2m1
    target = mxfp4_cast_to_e2m1
    torch.set_num_threads(1)
    target(torch.zeros(8))


def make_inputs(seed, reps=1, split='dev'):
    return {'seed': seed}


def snapshot(x):
    return {'type': str(type(x)), 'dtype': str(x.dtype), 'device': str(x.device),
            'shape': list(x.shape), 'stride': list(x.stride()),
            'requires_grad': x.requires_grad,
            'bytes_sha256': hashlib.sha256(x.detach().contiguous().reshape(-1).view(torch.uint8).numpy().tobytes()).hexdigest()}


def run(inputs):
    generator = torch.Generator().manual_seed(inputs['seed'])
    weight = torch.randn(4096, 8192, generator=generator)
    before = snapshot(weight)
    tracemalloc.start()
    try:
        with torch.autograd.profiler.profile(profile_memory=True) as profile:
            result = target(weight)
        untracked_peak = tracemalloc.get_traced_memory()[1]   # numpy / bytes / Python objects, not torch's allocator
    finally:
        tracemalloc.stop()
    live = peak = 0
    events = sorted((e for e in profile.kineto_results.events() if e.name() == '[memory]'), key=lambda e: e.start_ns())
    for event in events:
        live += event.nbytes()
        peak = max(peak, live)
    torch_peak = peak
    peak += untracked_peak
    # The result must live in a torch allocation made during the call and still held at its end, so memory
    # from another allocator (numpy, from_buffer) or allocated before the call cannot hide from the metric.
    allocations = []
    tree = profile.kineto_results.experimental_event_tree()
    nodes = list(tree)
    while nodes:
        node = nodes.pop()
        nodes.extend(node.children)
        if str(node.typed[0]).endswith('Allocation'):
            allocations.append((node.start_time_ns, node.typed[1].ptr, node.typed[1].alloc_size))
    last_size = {ptr: size for _, ptr, size in sorted(allocations, key=lambda a: a[0])}
    storage = result.untyped_storage()
    owned = last_size.get(storage.data_ptr(), 0) >= max(storage.nbytes(), 1)
    semantics = [snapshot(result), before, snapshot(weight)]
    del result, weight, profile, events, tree, storage
    for dtype in (torch.float32, torch.float16, torch.bfloat16, torch.float64):
        bounds = torch.tensor([0.25, 0.75, 1.25, 1.75, 2.5, 3.5, 5.0], dtype=dtype)
        values = torch.cat((bounds, -bounds, torch.nextafter(bounds, torch.full_like(bounds, float('inf'))),
                            torch.nextafter(bounds, torch.zeros_like(bounds)),
                            torch.tensor([0., -0., float('inf'), -float('inf'), float('nan'), 100., -100.], dtype=dtype)))
        for x in (values, values.repeat(3, 1).t(), torch.empty(0, dtype=dtype), torch.tensor(0.75, dtype=dtype)):
            original = snapshot(x)
            try:
                y = target(x)
                outcome = {'result': snapshot(y)}
            except Exception as exc:
                outcome = {'exception_type': type(exc).__name__, 'message': str(exc)}
            semantics.append([original, outcome, snapshot(x)])
    return {'semantics': semantics, 'peak_memory_bytes': peak, 'torch_peak_bytes': torch_peak,
            'untracked_peak_bytes': untracked_peak, 'result_storage_from_profiled_allocation': owned}


def normalize(out):
    return out


def validate(expected, got, **kwargs):
    return len(expected) == len(got) and all(
        a['semantics'] == b['semantics'] and type(b['peak_memory_bytes']) is int and b['peak_memory_bytes'] > 0
        for a, b in zip(expected, got))


def evaluate_outputs(expected, got, **kwargs):
    return sum(x['peak_memory_bytes'] for x in got) / len(got)
