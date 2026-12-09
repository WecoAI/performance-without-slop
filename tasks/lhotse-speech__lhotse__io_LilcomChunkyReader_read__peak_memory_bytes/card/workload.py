"""Peak allocation for a ten-minute fbank read, plus boundary semantics."""
import hashlib
import tempfile
from pathlib import Path
import numpy as np

TARGET_MODULES = ["lhotse.features.io"]


def setup():
    global LilcomChunkyReader, LilcomChunkyWriter
    from lhotse.features.io import LilcomChunkyReader, LilcomChunkyWriter


def make_inputs(seed, reps=1, split="dev"):
    """Compress fresh seed-dependent fixtures before allocation measurement."""
    directory = tempfile.TemporaryDirectory()
    records = []
    rng = np.random.default_rng(seed)
    with LilcomChunkyWriter(Path(directory.name) / "features") as writer:
        for frames, dims in [(60000, 80), (1, 3), (499, 7), (500, 80), (501, 13), (1234, 80)]:
            arr = rng.standard_normal((frames, dims)).astype(np.float32)
            records.append((writer.write(str(frames), arr), frames))
        path = writer.storage_path
    reader = LilcomChunkyReader(path)
    reader.read(records[1][0])

    # Retain the directory with its reader for the lifetime of this input.
    return reader, records, directory


def run(inputs):
    reader, records, _directory = inputs
    results = [reader.read(records[0][0])]
    for key, frames in records[1:]:
        for left, right in [(0, None), (0, 0), (0, 1), (1, frames), (499, 501), (500, None), (frames, frames), (frames + 500, None), (0, frames + 100), (7, 3), (-1, None)]:
            try:
                results.append(reader.read(key, left, right))
            except Exception as exc:
                results.append((type(exc).__module__, type(exc).__qualname__, str(exc)))
    return results


def normalize(outputs):
    return [
        {"type": type(x).__module__ + "." + type(x).__qualname__,
         "shape": list(x.shape), "dtype": x.dtype.str,
         "values_sha256": hashlib.sha256(memoryview(x) if x.flags.c_contiguous else x.tobytes(order="C")).hexdigest()}
        if isinstance(x, np.ndarray) else {"exception": list(x)}
        for x in outputs
    ]


def evaluate_outputs(expected, got, inputs=None, **kwargs):
    """Memory is measured by the shared parent's peak_alloc_bytes backend.

    This hook documents semantic grading; the standard backend compares complete
    normalized outputs and supplies the scalar allocation metric independently.
    """
    if expected != got:
        raise ValueError("read outputs differ")
    return 0.0
