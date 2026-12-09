"""Mirror test_build_schema_from_ast, with name validation semantic probes."""
import random
from pathlib import Path

TARGET_MODULES = ["graphql.type.assert_name", "graphql.utilities.build_ast_schema"]


class Name(str):
    """An ordinary string subclass must be returned unchanged."""


def setup():
    global build_ast_schema, assert_name, assert_enum_value_name, schema_ast
    global input_nodes, input_ast_digest
    import graphql
    from graphql import build_ast_schema, assert_name, assert_enum_value_name, parse

    root = Path(graphql.__file__).resolve().parents[2]
    schema_ast = parse((root / "tests/fixtures/github_schema.graphql").read_text())
    # Schema construction retains nodes from this immutable parsed fixture.
    # Normalize those identities as references to the complete input snapshot.
    from graphql.language import Node
    from graphql.utilities import ast_to_dict
    from hashlib import sha256
    import json
    input_nodes = {}
    stack = [schema_ast]
    while stack:
        node = stack.pop()
        if id(node) in input_nodes:
            continue
        input_nodes[id(node)] = len(input_nodes)
        for key in node.keys:
            value = getattr(node, key)
            if isinstance(value, Node):
                stack.append(value)
            elif isinstance(value, tuple):
                stack.extend(item for item in value if isinstance(item, Node))
    input_ast_digest = sha256(json.dumps(
        [ast_to_dict(schema_ast, locations=True), schema_ast.loc.source.body,
         schema_ast.loc.source.name, tuple(schema_ast.loc.source.location_offset)],
        ensure_ascii=True, separators=(",", ":")
    ).encode()).hexdigest()
    run(make_inputs(0))
    import gc
    gc.collect()
    gc.disable()


def make_inputs(seed, split="dev"):
    # Retained schema graphs from previous samples must not affect timing.
    import gc
    gc.collect()
    rng = random.Random(seed)
    # ASCII boundaries, non-ASCII lookalikes, empty/type errors, and first/tail
    # error precedence. These are correctness probes, not the main workload.
    names = [None, False, 0, 1.5, b"Name", [], {}, "", "_", "A", "z", "0",
             "9name", "9-bad", "-", "-a", "a-", "a\n", "\na", "a\x00",
             "a b", "a.b", "a/b", "a:b", "a@b", "a[b", "a`b", "a{b",
             "é", "éName", "Nameé", "名前", "a９", "a²", "a\u200c",
             "true", "false", "null", "TRUE", "False", "Null", "__typename",
             "_ValidName123", "a" * 1024, "a" * 1023 + "!", Name("Sub_Name1"),
             Name(""), Name("9bad"), Name("bad!")]
    for i in range(128):
        names.extend((chr(i) + "Name", "Name" + chr(i)))
    alphabet = "_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    for _ in range(20):
        name = rng.choice(alphabet[:53]) + "".join(
            rng.choice(alphabet) for _ in range(rng.randrange(1, 65)))
        names.extend((name, name + rng.choice("-!é\n\x00")))
    return names


def run(inputs):
    names = inputs
    schema = build_ast_schema(schema_ast, assume_valid=True)
    probes = []
    for validator in (assert_name, assert_enum_value_name):
        results = []
        for name in names:
            try:
                value = validator(name)
            except Exception as error:
                results.append(("error", error))
            else:
                results.append(("value", value, value is name))
        probes.append(results)
    return schema, probes


def _record(*values):
    """Symbolic record constructor; snapshots are compared, never unpickled."""
    return values


def normalize(out):
    """Hash a canonical typed, ordered, reference-preserving object snapshot.

    The C pickler traverses native containers. Custom records capture schema
    attributes, AST values/locations, callable identities and exception details.
    No serialized output is ever executed or unpickled.
    """
    import io
    import pickle
    from enum import Enum
    from hashlib import sha256
    from graphql.language import Node
    from graphql.pyutils import Undefined

    class Snapshot(pickle.Pickler):
        def reducer_override(self, value):
            if value is _record:
                return NotImplemented
            cls = type(value)
            kind = f"{cls.__module__}.{cls.__qualname__}"
            if value is Undefined:
                data = "Undefined"
            elif isinstance(value, Enum):
                data = (value.name, value.value)
            elif callable(value):
                data = (getattr(value, "__module__", None),
                        getattr(value, "__qualname__", None))
            elif isinstance(value, Node) and id(value) in input_nodes:
                data = ("input_ast_node", input_nodes[id(value)])
            elif isinstance(value, Node):
                data = [(key, getattr(value, key))
                        for key in value.keys if key != "loc"]
                loc = value.loc
                data.append(("loc", None if loc is None else
                             (loc.start, loc.end, loc.source)))
            elif isinstance(value, Exception):
                data = (value.args, str(value),
                        getattr(value, "formatted", None),
                        value.__cause__, value.__context__)
            elif isinstance(value, str):
                data = (str(value), vars(value))
            elif isinstance(value, (tuple, list)):
                data = (tuple(value), getattr(value, "__dict__", None))
            elif isinstance(value, dict):
                data = (list(value.items()), getattr(value, "__dict__", None))
            elif hasattr(cls, "__slots__"):
                data = [(slot, getattr(value, slot))
                        for base in cls.__mro__
                        for slot in getattr(base, "__slots__", ())
                        if hasattr(value, slot)]
            elif hasattr(value, "__dict__"):
                data = vars(value)
            else:
                return NotImplemented
            return _record, (kind, data)

    buffer = io.BytesIO()
    Snapshot(buffer, protocol=5).dump(out)
    return {"input_ast_sha256": input_ast_digest,
            "output_sha256": sha256(buffer.getvalue()).hexdigest()}
