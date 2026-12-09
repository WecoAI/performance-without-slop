"""Workload for graphql-python/graphql-core::is_printable_as_block_string.

Mirrors tests/language/test_block_string.py (describe_is_printable_as_block_string)
and the way print_schema calls the predicate once per description: every type,
field, argument, enum value and input field description of the GitHub schema
fixture, plus the unit-test strings and variants of real descriptions that hit
each rejection branch (leading/trailing empty lines, common indent, CR,
control characters) and lazy non-str values.
"""
import random

TARGET_MODULES = ["graphql.language.block_string"]  # diagnostic only

PASSES = 6

TEST_STRINGS = [
    "", " a", '\t"\n"', '\t"\n \n\t"', " ", "\t", "\t ", " \t",
    "\x00", "a\x00b", "\n", "\n\n", "\n\n\n", " \n  \n", "\t\n\t\t\n",
    "\r", "\n\r", "\r\n", "a\rb",
    "\na", "a\n", "a\n\n", "a\n ", "a\n\t", " a\n b", "\ta\n\tb", " a\n\tb",
    "a\n b", "a\n b\nc", " a\n\n b", " a\n \n b", "a\x0fb", "a\x10b", "a\x1fb",
    "a\x7fb", "a\x0bb", "a\x0cb", "a\x85b", "a b", "café \U0001f600",
    '"""', 'a"""b', "a\\b", "  \n a", "a \n b ", "a\n\n\nb", "a\t\n b",
]


class _Lazy:
    """Stand-in for a lazy string proxy (resolved via str() by the function)."""

    __slots__ = ("_s",)

    def __init__(self, s):
        self._s = s

    def __str__(self):
        return self._s


_DESCRIPTIONS = None


def _descriptions():
    global _DESCRIPTIONS
    if _DESCRIPTIONS is None:
        from pathlib import Path

        import graphql
        from graphql import build_schema

        root = Path(graphql.__file__).resolve().parents[2]
        sdl = (root / "tests/fixtures/github_schema.graphql").read_text(encoding="utf-8")
        schema = build_schema(sdl, assume_valid=True)
        out = []
        for type_ in schema.type_map.values():
            out.append(getattr(type_, "description", None))
            for attr in ("fields", "values"):
                members = getattr(type_, attr, None)
                if isinstance(members, dict):
                    for m in members.values():
                        out.append(getattr(m, "description", None))
                        args = getattr(m, "args", None)
                        if isinstance(args, dict):
                            out.extend(a.description for a in args.values())
        _DESCRIPTIONS = [d for d in out if isinstance(d, str)]
    return _DESCRIPTIONS


def setup():
    global target
    from graphql.language.block_string import is_printable_as_block_string as target

    run(make_inputs(0, split="dev"))  # warm up outside the timed region


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    descs = list(_descriptions())
    variants = []
    for d in r.sample(descs, min(400, len(descs))):
        k = r.randrange(10)
        if k == 0:
            v = "\n" + d
        elif k == 1:
            v = d + "\n"
        elif k == 2:
            v = "  " + d.replace("\n", "\n  ")
        elif k == 3:
            p = r.randrange(len(d) + 1)
            v = d[:p] + r.choice("\r\x00\x01\x0e\x0f\x10\x1f\x7f\t ") + d[p:]
        elif k == 4:
            v = d + "\n" + d
        elif k == 5:
            v = d + "\n\n " + d
        elif k == 6:
            v = " " + d
        else:
            v = d
        variants.append(v)
    items = descs + TEST_STRINGS + variants
    r.shuffle(items)
    lazy = [_Lazy(s) for s in r.sample(items, 50)]
    return (items + lazy) * PASSES


def run(inputs):
    f = target
    return [f(v) for v in inputs]


def normalize(out):
    return [[type(x).__name__, repr(x)] for x in out]
