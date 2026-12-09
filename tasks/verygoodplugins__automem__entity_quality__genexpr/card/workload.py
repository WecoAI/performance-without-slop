"""Workload for verygoodplugins/automem::<genexpr> in automem/utils/entity_quality.py.

Mirrors tests/test_repair_entity_tags.py::test_plan_suppresses_single_name_people_unsafe_structural_targets:
build_repair_plan(rows, mode="canonicalize-safe") over rows carrying entity:people tags (single
names that collide with structural targets, real names, junk/tool-like slugs) plus other categories.
The entity tags are validated via validate_entity_tag -> validate_entity_slug.
"""
import hashlib
import importlib.util
import json
import os
import random

TARGET_MODULES = ["automem.utils.entity_quality"]  # diagnostic only

# The test's four examples, verbatim.
_EXAMPLES = [
    ("docker", "docker-compose", "Docker Compose is local service tooling."),
    ("phase", "phase-five", "Phase Five was a project milestone."),
    ("sora", "sora-2", "Sora 2 was a model release."),
    ("config", "config-file", "Config file setup changed."),
]

_FIRST = ["alex", "jordan", "maria", "jack", "priya", "chen", "olga", "sam", "liam", "noah",
          "emma", "ava", "lucas", "mia", "ethan", "zoe", "omar", "ines", "kofi", "yuki",
          "anna", "ben", "carla", "dmitri", "elena", "farid", "greta", "hugo", "ivan", "jules"]
_LAST = ["beck", "smith", "garcia", "nguyen", "kumar", "silva", "rossi", "muller", "kim", "lee",
         "brown", "taylor", "moreau", "novak", "haddad", "okafor", "tanaka", "berg", "costa", "dahl"]
_JUNK = ["docker", "phase", "sora", "config", "api", "server", "update", "updated", "fixing",
         "management", "readiness", "the-team", "a-plan", "code-block", "json-file", "deploy-step",
         "x2bc91f", "deadbeef01", "5-mins", "12-30-call", "u00e9", "phase-five", "sora-2",
         "config-file", "docker-compose", "data-dog", "open-ai", "redis-labs", "next-js",
         "the-new-thing", "test-run-log", "alex-beck-s", "maria-a", "jack-jack", "van-der-berg",
         "jean-de-la-fontaine", "mary-k-jones", "chatgpt", "claude-code", "python3-lib", "readme-md",
         "team-sync", "build", "ops", "phase-two", "release-notes", "q4-roadmap", "devops"]
_OTHER = [("tools", "docker"), ("tools", "docker-compose"), ("projects", "automem"),
          ("organizations", "acme-corp"), ("concepts", "memory-graph"), ("tools", "fix-bug"),
          ("projects", "phase-five"), ("concepts", "the-idea"), ("places", "berlin"),
          ("tools", "sora-2"), ("people", ""), ("bogus", "thing"), ("organization", "openai")]
_CONTENT = ["Talked with {n} about the release.", "{n} reviewed the docker-compose config.",
            "Phase Five was a project milestone with {n}.", "{n} uses Sora 2 for model tests.",
            "Config file setup changed; {n} approved.", "Notes from the sync."]


def _load():
    import automem

    root = os.path.dirname(os.path.dirname(os.path.abspath(automem.__file__)))
    path = os.path.join(root, "scripts", "lab", "repair_entity_tags.py")
    spec = importlib.util.spec_from_file_location("repair_entity_tags", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def setup():
    global repair
    repair = _load()
    run(make_inputs(0, split="dev"))


def _rows_from_test():
    rows = []
    for single, target, content in _EXAMPLES:
        rows.append({"id": f"generic-{single}", "tags": [f"entity:people:{single}"],
                     "tag_prefixes": [], "metadata": {}, "content": content})
        rows.append({"id": f"target-{target}", "tags": [f"entity:people:{target}"],
                     "tag_prefixes": [], "metadata": {}, "content": content})
    return rows


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    rows = _rows_from_test()
    for i in range(700):
        tags = ["topic"] if r.random() < 0.3 else []
        names = []
        for _ in range(r.randint(1, 4)):
            roll = r.random()
            if roll < 0.35:
                slug = r.choice(_FIRST)
            elif roll < 0.7:
                slug = f"{r.choice(_FIRST)}-{r.choice(_LAST)}"
            else:
                slug = r.choice(_JUNK)
            names.append(slug)
            tags.append(f"entity:people:{slug}")
        if r.random() < 0.5:
            cat, slug = r.choice(_OTHER)
            tags.append(f"entity:{cat}:{slug}")
        display = names[0].replace("-", " ").title() if names else "someone"
        rows.append({"id": f"m{i}", "tags": tags, "tag_prefixes": [], "metadata": {},
                     "content": r.choice(_CONTENT).format(n=display)})
    return rows


def run(inputs):
    result = repair.build_repair_plan(inputs, mode="canonicalize-safe")
    return (
        result.summary(),
        [item.to_plan_record() for item in result.items],
        result.rejected_tags,
        result.canonicalized_tags,
        result.ambiguous_people,
    )


def _tag(obj):
    if isinstance(obj, (set, frozenset)):
        return {"__set": sorted(repr(v) for v in obj)}
    return {"__" + type(obj).__name__: repr(obj)}


def normalize(out):
    # Order-preserving exact encoding (json keeps int/float/bool/None/str distinct; anything
    # non-JSON is tagged with its type). Digest keeps post-run cost small relative to run().
    summary, plan, rejected, canonicalized, ambiguous = out
    blob = json.dumps(out, default=_tag, ensure_ascii=False, separators=(",", ":"))
    return {
        "summary": summary,
        "counts": [len(plan), len(rejected), len(canonicalized), len(ambiguous)],
        "len": len(blob),
        "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest(),
    }
