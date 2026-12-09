"""Workload for translate/translate::validate_property_key <genexpr> (properties.py:698).

Mirrors tests/translate/storage/test_properties.py::TestPropUnit::test_validate_id_handles_long_backslash_run:
propunit.validate_id() on a key with a long backslash run, plus long keys in other dialects and a
set of short edge-case keys (control chars, tab in quoted/unquoted dialects, DEL, escapes) so every
branch of the character check is observed.
"""
import random

TARGET_MODULES = ["translate.storage.properties"]   # diagnostic only

PERSONALITIES = ["java", "java-utf8", "mozilla", "gaia", "flex", "gwt", "skype",
                 "strings", "strings-utf8", "joomla"]

EDGE = ["", "key", "a\tb", "\tkey", "a\x00b", "a\x1fb", "a\x7fb", "a\x80b", "a\nb", "a\rb",
        "key\\", "key\\\\", "k\\u00e9y", "k\\uZZZZ", 'x\\" = y', '"quoted"', "a b", "a=b", "a:b",
        "#c", "!c", "/*c*/", "/*c", "null", "a;b", "￾", "café", "中文", "k" * 50,
        "a" + "\\" * 7 + "\x01", "plural[one]", "x\\\"", 'a"b', "\\\"", "\\\\\"", 123]


def setup():
    global properties
    from translate.storage import properties
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    long_keys = [
        ("java", "a" + "\\" * 100_000 + "end"),                       # the repo benchmark
        ("java", "".join(r.choice("abcXYZ019_.-") for _ in range(60_000))),
        ("strings", "k" + "\\" * 40_000 + "z"),
        ("mozilla", "".join(r.choice("ab\\c") for _ in range(30_000))),
        ("java", "b" * 30_000 + "\x7f"),
    ]
    edge = [(p, k) for p in PERSONALITIES for k in EDGE]
    # random short keys over a tricky alphabet (escapes, quotes, delimiters, comment starters)
    alphabet = ["a", "Z", "0", "u", "F", "\\", "\\", '"', ";", "=", ":", " ", "\t", "#", "!",
                "/", "*", "{", "$", ".", "\x01", "\x7f", "\u00a0", "\u2028", "\ufffe"]
    fuzz = [(r.choice(PERSONALITIES), "".join(r.choice(alphabet) for _ in range(r.randrange(0, 13))))
            for _ in range(1500)]
    return long_keys + edge + fuzz


def run(inputs):
    out = []
    for personality, key in inputs:
        unit = properties.propunit("value", personality)
        try:
            unit.validate_id(key)
            out.append(("ok", None))
        except Exception as exc:  # noqa: BLE001
            out.append((type(exc).__name__, str(exc)))
    return out


def normalize(out):
    return [list(x) for x in out]
