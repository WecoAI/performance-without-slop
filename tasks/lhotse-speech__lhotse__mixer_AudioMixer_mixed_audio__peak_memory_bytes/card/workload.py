"""Minute-long array-recording augmentation plus mixer semantic coverage.

Peak live allocation bytes are measured by the shared harness, with inputs
already constructed. NumPy exposes its data allocations to tracemalloc.
"""
import hashlib

TARGET_MODULES = ["lhotse.audio.mixer"]


def setup():
    global np, AudioMixer
    import numpy as np
    from lhotse.audio.mixer import AudioMixer
    # Warm NumPy dispatch and exception formatting before allocation measurement.
    run(make_inputs(0))


def make_inputs(seed, reps=8, split="dev"):
    rng = np.random.default_rng(seed)
    cases = []
    for channels, added, dtype, offset, stride in [
        (1, 1, "float32", 0, False),
        (2, 1, "float32", 0.5, False),
        (1, 4, "float32", 0.25, False),
        (4, 4, "float64", 0.125, True),
        (3, 1, "float64", 2.0, True),
        (2, 1, "int16", 0, False),
    ]:
        base = rng.integers(-10, 10, (channels, 128)).astype(dtype)
        other = rng.integers(-10, 10, (added, 96)).astype(dtype)
        if stride:
            base, other = base[:, ::2], other[:, ::2]
        mixer = AudioMixer(base, sampling_rate=128, base_offset=0.125)
        mixer.add_to_mix(other, offset=offset)
        mixer.add_to_mix(np.empty((1, 0), dtype=dtype))
        cases.append((mixer, True))
    base = rng.standard_normal((8, 16000 * 60)).astype(np.float32)
    mixer = AudioMixer(base, sampling_rate=16000)
    mixer.add_to_mix(np.ascontiguousarray(base[:1]), snr=10.0, offset=0.0)
    cases.insert(0, (mixer, False))
    return cases, reps


def run(inputs):
    cases, reps = inputs
    outputs = []
    # Consume sequential realistic calls without retaining their large buffers.
    # Fingerprints preserve observables for every call, including track mutation.
    mixer = cases[0][0]
    for _ in range(reps - 1):
        result = mixer.mixed_audio
        outputs.append(normalize((result, mixer.tracks, mixer.offsets,
                                  [np.shares_memory(result, t) for t in mixer.tracks])))
        del result
    for mixer, repeat in cases:
        try:
            result = mixer.mixed_audio
            again = mixer.mixed_audio if repeat else None
            outputs.append((result, again, mixer.tracks, mixer.offsets,
                            [np.shares_memory(result, t) for t in mixer.tracks]))
        except Exception as error:
            outputs.append((type(error).__module__, type(error).__qualname__, str(error),
                            mixer.tracks, mixer.offsets))
    return outputs


def normalize(out):
    if isinstance(out, np.ndarray):
        return {"type": type(out).__module__ + "." + type(out).__qualname__,
                "shape": list(out.shape), "dtype": out.dtype.str,
                "strides": list(out.strides), "writeable": bool(out.flags.writeable),
                "values_sha256": hashlib.sha256(memoryview(np.ascontiguousarray(out))).hexdigest()}
    if isinstance(out, (tuple, list)):
        return {"type": type(out).__name__, "items": [normalize(x) for x in out]}
    return out


def evaluate_outputs(inputs, outputs, expected_outputs=None, **kwargs):
    """Allocation scalar is supplied by the shared parent's memory_bytes mode.

    Output-derived scoring is deliberately unavailable: audio samples cannot
    attest to the peak allocations used to compute them.
    """
    raise RuntimeError("Use shared harness kind=memory_bytes; custom_scorer=false")
