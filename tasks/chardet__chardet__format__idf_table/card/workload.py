"""Artifact roundtrips mirroring tests/test_models.py, centered on zero encodings."""
import random
import tempfile
from pathlib import Path

TARGET_MODULES = ["chardet.models._format"]


def setup():
    global target, scratch
    from chardet.models import _format as target
    scratch = tempfile.TemporaryDirectory(prefix="idf-roundtrip-")
    run(make_inputs(0))


def make_inputs(seed):
    rng = random.Random(seed)
    # The named benchmark is repeated, with adjacent roundtrip tests guarding
    # the general algorithm. No model cache: every call serializes fresh data.
    cases = [{} for _ in range(12)]
    cases.append({"empty-enc": {}})
    pool = [(0, 0), (255, 255), (0, 255), (255, 0), (65, 66)]
    pool += [divmod(i, 256) for i in rng.sample(range(65536), 128)]
    for count in (1, 2, 5):
        models = {}
        for j in reversed(range(count)):
            bigrams = {pair: rng.randrange(256) for pair in pool[:5]}
            bigrams.update(
                (pair, rng.randrange(1, 256))
                for pair in rng.sample(pool[5:], rng.randrange(8, 65))
            )
            models[f"language-{j}/encoding-{count}"] = bigrams
        cases.append(models)
    return cases


def run(inputs):
    outputs = []
    for index, models in enumerate(inputs):
        folder = Path(scratch.name) / str(index)
        folder.mkdir(exist_ok=True)
        # Start each invocation identically, including the control suite's
        # repeated calls. File contents and names are observable outputs.
        for path in folder.iterdir():
            path.unlink()
        path = folder / "test_models.bin"
        try:
            sizes = target.write_model_artifacts(models, path)
            loaded = target.read_models(path)
            tables, norms = target.parse_models_bin(path.read_bytes())
            result = ("returned", sizes, loaded, tables, norms)
        except Exception as exc:
            result = ("raised", type(exc).__module__, type(exc).__qualname__,
                      str(exc), exc.args)
        artifacts = [(p.name, p.read_bytes()) for p in sorted(folder.iterdir())]
        # Capture mutation as well as all four serialized artifacts and the
        # roundtrip's exact values, types, and insertion order.
        outputs.append((result, artifacts, models))
    return outputs


def normalize(out):
    kind = f"{type(out).__module__}.{type(out).__qualname__}"
    if isinstance(out, dict):
        return [kind, [[normalize(k), normalize(v)] for k, v in out.items()]]
    if isinstance(out, (list, tuple)):
        return [kind, [normalize(v) for v in out]]
    if isinstance(out, (bytes, bytearray)):
        return [kind, out.hex()]
    if isinstance(out, float):
        return [kind, out.hex()]
    if out is None or isinstance(out, (str, int, bool)):
        return [kind, out]
    raise TypeError(f"unhandled result type: {kind}")
