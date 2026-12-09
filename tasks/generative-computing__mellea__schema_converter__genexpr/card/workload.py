"""Workload for generative-computing/mellea::<genexpr> in cli/serve/schema_converter.py.

Mirrors test/cli/test_serve_responses.py::TestResponsesEndpointNonStreaming::
test_format_json_schema_invalid_returns_400: a Responses API request whose
json_schema format contains a recursive local $ref goes through the real
endpoint (make_responses_endpoint -> json_schema_to_pydantic) and must come
back as an HTTP 400.  A few small valid schemas are also converted directly so
generated model names / shapes (which go through _sanitize_model_name) are
pinned exactly.
"""
import asyncio
import gc
import random

TARGET_MODULES = ["cli.serve.schema_converter"]   # diagnostic only

_NAME_CHARS = "abcXYZ019_-. :/éßΩ٣²"


def setup():
    global endpoint, ResponseRequest, ResponseFormat, json_schema_to_pydantic
    from unittest.mock import Mock

    from cli.serve.app import make_responses_endpoint
    from cli.serve.models import ResponseFormat, ResponseRequest
    from cli.serve.schema_converter import json_schema_to_pydantic

    module = Mock()
    module.__name__ = "test_responses_module"
    endpoint = make_responses_endpoint(module)
    run(make_inputs(0, split="dev"))
    # Move import-time objects (pydantic, fastapi, ...) out of the GC's view and
    # stop automatic collections: the child keeps every rep's generated pydantic
    # models alive until normalize, so collections otherwise land at random
    # points of the timed region and add a 20-30% tail to fast candidates.
    gc.collect()
    gc.freeze()
    gc.disable()


def _name(r, n):
    return "".join(r.choice(_NAME_CHARS) for _ in range(n))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    invalid = []
    for i in range(1):
        # Fixed lengths: the recursive expansion cost grows with the model name
        # and property name lengths, so only their characters vary per seed.
        node = r.choice(["Node", "Tree", "Item"]) + str(r.randrange(10, 100))
        prop = r.choice(["child", "next_", "sub-n", "kid.x"])
        defs_kw = r.choice(["definitions", "$defs"])
        invalid.append({
            "name": r.choice(["Invalid.", "Bad.Sche", _name(r, 8)]),
            "schema": {
                "$ref": f"#/{defs_kw}/{node}",
                defs_kw: {
                    node: {
                        "type": "object",
                        "properties": {prop: {"$ref": f"#/{defs_kw}/{node}"}},
                    }
                },
            },
            "strict": True,
        })
    valid = []
    for i in range(3):
        inner = {
            "type": "object",
            "properties": {
                _name(r, 4) + "a": {"type": "string"},
                "n": {"type": ["integer", "null"]},
            },
            "required": ["n"],
            "additionalProperties": r.choice([True, False]),
        }
        valid.append((
            {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    _name(r, 5) + "x": inner,
                    "items": {"type": "array", "items": dict(inner)},
                    "choice": {"anyOf": [{"type": "integer"}, dict(inner)]},
                },
                "required": ["title"],
            },
            _name(r, r.randrange(0, 12)),
        ))
    valid.extend(_ref_schemas(r))
    return {"invalid": invalid, "valid": valid}


def _ref_schemas(r):
    """Valid (non-recursive) local $ref usages; pins that reuse is not mistaken for recursion."""
    out = []
    for defs_kw in ("$defs", "definitions"):
        p = lambda k: f"#/{defs_kw}/{k}"
        a, b, c, d = (r.choice(["A", "Leaf", "x-y"]) + _name(r, 3) + str(i)
                      for i in range(4))
        f1, f2 = _name(r, 3) + "p", _name(r, 3) + "q"
        defs = {
            # C is the shared leaf; B -> C; A -> B and C (diamond with chain A->B->C).
            c: {"type": "object", "properties": {"v": {"type": "integer"}},
                "required": ["v"], "additionalProperties": r.choice([True, False])},
            b: {"type": "object", "properties": {"c": {"$ref": p(c)},
                                                  "s": {"type": "string"}}},
            a: {"type": "object", "properties": {"b": {"$ref": p(b)},
                                                  "c2": {"$ref": p(c)}},
                "required": ["b"]},
            d: {"type": "string", "enum": ["u", "w"]},
        }
        # (1) same $def from two sibling properties, (2) $ref in array items and
        # anyOf branch, (3) chain A->B->C, sibling keywords next to $ref.
        out.append(({
            "type": "object",
            defs_kw: defs,
            "properties": {
                f1: {"$ref": p(c)},
                f2: {"$ref": p(c)},
                "chain": {"$ref": p(a)},
                "lst": {"type": "array", "items": {"$ref": p(b)}},
                "alt": {"anyOf": [{"$ref": p(c)}, {"type": "string"}]},
                "kind": {"$ref": p(d)},
                "kinds": {"type": "array", "items": {"$ref": p(d)}},
                "both": {"allOf": [{"$ref": p(b)}, {"$ref": p(a)}]},
            },
            "required": [f1, "chain"],
        }, _name(r, r.randrange(0, 8))))
        # (4) top-level $ref to an object def.
        out.append(({"$ref": p(a), defs_kw: dict(defs)}, _name(r, 6)))
    return out


async def _call_all(reqs):
    out = []
    for req in reqs:
        out.append(await endpoint(req))
    return out


def run(inputs):
    reqs = [
        ResponseRequest(
            model="m",
            input="hi",
            format=ResponseFormat(type="json_schema", json_schema=js),
        )
        for js in inputs["invalid"]
    ]
    responses = asyncio.run(_call_all(reqs))
    results = [("http", type(resp).__name__, resp.status_code, bytes(resp.body))
               for resp in responses]
    for schema, name in inputs["valid"]:
        try:
            results.append(("model", json_schema_to_pydantic(schema, name)))
        except Exception as e:  # noqa: BLE001
            results.append(("error", type(e).__name__, str(e)))
    return results


def _model_shape(model):
    return {
        "name": model.__name__,
        "qualname": model.__qualname__,
        "config": {k: repr(v) for k, v in sorted(model.model_config.items())},
        "fields": [(k, repr(f.annotation), f.is_required(), repr(f.default))
                   for k, f in model.model_fields.items()],
        "json_schema": model.model_json_schema(),
    }


def normalize(out):
    norm = []
    for item in out:
        if item[0] == "http":
            _, cls, status, body = item
            norm.append(["http", cls, status, body.decode("utf-8")])
        elif item[0] == "model":
            norm.append(["model", _model_shape(item[1])])
        else:
            norm.append(list(item))
    return norm
