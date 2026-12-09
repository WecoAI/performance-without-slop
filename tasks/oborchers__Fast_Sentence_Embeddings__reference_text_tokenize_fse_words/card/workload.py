"""LinearRegression regression benchmark plus lossless tokenizer conformance outputs.

The regression path follows tests/test_head_sklearn.py::test_regressors.
The production reference entry is encode_texts, via support.head.reference_batch.
Additional tokenize calls expose tokens that vocabulary lookup would otherwise drop.
"""
import dataclasses
import json
import random
import sys
from pathlib import Path

TARGET_MODULES = ["fse._reference_text"]


class ReverseIteratedText(str):
    """A str subtype whose iteration protocol reads characters in reverse order."""

    def __iter__(self):
        return iter(str(self)[::-1])


class UpperTranslatedText(str):
    """A str subtype with its own translation policy, unused by the reference."""

    def translate(self, table):
        return super().translate(table).upper()


def setup():
    global np, fse, LinearRegression, reader, support, head_bound, finished, texts, ref, golden
    import numpy as np
    import fse
    from sklearn.linear_model import LinearRegression
    from fse._head import _sklearn as reader
    from fse import _reference_text as ref

    root = Path(fse.__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "tests"))
    from support import head as support
    from support import head_bound
    from support.encoder import finished
    from support.runtime import texts

    golden = [case[0] for case in json.loads(
        (root / "tests/test_data/v2/fse_words.json").read_text()
    )["cases"]]
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed + (100000 if split == "test" else 0))
    # Keep the original benchmark corpus in every sample, and vary a second tail.
    sentences = texts(700, seed=8)
    sentences.extend(texts(70, seed=rng.randrange(2**32)))
    pieces = ["Don't", "cannot", "'tis", "O'Reilly's", "a--b", "well-known", "12:30",
              "3.14", "...", "x='abc'", "\u0130STANBUL", "\u03a3\u039f\u03a3", "\u212a", "\U0001f600",
              "\u00e9", "\u0301", "\x00", "w0", "w199", "zz220", "A/B", "1,000", "''", "_", "-\u00e9-x"]
    separators = [" ", "\t", "\n", "\u00a0", "\u3000", "\u2014", "!", "", ":", "."]
    cases = list(golden)
    cases.extend("".join(rng.choice(pieces) + rng.choice(separators)
                         for _ in range(rng.randrange(1, 25))) for _ in range(64))
    cases.extend(["\ud800", "a\udfffb", "x\ud800\udfffy", "", " " * 1024,
                  "a-" * 1024, "w1 " * 1024, "\u03a3" * 1024])
    cases.extend([ReverseIteratedText("Don't MiXeD \u0130stanbul"),
                  UpperTranslatedText("Don't MiXeD \u0130stanbul"), None, 123, b"ABC"])
    return sentences, cases


def run(inputs):
    sentences, cases = inputs
    encoder = finished(normalize=False)
    x = encoder.encode(sentences)
    # _data's unused classification label calculation is retained from the benchmark.
    rng = np.random.default_rng(0)
    hidden = rng.standard_normal((encoder.output_dim, 2))
    score = x.astype(np.float64) @ hidden + 0.3 * rng.standard_normal((len(x), 2))
    labels = (score[:, 0] > 0).astype(int)
    y = x.astype(np.float64) @ np.arange(1, 7) + 0.5
    sk = LinearRegression().fit(x, y)
    model = fse.Regressor.from_sklearn(encoder, sk)
    spec = encoder._spec
    x = encoder.encode(sentences)
    found = reader.read(sk, "regression")
    a64, b64 = found.weight, found.bias
    z = model.predict(sentences)[:, None]
    z_star = x.astype(np.float64) @ a64.T + b64
    table = support.folded_pool(spec.pool_input(), model.coef_)
    batch = support.reference_batch(spec, sentences)
    bound = head_bound.folded(
        spec, batch, lambda _kind, i: table[0][i], x, a64, b64,
        model.coef_, model.intercept_, z,
    )
    prediction = sk.predict(x)
    tolerance = head_bound.gamma(x.shape[1] + 4) * (
        np.abs(x.astype(np.float64)) @ np.abs(a64).T + np.abs(b64)
    ) + 1e-30
    checks = ((np.abs(z - z_star) <= bound).all(),
              (np.abs(prediction - z_star[:, 0]) <= tolerance[:, 0]).all())
    tokens = []
    for text in cases:
        try:
            tokens.append(("return", ref.tokenize(text, "fse_words@1")))
        except Exception as error:
            tokens.append(("raise", error))
    return {"vectors": x, "labels": labels, "targets": y, "batch": batch,
            "folded_table": table, "coef": model.coef_, "intercept": model.intercept_,
            "a64": a64, "b64": b64, "prediction": prediction, "z": z,
            "z_star": z_star, "bound": bound, "tolerance": tolerance,
            "checks": checks, "tokens": tokens}


def normalize(out):
    """Preserve exact values, container/scalar types, order, array bits and errors."""
    name = type(out).__module__ + "." + type(out).__qualname__
    if isinstance(out, np.ndarray):
        return [name, out.dtype.str, list(out.shape), out.tobytes(order="C").hex()]
    if isinstance(out, np.generic):
        return [name, out.dtype.str, out.tobytes().hex()]
    if isinstance(out, BaseException):
        return [name, str(out), normalize(out.args)]
    if dataclasses.is_dataclass(out):
        return [name, [[f.name, normalize(getattr(out, f.name))]
                       for f in dataclasses.fields(out)]]
    if isinstance(out, dict):
        return [name, [[normalize(k), normalize(v)] for k, v in out.items()]]
    if isinstance(out, (list, tuple)):
        return [name, [normalize(v) for v in out]]
    if isinstance(out, float):
        return [name, out.hex()]
    if isinstance(out, bytes):
        return [name, out.hex()]
    if out is None or isinstance(out, (str, int, bool)):
        return [name, out]
    raise TypeError(f"unhandled output type: {name}")
