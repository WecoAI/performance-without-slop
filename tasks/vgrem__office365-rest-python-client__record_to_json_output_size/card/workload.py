"""Output size of persisted migration records (vgrem/office365-rest-python-client#1073).

`record_to_json()` is the canonical text written for every record by the migration bundle and JSON-file targets
(and hashed for source/target checksums). The workload serializes 4064 mixed records per rep like the PR's
benchmark: list items with nested lookups and multi-choice fields, drive items with unicode names, datetimes and
other non-JSON values that fall back to `str`, empty containers and deep nesting. The artifact is the records'
texts joined with ASCII RS (0x1E, which JSON always escapes); the evaluator measures its size in bytes and has the
pristine baseline decode it (`json.loads` per record). Metric: artifact bytes (lower is better).
"""
import datetime
import json
import random

TARGET_MODULES = ["office365.runtime.converters.json_file"]
RS = "\x1e"


def setup():
    global jf
    from office365.runtime.converters import json_file as jf


class Lookup:
    def __init__(self, i):
        self.i = i

    def __str__(self):
        return "Lookup(%d)" % self.i


def _record(rng, i):
    k = i % 4
    base = datetime.datetime(2026, 1, 1) + datetime.timedelta(seconds=rng.randrange(10**8))
    if k == 0:
        return {"id": i, "Title": "Item %d" % i, "Created": base, "Modified": base.isoformat(),
                "Author": {"LookupId": rng.randrange(1000), "LookupValue": "user%d@example.com" % rng.randrange(99)},
                "Tags": ["t%d" % rng.randrange(50) for _ in range(rng.randrange(0, 6))], "Score": rng.random() * 100,
                "Done": rng.random() < 0.5, "Notes": None}
    if k == 1:
        return {"name": "Résumé – Ünïcødé %d.docx" % i, "size": rng.randrange(10**9),
                "parentReference": {"driveId": "b!%032x" % rng.getrandbits(128), "path": "/drive/root:/Docs/%d" % i},
                "file": {"mimeType": "application/vnd.openxmlformats", "hashes": {"quickXorHash": "%040x" % rng.getrandbits(160)}},
                "lastModifiedBy": {"user": {"displayName": "Zoë 李", "id": str(rng.getrandbits(64))}}}
    if k == 2:
        return {"fields": {"Choice%d" % j: ["a", "b", "c"][: j % 4] for j in range(8)}, "empty": {}, "none": [],
                "lookup": Lookup(i), "deep": {"a": {"b": {"c": {"d": [1, [2, [3, {"e": "f"}]]]}}}}}
    return [i, "row", rng.random(), {"x": rng.randrange(-10**6, 10**6)}, base.date()]


def make_inputs(seed):
    rng = random.Random(seed)
    return [_record(rng, i) for i in range(4064)]


def run(records):
    return RS.join(jf.record_to_json(r) for r in records)


def decode(artifact):
    return [json.loads(t) for t in artifact.decode("utf-8").split(RS)]
