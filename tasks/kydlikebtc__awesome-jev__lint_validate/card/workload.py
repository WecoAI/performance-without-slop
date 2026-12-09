"""Workload for kydlikebtc/awesome-jev::validate (scripts/lint.py).

Mirrors the schema layer the repo benchmark exercises (scripts/tests/test_lint.py
lint_row -> lint.validate(entry, SCHEMA, path)) and what lint.check_entries runs
for every row: every catalog.json and retired.json row against
schema/entry.schema.json, plus deterministic mutated rows that hit each error
path (type, enum, length, pattern, uri, bounds, uniqueItems, required,
additionalProperties) and the shadow-path rows of the benchmark test.
"""
import copy
import json
import random

TARGET_MODULES = ["lint"]   # diagnostic only

BAD_VALUES = [None, True, 0, -5, 10**9, 1.5, "", "x", "NOT A URI", "https://ok.example/a",
              "x" * 5000, "2026-13-45", [], ["a", "a"], [1, 1, 2], {}, {"zz": 1},
              ["unknown-enum"], "Upper Case Slug"]


def setup():
    global lint, SCHEMA, CATALOG, RETIRED
    import lint
    SCHEMA = json.loads(lint.SCHEMA.read_text(encoding="utf-8"))
    CATALOG = json.loads(lint.CATALOG.read_text(encoding="utf-8"))
    RETIRED = json.loads(lint.RETIRED.read_text(encoding="utf-8"))
    run(make_inputs(0, split="dev"))


def _mutate(r, entry, schema):
    e = copy.deepcopy(entry)
    props = schema.get("properties", {})
    for _ in range(r.randint(1, 4)):
        op = r.random()
        keys = list(props)
        if op < 0.55:
            key = r.choice(keys)
            sub = props[key]
            if sub.get("type") == "object" and isinstance(e.get(key), dict) and sub.get("properties") and r.random() < 0.6:
                inner = dict(e[key])
                ik = r.choice(list(sub["properties"]))
                inner[ik] = r.choice(BAD_VALUES)
                if r.random() < 0.3:
                    inner["bench_unknown"] = 1
                e[key] = inner
            elif sub.get("type") == "array" and isinstance(e.get(key), list) and e[key] and r.random() < 0.5:
                e[key] = e[key] + [e[key][0]] + [r.choice(BAD_VALUES)]
            else:
                e[key] = r.choice(BAD_VALUES)
        elif op < 0.75 and e:
            e.pop(r.choice(list(e)), None)
        elif op < 0.9:
            e["unknown_field_%d" % r.randint(0, 3)] = r.choice(BAD_VALUES)
        else:
            e = r.choice([[], "row", 3, None, {"slug": "x"}])
            break
    return e


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    rows = [("catalog.json[%d]" % i, e) for i, e in enumerate(CATALOG)]
    rows += [("retired.json[%d]" % i, e) for i, e in enumerate(RETIRED)]
    full = next((e for e in CATALOG if isinstance(e.get("evidence"), dict)), CATALOG[0])
    for path in ("src/jev-shadow-decision-provider.ts", "lib/ShadowMode.py", "dry_run.py", "cmd/dry-run/main.go",
                 "DRYRUN.md", "scripts/dry run.sh", "src/shade.py", "src/dry.py", "run/jev.py"):
        rows.append(("catalog.json[0]", {**full, "evidence": {**full["evidence"], "path": path}}))
    rows.append(("catalog.json[0]", {**full, "evidence": "shadow.py"}))
    for i in range(400):
        src = r.choice(CATALOG)
        rows.append(("mut[%d]" % i, _mutate(r, src, SCHEMA)))
    return rows


def run(inputs):
    out = []
    for path, entry in inputs:
        try:
            out.append(lint.validate(entry, SCHEMA, path))
        except Exception as exc:  # captured, compared by normalize
            out.append(exc)
    return out


def normalize(out):
    res = []
    for f in out:
        if isinstance(f, BaseException):
            res.append(["exc", type(f).__name__, str(f)])
            continue
        res.append([type(f).__name__, type(f.errors).__name__, type(f.warnings).__name__,
                    [[type(x).__name__, x] for x in f.errors],
                    [[type(x).__name__, x] for x in f.warnings]])
    return res
