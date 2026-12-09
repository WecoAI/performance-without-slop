"""Workload for zhnt/loushang::_validate_json_value_fast.

Mirrors the repo benchmark
tests/harness/resources/packages/test_plc9b_adversarial.py::
test_posix_local_wheel_product_composition_uses_live_epoch_and_owners[rpc_transport-False].
In that test ~90% of the target's time is reached through
loushang.harness.journal.jsonl._load_mapping -> validate_json_value while the
package lifecycle journals are re-read.  journal_corpus.json holds the exact raw
journal texts (and load policies) that the benchmark decoded, in call order.
The workload replays them through the production decoder ``decode_jsonl``, and
adds a few seeded journals with strict-JSON violations (lone surrogates in
values/keys, over-long integers) so the rejection path is exercised as well.
"""
import gc
import hashlib
import json
import os
import random

TARGET_MODULES = ["loushang.foundation.json", "loushang.harness.journal.jsonl"]   # diagnostic only

_CORPUS = None


def _identity(value):
    return value


def setup():
    global decode_jsonl, JournalLoadPolicy, CODEC, _CORPUS
    from loushang.harness.journal.codec import FunctionalJournalRecordCodec
    from loushang.harness.journal.jsonl import decode_jsonl
    from loushang.harness.journal.types import JournalLoadPolicy
    CODEC = FunctionalJournalRecordCodec(encoder=_identity, decoder=_identity)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_corpus.json")) as f:
        _CORPUS = json.load(f)
    run(make_inputs(0))
    # Decoded journals are large acyclic graphs; cyclic GC passes only add
    # timing jitter (as in timeit), they never touch the validator semantics.
    gc.collect()
    gc.disable()


def _bad_journal(r):
    """A small journal whose lines violate strict JSON in seeded ways."""
    lines = []
    for i in range(12):
        kind = r.randrange(6)
        payload = {"seq": i, "owner": "pkg-%d" % r.randrange(1000), "tags": [r.random(), True, None]}
        if kind == 0:
            line = json.dumps(payload)[:-1] + ',"bad":"\\ud8%02x"}' % r.randrange(0, 0x100)
        elif kind == 1:
            line = '{"nested":{"list":[1,2,{"\\udc%02x":0}]}}' % r.randrange(0, 0x100)
        elif kind == 2:
            line = '{"n":[0,%s]}' % ("9" * (4301 + r.randrange(50)))
        elif kind == 3:
            line = '{"deep":' + "[" * 40 + '"\\udfff"' + "]" * 40 + "}"
        else:
            line = json.dumps(payload)
        lines.append(line)
    return "\n".join(lines) + "\n"


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    unique = _CORPUS["unique"]
    jobs = []
    for idx in _CORPUS["sequence"]:
        u = unique[idx]
        jobs.append((u["raw"], u["header"], u["invalid_header"], u["invalid_record"], u["partial_tail"]))
    for _ in range(3):
        jobs.append((_bad_journal(r), "none", "raise", "skip", "skip"))
        jobs.append((_bad_journal(r), "none", "raise", "raise", "raise"))
    return jobs


def run(inputs):
    out = []
    for raw, header, invalid_header, invalid_record, partial_tail in inputs:
        policy = JournalLoadPolicy(
            header=header,
            invalid_header=invalid_header,
            invalid_record=invalid_record,
            partial_tail=partial_tail,
        )
        try:
            snap = decode_jsonl(raw, target="journal.jsonl", record_codec=CODEC, load_policy=policy)
        except Exception as exc:
            cause = exc.__cause__
            out.append(("error", type(exc).__name__, str(exc), getattr(exc, "code", None),
                        getattr(exc, "line_number", None),
                        None if cause is None else (type(cause).__name__, str(cause),
                                                    getattr(cause, "path", None),
                                                    getattr(cause, "value_type", None))))
            continue
        out.append(("ok", snap.header, snap.records, snap.diagnostics))
    return out


def _digest(records):
    # repr keeps key order and distinguishes int/float/bool/str; records are huge, so hash.
    return [len(records), hashlib.sha256(repr(records).encode("utf-8", "surrogatepass")).hexdigest(),
            sorted({type(v).__name__ for rec in records for v in rec.values()}),
            sorted({type(rec).__name__ for rec in records})]


def normalize(out):
    res = []
    for item in out:
        if item[0] == "error":
            res.append(list(item[:5]) + [None if item[5] is None else list(item[5])])
        else:
            _, header, records, diagnostics = item
            res.append(["ok", repr(header), _digest(records),
                        [[d.code, d.message, d.severity, str(d.source_path), d.line_number, repr(d.details)]
                         for d in diagnostics]])
    return res
