"""Workload for graphql-python/graphql-core::create_token.

Mirrors tests/benchmarks/test_serialization.py::test_parse_large_query
(parse(large_query, no_location=True)), plus a small token-level probe so that the
line/column/value information produced by Lexer.create_token is fully observable.
"""
import gc
import hashlib
import json
import os
import random
from enum import Enum

import os as _os
from pathlib import Path as _Path


def _pristine_root(legacy):
    # 25 Nov 2026 path fix (same as the 23 Nov one): the card named an absolute baseline path. Use that path if
    # it exists, else the pristine baseline next to the tree under test, else the tree under test.
    if _os.path.isdir(legacy):
        return _Path(legacy)
    tree = _Path(_os.environ.get("PERFORMBENCH_TREE", "."))
    sib = tree.parent / "baseline"
    return sib if sib.is_dir() else tree



TARGET_MODULES = ["graphql.language.lexer", "graphql.language.ast"]   # diagnostic only

REPS = 8
FIXTURES = str(_pristine_root("cache/targets/graphql-python__graphql-core__lexer_create_token/baseline") / "tests/fixtures")

ERROR_SOURCES = [
    "{ a(b: 1.) }",
    "query {\n  field(arg: \"unterminated\n}",
    "\n\n   { x y: }",
    "{ f(a: \"\\u{110000}\") }",
    "fragment on on T { x }",
    "\r\n{\r\n  a\r\n  ~ }",
    "{ x(s: \"\"\"block\n  text\n\"\"\" n: 0xF) }",
    "# only a comment",
]


def _read(name):
    here = os.path.join(FIXTURES, name)
    with open(here, encoding="utf-8") as f:
        return f.read()


def setup():
    global parse, Lexer, Source, TokenKind, GraphQLSyntaxError, Node, Token
    from graphql import parse, GraphQLSyntaxError
    from graphql.language import Lexer, Source, TokenKind
    from graphql.language.ast import Node, Token
    run(make_inputs(0, split="dev"))
    # Stabilize paired timing by suppressing cyclic-collector pauses (the token
    # prev/next links make every parse cyclic garbage). Evaluator children are
    # short-lived; no collection is moved into normalize().
    gc.collect()
    gc.disable()


def _prefix(r):
    """Seed-dependent ignored prefix (newlines, indentation, comments) shifting lines/columns."""
    parts = []
    for _ in range(r.randint(1, 6)):
        parts.append(r.choice(["\n", "\r\n", "\r", " " * r.randint(1, 9), "\t", ",",
                               "# c%d\n" % r.randint(0, 999)]))
    return "".join(parts)


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    return {
        "large": _prefix(r) + _read("large_query.graphql"),
        "kitchen": _prefix(r) + _read("kitchen_sink.graphql"),
        "schema_kitchen": _prefix(r) + _read("schema_kitchen_sink.graphql"),
        "errors": [_prefix(r) + src for src in ERROR_SOURCES],
    }


def _tokens(body):
    lexer = Lexer(Source(body))
    out = []
    tok = lexer.token
    while True:
        out.append(tok)
        if tok.kind == TokenKind.EOF:
            break
        tok = lexer.advance()
    return out


def run(inputs):
    large = None
    for _ in range(REPS):
        large = parse(inputs["large"], no_location=True)
    kitchen_doc = parse(inputs["kitchen"])
    kitchen_tokens = _tokens(inputs["kitchen"])
    schema_tokens = _tokens(inputs["schema_kitchen"])
    errors = []
    for src in inputs["errors"]:
        try:
            errors.append(("ok", _tokens(src)))
        except GraphQLSyntaxError as e:
            errors.append(("err", e))
    return large, kitchen_doc, kitchen_tokens, schema_tokens, errors


def _tok(t):
    if t is None:
        return None
    return [type(t).__name__, type(t.kind).__name__, t.kind.value, t.start, t.end,
            t.line, t.column, type(t.value).__name__, t.value]


def _tok_chain(t):
    return [_tok(t), _tok(t.prev), _tok(t.next)]


def _flat(v, out):
    """Append a flat, type-tagged pre-order encoding of an AST value to out."""
    if isinstance(v, Node):
        out.append(type(v).__name__)
        for k in v.keys:
            if k == "loc":
                loc = v.loc
                out.append(None if loc is None else [
                    type(loc).__name__, loc.start, loc.end,
                    _tok(loc.start_token), _tok(loc.end_token)])
            else:
                out.append(k)
                _flat(getattr(v, k), out)
        out.append(")")
    elif isinstance(v, (tuple, list)):
        out.append(type(v).__name__)
        out.append(len(v))
        for x in v:
            _flat(x, out)
    elif isinstance(v, Enum):
        out.append([type(v).__name__, v.value])
    elif v is None or isinstance(v, (bool, int, float, str)):
        out.append(type(v).__name__)
        out.append(v)
    else:
        out.append([type(v).__name__, repr(v)])
    return out


def _val(v):
    flat = _flat(v, [])
    data = json.dumps(flat, separators=(",", ":")).encode()
    return {"items": len(flat), "sha256": hashlib.sha256(data).hexdigest()}


def normalize(out):
    large, kitchen_doc, kitchen_tokens, schema_tokens, errors = out
    errs = []
    for status, val in errors:
        if status == "ok":
            errs.append(["ok", [_tok_chain(t) for t in val]])
        else:
            errs.append(["err", type(val).__name__, val.message, list(val.positions or []),
                         [[l.line, l.column] for l in (val.locations or [])], str(val)])
    return {
        "large": _val(large),
        "kitchen_doc": _val(kitchen_doc),
        "kitchen_tokens": [_tok_chain(t) for t in kitchen_tokens],
        "schema_tokens": [_tok_chain(t) for t in schema_tokens],
        "errors": errs,
    }
