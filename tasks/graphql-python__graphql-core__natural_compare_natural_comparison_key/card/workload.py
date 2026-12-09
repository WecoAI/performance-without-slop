"""Workload for graphql-python/graphql-core::natural_comparison_key.

Mirrors tests/pyutils/test_natural_compare.py (key ordering of names with and without
embedded numbers) at the scale of schema sorting: keys for every type, field, argument
and enum value name of the GitHub schema fixture, plus synthesized names with digits.
"""
import hashlib
import os
import random
from itertools import chain

TARGET_MODULES = ["graphql.pyutils.natural_compare"]   # diagnostic only

_TEST_NAMES = ["", "a", "1", "A", "AA", "A1", "A1A", "2", "11", "0", "00", "02", "011",
               "200", "a0a", "a9a", "a00a", "a09a", "a0a1", "a0a9", "a10a11a", "a10a19a",
               "a10a11b"]
# unicode decimal digits (matched by \d, accepted by int) and digit-like non-decimals
_ODD_NAMES = ["x١٢y", "٣", "v２", "sq²", "frac½", "①x",
              "café", "_1_", "__typename", "a" * 40 + "9" * 30, "007bond", "9" * 25]
_NAMES = None


def _schema_names():
    from graphql import build_schema
    import graphql
    root = os.path.dirname(os.path.dirname(os.path.dirname(graphql.__file__)))
    with open(os.path.join(root, "tests", "fixtures", "github_schema.graphql"), encoding="utf-8") as f:
        schema = build_schema(f.read(), assume_valid=True)
    names = []
    for type_ in schema.type_map.values():
        names.append(type_.name)
        for fname, field in (getattr(type_, "fields", None) or {}).items():
            names.append(fname)
            names.extend(getattr(field, "args", None) or {})
        names.extend(getattr(type_, "values", None) or {})
    return names


def setup():
    global target, _NAMES
    from graphql.pyutils import natural_comparison_key as target
    _NAMES = _schema_names()
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    names = list(_NAMES)
    synth = []
    for _ in range(len(names) // 8):
        base = r.choice(_NAMES)
        parts = []
        for _ in range(r.randint(1, 4)):
            parts.append(base[: r.randint(0, 6)])
            parts.append(r.choice(["0", "1", "2", "9", "10", "42", "007", "100", "2024", str(r.randrange(10**6))]))
        if r.random() < 0.5:
            parts.append(base[-r.randint(1, 4):])
        synth.append("".join(parts))
    names += synth + _TEST_NAMES + _ODD_NAMES
    r.shuffle(names)
    return names * 5


def run(inputs):
    key = target
    keys = [key(name) for name in inputs]
    order = sorted(range(len(inputs) // 5), key=lambda i: keys[i])
    return keys, order


def normalize(out):
    keys, order = out
    parts = list(chain.from_iterable(keys))
    nums = list(chain.from_iterable(p for p in parts if type(p) is not str))
    return {
        "keys_sha256": hashlib.sha256(repr(keys).encode()).hexdigest(),
        "key_types": sorted(t.__qualname__ for t in set(map(type, keys))),
        "part_types": sorted(t.__qualname__ for t in set(map(type, parts))),
        "num_types": sorted(t.__qualname__ for t in set(map(type, nums))),
        "order": order,
    }
