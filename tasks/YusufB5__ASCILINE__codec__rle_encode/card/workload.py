"""Seeded version of test_codec_fastpath.test_all_tags_emitted_across_content.

Four benchmark replicas dominate the workload. Small additional sequences check
pixel mode, singleton/empty frames, uint16 run splitting, and keyframe boundaries.
Only encode_frame is called; input generation and normalization are untimed.
"""
import numpy as np

TARGET_MODULES = ["codec"]


def setup():
    global target
    from codec import encode_frame as target
    run(make_inputs(3))


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    sequences = []
    for _ in range(4):
        frames = []
        base = rng.integers(0, 256, (24, 24, 4), dtype=np.uint8)
        for i in range(1, 6):
            frame = base.copy()
            frame[2:5, 2:5] = rng.integers(0, 256, (3, 3, 4), dtype=np.uint8)
            frames.append((i, frame))
            base = frame
        sequences.append((3, 0, frames))
        x = np.linspace(0, 1, 24, dtype=np.float32)
        grad = np.stack([np.outer(x, x)] * 4, axis=2)
        sequences.append((3, 0, [(100 + i, np.clip(grad * (128 + 10*i), 0, 255).astype(np.uint8).copy()) for i in range(1, 6)]))
        sequences.append((3, 0, [(200 + i, rng.integers(0, 256, (24, 24, 4), dtype=np.uint8)) for i in range(1, 4)]))
        flat = np.zeros((32, 32, 4), dtype=np.uint8)
        flat[:, :16] = (65, 10, 20, 30)
        # Each flat frame is independently encoded as in the repository test.
        for i in range(1, 4):
            sequences.append((3, 0, [(300 + i, flat.copy())]))
    for channels in (3, 4):
        frame = rng.integers(0, 256, (9, 13, channels), dtype=np.uint8)
        changed = frame.copy()
        changed[1, 1] ^= np.uint8(7)
        sequences.append((1, 8, [(47, frame), (48, changed), (49, changed.copy())]))
        sequences.append((9, 0, [(1, rng.integers(0, 256, (1, 1, channels), dtype=np.uint8))]))
        # Mix adjacent uint16-limit runs and a short trailing run; vary values.
        lengths = (65535, 65536, 2)
        colors = rng.integers(0, 256, (3, channels), dtype=np.uint8)
        long_frame = np.repeat(colors, lengths, axis=0).reshape(1, sum(lengths), channels)
        sequences.append((3, 0, [(1, long_frame)]))
    sequences.append((3, 0, [(1, np.zeros((0, 1, 4), dtype=np.uint8))]))
    return sequences


def run(inputs):
    results = []
    for level, tolerance, frames in inputs:
        prev = None
        sequence = []
        for index, frame in frames:
            try:
                out = target(frame, prev, index, level=level, tolerance=tolerance)
            except Exception as exc:
                sequence.append(exc)
                prev = None
            else:
                sequence.append(out)
                prev = out[1]
        results.append(sequence)
    return results, inputs


def normalize(out):
    """Lossless typed serialization, including arrays, input mutation and errors."""
    cls = type(out)
    name = cls.__module__ + "." + cls.__qualname__
    if isinstance(out, np.ndarray):
        return [name, out.dtype.str, list(out.shape), list(out.strides), bool(out.flags.writeable), out.tobytes().hex()]
    if isinstance(out, bytes):
        return [name, out.hex()]
    if isinstance(out, (tuple, list)):
        return [name, [normalize(item) for item in out]]
    if isinstance(out, Exception):
        return [name, str(out), normalize(out.args)]
    if out is None or isinstance(out, (str, int, float, bool)):
        return [name, out]
    raise TypeError("Unhandled result type: " + name)
