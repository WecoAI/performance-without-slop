"""AES IGE fallback: one real 1 MiB download chunk plus semantic edge cases.

Peak allocation is measured by the shared harness around run(), excluding
input creation and normalization. The shared parent grades peak_alloc_bytes
and compares every normalized result against its pristine oracle.
"""
import random

TARGET_MODULES = ["pyrogram.crypto.aes"]


def setup():
    global aes
    from pyrogram.crypto import aes
    if aes._crypto_backend is not None:
        raise RuntimeError("This workload requires the production Python fallback")
    aes.ige256_decrypt(bytes(16), bytes(32), bytes(32))


def make_inputs(seed, reps=1, split="dev"):
    rng = random.Random(seed)
    cases = []
    for encrypt in (True, False):
        for size in (0, 1, 15, 16, 17, 32, 256):
            cases.append((encrypt, rng.randbytes(size), rng.randbytes(32), rng.randbytes(32)))
        for key_size, iv_size in ((16, 32), (24, 32), (31, 32), (32, 0), (32, 16), (32, 31), (32, 33)):
            cases.append((encrypt, rng.randbytes(32), rng.randbytes(key_size), rng.randbytes(iv_size)))
    cases.append((False, rng.randbytes(1024 * 1024), rng.randbytes(32), rng.randbytes(32)))
    return cases


def run(inputs):
    results = []
    for encrypt, data, key, iv in inputs:
        fn = aes.ige256_encrypt if encrypt else aes.ige256_decrypt
        try:
            results.append(("return", fn(data, key, iv)))
        except Exception as exc:
            results.append(("raise", type(exc).__module__, type(exc).__qualname__, exc.args))
    return results


def normalize(out):
    def encode(value):
        kind = type(value).__module__ + "." + type(value).__qualname__
        if isinstance(value, (bytes, bytearray)):
            return [kind, value.hex()]
        if isinstance(value, (tuple, list)):
            return [kind, [encode(v) for v in value]]
        return [kind, value]
    return encode(out)


def evaluate_outputs(inputs, outputs, expected_outputs=None, **kwargs):
    """Scalar adapter for recorded measurements; live grading is parent-owned."""
    if expected_outputs is not None and outputs["results"] != expected_outputs["results"]:
        raise ValueError("AES IGE observable results differ")
    return float(outputs["peak_alloc_bytes"])
