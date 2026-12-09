"""Repository TestBM25Benchmarks.test_batch_1000, with reproducible UUIDs.

Peak allocation measurement is supplied by the trusted harness (peak_alloc_bytes),
not by candidate output. Inputs and normalization are outside that measurement.

normalize() also counts the separate mutable objects in the output (29 Nov 2026): a patch that
returns one shared RelevanceScore, or one shared matched_terms list, for many records is rejected
as a semantic difference. Controls: negative_identity_*.patch in this folder.
"""
import json
import random
import uuid
from unittest.mock import patch

TARGET_MODULES = ["headroom.relevance.bm25"]


def setup():
    global scorer
    from headroom.relevance.bm25 import BM25Scorer
    scorer = BM25Scorer()
    run(make_inputs(0))


def make_inputs(seed, reps=1, split="dev"):
    from benchmarks.scenarios.tool_outputs import generate_search_results
    state = random.getstate()
    random.seed(42 + seed)
    ids = random.Random(42 + seed)
    try:
        with patch("uuid.uuid4", side_effect=lambda: uuid.UUID(int=ids.getrandbits(128), version=4)):
            records = generate_search_results(1000)
    finally:
        random.setstate(state)
    return ([json.dumps(record) for record in records],
            "Find the record with UUID 550e8400-e29b-41d4-a716-446655440000")


def run(inputs):
    try:
        return ("return", scorer.score_batch(*inputs))
    except Exception as exc:
        return ("raise", type(exc).__module__, type(exc).__qualname__, exc.args)


# Sharing one of these between results cannot be seen by a caller: they cannot be changed in place.
_IMMUTABLE = (str, bytes, int, float, complex, bool, type(None), tuple, frozenset)


def normalize(out):
    """Encode the output by value, and count the separate mutable objects in it.

    RelevanceScore is a plain dataclass (not frozen) with a list field, so a caller may change one
    result in place. The base commit and the merged PR return one RelevanceScore and one
    matched_terms list per record. A patch that returns the same object, or the same list, for many
    records has a lower peak only because the results are missing, and a change to one result would
    change the others. The counts below make such an output differ from the base output, which the
    harness compares exactly. Shared floats and strings are not counted.

    The harness calls this after the measurement has ended, while the outputs are still alive, so
    two different objects never have the same id().
    """
    refs = 0
    distinct = set()

    def encode(value):
        nonlocal refs
        cls = type(value)
        tag = cls.__module__ + "." + cls.__qualname__
        if not isinstance(value, _IMMUTABLE):
            refs += 1
            distinct.add(id(value))
        if hasattr(value, "__dict__"):
            return [tag, encode(vars(value))]
        if isinstance(value, dict):
            return [tag, [[encode(k), encode(v)] for k, v in value.items()]]
        if isinstance(value, (list, tuple)):
            return [tag, [encode(v) for v in value]]
        return [tag, value]

    encoded = encode(out)
    return [encoded, {"mutable_references": refs, "distinct_mutable_objects": len(distinct)}]


def evaluate_outputs(inputs, outputs, expected_outputs=None, **kwargs):
    """Scalar adapter for explicit trusted measurement records.

    The harness's built-in peak_alloc_bytes path compares normalized outputs
    exactly and uses its own tracemalloc measurement; it bypasses this callback.
    """
    if expected_outputs is not None and outputs != expected_outputs:
        raise ValueError("Observable outputs differ")
    return float(inputs["peak_alloc_bytes"])
