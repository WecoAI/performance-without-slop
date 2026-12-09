"""Offline OData literal/path cases from tests/unit/test_runtime_paths.py.

Batch OData string arguments to measure encoding rather than imports, pytest,
Graph traversal, or transport. Inputs are primitive records built before timing.
"""
import random
from datetime import date, datetime, timezone
from itertools import permutations
from uuid import UUID

TARGET_MODULES = ["office365.runtime.paths.builder"]


class StringValue(str):
    pass


class Unprintable:
    def __str__(self):
        raise ValueError("value cannot be rendered", 17)


def setup():
    global builder, operation
    from office365.runtime.paths.builder import ODataPathBuilder
    from office365.runtime.paths.service_operation import ServiceOperationPath
    builder = ODataPathBuilder
    operation = ServiceOperationPath
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed + (100000 if split == "test" else 0))
    paths = []
    # Representative server-relative paths: 60% ordinary, 40% escaped.
    for index in range(6000):
        number = rng.randrange(1000000)
        if index % 5 == 0:
            value = f"/sites/team/Shared Documents/O'Brien & Partners #{number}/notes?.docx"
        elif index % 5 == 1:
            value = f"/sites/finance/Reports/100%+complete/summary {number}*.pdf"
        else:
            value = f"/sites/team/Shared Documents/2026/Q{number % 4 + 1}/Customers/Project {number}/final.docx"
        paths.append(value)

    strings = [
        "", "/", "plain", "a b", "a/b/c", "'", "''", "'''", "%", "%25", "%2F",
        "+?#&'*", "%+?#&'*", "\\\"\t\n\r\x00", "café/日本語/😀", "e\u0301/é",
        "i:0#.f|membership|user.name@domain.com", StringValue("O'Brien%25/文件"),
        "a" * 4096, "a/b/" * 1000 + "'&%", "%+?#&'*" * 256,
    ]
    strings.extend("".join(chars) for chars in permutations("%+'", 3))
    strings.extend(char * count for char in "%+?#&'*" for count in (1, 2, 7, 31))
    alphabet = "abcXYZ012 /%+?#&'*é中😀\t\n"
    for _ in range(120):
        strings.append("".join(rng.choices(alphabet, k=rng.randrange(1, 257))))
    cases = []
    for value in strings:
        cases.append(case("GetByTitle", [value]))
        cases.append(case("GetByPath", {"decodedUrl": value, "ignored": None, "flag": True}))
    cases.extend([
        case(None, ["ignored%'"]), case("", ["ignored"]),
        case("NoArguments"), case("Empty", []), case("Empty", {}),
        case("Positional", ["one'", None, "two%", False, 0, -7, 2.5]),
        case("Tuple", ("first", "second'")),
        case("Named", {"z": "last%", "a": "first'", "empty": "", "null": None}),
        case("Dates", [datetime(2021, 6, 1, 15), datetime(2021, 6, 1, 15, tzinfo=timezone.utc), date(2021, 6, 1)]),
        case("Other", [UUID("00000000-0000-0000-0000-000000000001"), b"a/b", {"k": "v"}]),
        case("Invalid", [Unprintable()]),
    ])
    rng.shuffle(paths)
    rng.shuffle(cases)
    return paths, cases


def case(name, parameters=None):
    return name, parameters


def run(inputs):
    outputs = []
    for value in inputs[0]:
        try:
            outputs.append(builder._encode_odata_value(value))
        except Exception as exc:
            outputs.append(("exception", f"{type(exc).__module__}.{type(exc).__qualname__}", str(exc), exc.args))
    for name, parameters in inputs[1]:
        try:
            outputs.append(builder.build_segment(operation(name, parameters)))
        except Exception as exc:
            # Do not retain tracebacks: they keep the whole input batch alive.
            outputs.append(("exception", f"{type(exc).__module__}.{type(exc).__qualname__}", str(exc), exc.args))
    return outputs


def normalize(out):
    """Keep result order, exact strings/types, and exception type/message/args."""
    # A JSON string already preserves the exact built-in str type and value.
    if type(out) is str:
        return out
    kind = f"{type(out).__module__}.{type(out).__qualname__}"
    if isinstance(out, BaseException):
        return ["exception", kind, str(out), normalize(out.args)]
    if isinstance(out, (list, tuple)):
        return [kind, [normalize(value) for value in out]]
    if isinstance(out, dict):
        return [kind, [[normalize(key), normalize(value)] for key, value in out.items()]]
    if out is None or isinstance(out, (str, bool, int, float)):
        return [kind, out]
    raise TypeError(f"Unexpected result type: {kind}")
