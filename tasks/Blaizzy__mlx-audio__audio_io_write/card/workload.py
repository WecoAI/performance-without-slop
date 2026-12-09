"""Mirror TestAudioIOFormats.test_read_wav_target_sample_rate_and_channels.

The principal case is the test's one-second 16 kHz float32 stereo WAV,
read back as 8 kHz float32 mono. Small write cases protect adjacent API
semantics without adding codec subprocesses to this WAV benchmark.
"""
import io
import tempfile
from pathlib import Path

import numpy as np

TARGET_MODULES = ["mlx_audio.audio_io"]


def setup():
    global audio_io, scratch
    from mlx_audio import audio_io

    scratch = tempfile.TemporaryDirectory(prefix="audio-write-workload-")
    run(make_inputs(0))


def make_inputs(seed):
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 1.0, 16000)
    phase = 0.0 if seed == 0 else rng.uniform(-np.pi, np.pi)
    stereo = np.column_stack(
        [np.sin(2 * np.pi * f * t + phase).astype(np.float32) for f in (440, 880)]
    )
    small = rng.uniform(-1.5, 1.5, (127, 2))
    small[0:3] = [[-1, 1], [0, -0.0], [-1.5, 1.5]]
    integers = rng.integers(-32768, 32768, (129, 2), dtype=np.int16)
    cases = [
        ("f64", small, "wav", "path"),
        ("f32", small.astype(np.float32), "WAV", "buffer"),
        ("i16", integers, None, "string"),
        ("fortran", np.asfortranarray(small.astype(np.float32)), "wav", "path"),
        ("strided", integers[::-2, ::-1], "wav", "buffer"),
        ("bigendian", integers.astype(">i2"), "wav", "path"),
        ("i32", integers.astype(np.int32) * 3, "wav", "path"),
        ("mono", small[:, 0].astype(np.float32), None, "buffer"),
        ("list", small[:7].tolist(), "wav", "buffer"),
        ("pcm", integers, "pcm", "path"),
        ("raw", small.astype(np.float32), "raw", "buffer"),
        ("unsupported", integers[:3], "unknown", "buffer"),
        ("scalar", np.array(1, dtype=np.int16), "wav", "buffer"),
    ]
    return stereo, cases


def run(inputs):
    stereo, cases = inputs
    output_file = Path(scratch.name) / "test_resampled_mono.wav"
    # Keep the named file-based benchmark dominant over the small API checks.
    # Each round trip and its full output remain observable to the oracle.
    results = []
    for index in range(16):
        returned = audio_io.write(output_file, stereo, 16000, format="wav")
        loaded = audio_io.read(
            output_file, dtype="float32", sample_rate=8000, nchannels=1
        )
        results.append(("roundtrip", index, returned, output_file.read_bytes(), loaded))
    results.append(("roundtrip_input_after", stereo))
    for name, data, fmt, destination in cases:
        path = Path(scratch.name) / (name + ".wav")
        if destination == "buffer":
            # Preserve append/overwrite behaviour and trailing bytes as well as seek(0).
            output = io.BytesIO(b"prefix" + bytes(2048))
            output.seek(6)
        else:
            path.unlink(missing_ok=True)
            output = str(path) if destination == "string" else path
        error = None
        returned = None
        try:
            returned = audio_io.write(output, data, 16000, format=fmt)
        except Exception as exc:
            error = (type(exc).__module__, type(exc).__qualname__, str(exc), exc.args)
        if destination == "buffer":
            contents = (output.getvalue(), output.tell(), output.closed)
        else:
            contents = (path.exists(), path.read_bytes() if path.exists() else None)
        results.append((name, returned, error, contents, data))
    return results


def normalize(out):
    """Losslessly encode ordered values, exact sample bits, and concrete types."""
    cls = type(out)
    kind = cls.__module__ + "." + cls.__qualname__
    if isinstance(out, np.ndarray):
        return [kind, out.dtype.str, list(out.shape), list(out.strides),
                bool(out.flags.writeable), out.tobytes(order="C").hex()]
    if isinstance(out, bytes):
        return [kind, out.hex()]
    if isinstance(out, (list, tuple)):
        return [kind, [normalize(value) for value in out]]
    if isinstance(out, float):
        return [kind, out.hex()]
    if out is None or isinstance(out, (str, int, bool)):
        return [kind, out]
    raise TypeError("Unhandled observable type: " + kind)
