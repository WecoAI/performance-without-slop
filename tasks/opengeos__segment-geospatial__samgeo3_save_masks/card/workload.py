"""Seeded save_masks workload, based on tests/test_samgeo3.py.

The dominant case is one 1024x1024 SAM3 tile with 96 compact, overlapping
object masks (bool tensor of shape (N, 1, H, W), tensor scores), saved with a
score map and again as a size-filtered binary mask. The repository's 300
two-row boolean masks, with uint8/int8 promotion and float32 rejection, and
the other edge cases are kept as small correctness cases. Model inference is deliberately
outside this postprocessing benchmark. The image writer is recorded, as in
native tests, so disk latency cannot obscure mask processing.
"""
import contextlib
import gc
import io
import hashlib
import json

TARGET_MODULES = ["samgeo.samgeo3"]


def setup():
    global np, torch, SamGeo3, writes
    import numpy as np
    import torch
    from samgeo.samgeo3 import SamGeo3
    from samgeo import common

    torch.set_num_threads(1)
    writes = []

    def record_image(array, output, source, **kwargs):
        writes.append((array.copy(), output, source, kwargs))

    common.array_to_image = record_image
    run(make_inputs(0))
    # Long-lived import/setup objects are exempt from cyclic GC scans so
    # collector pauses do not dominate sample-to-sample variation.
    gc.collect()
    gc.freeze()


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    cases = []

    def add(masks, scores, calls, height=2, width=300):
        cases.append((dict(image_height=height, image_width=width,
                           source=None, masks=masks, scores=scores,
                           objects=None, mask_scores=None), calls))

    # Dominant timed case: one SAM3 tile (1024x1024, the default tile_size)
    # with 96 compact, partly overlapping object masks, stored as the Meta
    # backend returns them (a bool tensor of shape (N, 1, H, W) and a float
    # tensor of scores). Each blob is the union of two nearby ellipses with
    # 6-56 pixel radii (every 16th object 80-200, e.g. a field or a pond).
    size, count = 1024, 96
    tile = torch.zeros((count, 1, size, size), dtype=torch.bool)
    view = tile.numpy()
    for k in range(count):
        low, high = (80, 201) if k % 16 == 0 else (6, 57)
        cy, cx = rng.integers(0, size, size=2)
        for _ in range(2):
            ry, rx = rng.integers(low, high, size=2)
            y0, y1 = max(cy - ry, 0), min(cy + ry + 1, size)
            x0, x1 = max(cx - rx, 0), min(cx + rx + 1, size)
            yy, xx = np.ogrid[y0 - cy:y1 - cy, x0 - cx:x1 - cx]
            view[k, 0, y0:y1, x0:x1] |= (yy / ry) ** 2 + (xx / rx) ** 2 <= 1
            cy = min(max(cy + rng.integers(-ry, ry + 1), 0), size - 1)
            cx = min(max(cx + rng.integers(-rx, rx + 1), 0), size - 1)
    add(tile, torch.from_numpy(rng.random(count).astype(np.float32)),
        [dict(output="masks.tif", save_scores="scores.tif"),
         dict(output="binary.tif", unique=False, min_size=400)],
        height=size, width=size)

    # Small correctness cases below. The named regression test keeps all
    # three sequential calls.
    masks = []
    for i in range(300):
        m = np.zeros((2, 300), dtype=bool)
        m[:, i] = True
        masks.append(m)
    calls = [dict(dtype=dtype) for dtype in ("uint8", "int8", "float32")]
    add(masks, [i / 300 for i in range(300)], calls)
    permutation = rng.permutation(300)
    add([masks[int(i)].copy() for i in permutation],
        rng.random(300).tolist(), calls)

    # Integer boundaries and no-promotion output types.
    for n, dtype in ((127, "int8"), (128, "int8"), (255, "uint8"),
                     (256, "uint8"), (17, "uint16"), (18, "int32")):
        add([m.copy() for m in masks[:n]], rng.random(n).astype(np.float32),
            [dict(dtype=dtype)])

    # Overlapping logits and masks, shape normalization, filtering, and scores.
    for representation in ("bool", "logits", "tensor", "stacked", "strided"):
        raw = rng.integers(-2, 3, size=(12, 8, 9)).astype(np.float32)
        raw[0] = 0
        raw[1] = 1
        if representation == "bool":
            group = list(raw > 0)
        elif representation == "tensor":
            group = [torch.from_numpy(m[None].copy()) for m in raw]
        elif representation == "stacked":
            group = [np.stack([m, -m]) for m in raw]
        elif representation == "strided":
            group = [m[:, ::-1] for m in raw]
        else:
            group = list(raw)
        scores = [np.float32(0.75), None, "bad", "0.25"] + rng.random(6).tolist()
        add(group, scores,
            [dict(min_size=5, max_size=50, output="masks.tif",
                  save_scores="scores.tif", compress="lzw"),
             dict(unique=False, dtype="uint16"),
             dict(min_size=100), dict(max_size=0)], height=8, width=9)
    add([m.copy() for m in masks[:4]], None,
        [dict(), dict(unique=False), dict(save_scores="scores.tif")])
    add([], [], [dict()])
    add(None, None, [dict()])
    add([m.copy() for m in masks[:3]], {0: 0.3, 2: 0.8}, [dict()])
    # Squeezing singleton image axes can affect indexing and exceptions.
    # Keep these observable when specializing already-two-dimensional arrays.
    for height, width in ((1, 9), (9, 1), (1, 1)):
        add([rng.random((height, width)) > 0.5], [np.float32(0.75)],
            [dict(), dict(unique=False)], height=height, width=width)
    return cases


def run(inputs):
    results = []
    for state, calls in inputs:
        model = SamGeo3.__new__(SamGeo3)
        model.__dict__.update(state)
        for kwargs in calls:
            writes.clear()
            stream = io.StringIO()
            result = None
            error = None
            with contextlib.redirect_stdout(stream):
                try:
                    result = model.save_masks(**kwargs)
                except Exception as exc:
                    error = (type(exc).__module__, type(exc).__qualname__, str(exc))
            results.append((result, error, stream.getvalue(),
                            dict(model.__dict__), list(writes)))
    return results


def normalize(out):
    """Preserve exact array values/dtypes/shapes, scalar types, dict order,
    returned values, exception types/messages, prints, writer calls, and state.
    """
    # Exact bytes are compared through BLAKE2b digests together with dtype,
    # shape and type. References avoid rehashing the same input arrays.
    seen = {}

    def digest(array):
        return hashlib.blake2b(array.tobytes(), digest_size=16).hexdigest()

    def encode(value):
        if isinstance(value, (np.ndarray, torch.Tensor, dict, list, tuple)):
            identity = id(value)
            if identity in seen:
                return ["reference", seen[identity]]
            seen[identity] = len(seen)
        kind = type(value).__module__ + "." + type(value).__qualname__
        if isinstance(value, np.ndarray):
            return [kind, value.dtype.str, list(value.shape), digest(value)]
        if isinstance(value, torch.Tensor):
            return [kind, str(value.dtype), list(value.shape),
                    str(value.device), digest(value.numpy())]
        if isinstance(value, np.generic):
            return [kind, value.dtype.str, digest(value)]
        if isinstance(value, dict):
            return [kind, [[encode(k), encode(v)] for k, v in value.items()]]
        if isinstance(value, (list, tuple)):
            return [kind, [encode(v) for v in value]]
        if isinstance(value, float):
            return [kind, value.hex()]
        if value is None or isinstance(value, (bool, int, str)):
            return [kind, value]
        raise TypeError(f"Unhandled observable type: {kind}")
    # One digest per save_masks call keeps IPC small; encoding order and
    # container references are deterministic, so equal digests mean equal data.
    calls = []
    for item in out:
        text = json.dumps(encode(item), ensure_ascii=True, separators=(",", ":"))
        calls.append(hashlib.blake2b(text.encode("ascii"), digest_size=16).hexdigest())
    return calls
