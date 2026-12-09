"""Reference-text stage of test_binary_classifiers[False-SGDClassifier-21_1].

The benchmark calls support.head.reference_batch twice on texts(700, seed=8),
using the finished encoder's 200-word vocabulary and fse_words@1 tokenizer.
We preserve those two production encode_texts calls, excluding unrelated head
arithmetic and sklearn training. Golden and generated cases exercise the
observable tokenizer and private split contract beyond the numeric-word corpus.
"""
import itertools
import json
import random
from pathlib import Path

TARGET_MODULES = ["fse._reference_text"]


def setup():
    global ref, np, golden
    import numpy as np
    from fse import _reference_text as ref
    root = Path(ref.__file__).resolve().parents[2]
    golden = [case[0] for case in json.loads(
        (root / "tests/test_data/v2/fse_words.json").read_text()
    )["cases"]]
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    # Exact generator from tests/support/runtime.py; the named benchmark seed
    # remains present in every sample, with a second seeded corpus for variety.
    rng = np.random.default_rng(8)
    sentences = []
    for i in range(700):
        size = 0 if i % 17 == 0 else int(rng.integers(1, 40 if i % 101 else 400))
        sentences.append(" ".join(
            f"w{t}" if t < 200 else f"zz{t}" for t in rng.integers(0, 230, size)
        ))
    r = random.Random(seed)
    stems = ["", "a", "ab", "x'", "'", "''", "o'reilly", "can", "do", "é", "中", "x😀", "a" * 500]
    suffixes = ["", "n't", "'s", "'m", "'d", "'ll", "'re", "'ve", "'", "''", "’s", "'S"]
    parts = [stem + suffix for stem in stems for suffix in suffixes]
    parts += ["cannot", "gimme", "gonna", "gotta", "lemme", "wanna", "more'n", "d'ye", "'tis", "'twas"]
    parts += ["".join(chars) for n in range(5) for chars in itertools.product("an't", repeat=n)]
    parts += ["".join(r.choices("abcXYZ09'ntslmrevé😀.-", k=r.randrange(0, 60)))
              + r.choice(suffixes) for _ in range(400)]
    texts = list(golden) + parts + ["a\ud800b", "\udfff", "\x00", "a\x00b"]
    return sentences, {f"w{i}".encode(): i for i in range(200)}, texts, parts


def _capture(fn, *args, **kwargs):
    try:
        return ("return", fn(*args, **kwargs))
    except Exception as exc:
        return ("raise", type(exc).__module__, type(exc).__qualname__, exc.args, str(exc))


def run(inputs):
    sentences, words, texts, parts = inputs
    batches = [ref.encode_texts(sentences, words, tokenizer="fse_words@1") for _ in range(2)]
    tokens = [_capture(ref.tokenize, text, "fse_words@1") for text in texts]
    splits = [_capture(ref._parts, part) for part in parts]
    return batches, tokens, splits


def normalize(out):
    """Preserve every batch field, array dtype/shape/bits and nested scalar type."""
    if isinstance(out, np.ndarray):
        return [type(out).__module__, type(out).__qualname__, out.dtype.str,
                list(out.shape), out.tobytes().hex()]
    if isinstance(out, ref.Batch):
        return [type(out).__module__, type(out).__qualname__,
                [[name, normalize(getattr(out, name))] for name in
                 ("first_row", "offsets", "tokens", "ngram_offsets", "ngrams")]]
    if isinstance(out, (tuple, list)):
        return [type(out).__name__, [normalize(item) for item in out]]
    if isinstance(out, dict):
        return ["dict", [[normalize(k), normalize(v)] for k, v in out.items()]]
    if out is None or type(out) in (str, int, bool, float):
        return [type(out).__name__, out]
    raise TypeError(f"unhandled observable type: {type(out)}")
