"""Workload for graphql-python/graphql-core::input_is_nested_too_deeply (execution/values.py).

Metric: peak traced Python allocations (tracemalloc, bytes), measured by the harness child
around run() in a fresh process (kind=peak_alloc_bytes). Mirrors the intake benchmark: one
variable holding a flat list of 50,000 ints under ``[Int]``, coerced through the production
entry point get_variable_values (which runs the depth check and then coerce_input_value). The
input list is built by make_inputs before tracing starts; the coerced result stays alive
while the peak is read, as it does during execution. Small edge cases (nesting at and around
the depth limit, input objects, wrappers, non-list values, custom scalars) pin the returned
bools and the errors of get_variable_values; they are tiny and do not move the peak.
"""

TARGET_MODULES = ["graphql.execution.values"]
WIDTH = 50_000

_SDL = """
scalar Json
input Node { child: Node, kids: [Node], leaf: Int, tags: [String!]!, json: Json }
input Pair { a: Int!, b: [Int] }
type Query {
  f(ids: [Int], node: Node, pairs: [Pair!], grid: [[Int]], json: Json, one: Int): Int
}
"""
_QUERY = (
    "query ($ids: [Int], $node: Node, $pairs: [Pair!], $grid: [[Int]], $json: Json, $one: Int)"
    " { f(ids: $ids, node: $node, pairs: $pairs, grid: $grid, json: $json, one: $one) }"
)


def _nest_list(depth, leaf=1):
    v = leaf
    for _ in range(depth):
        v = [v]
    return v


def _nest_obj(depth, key="child", leaf=None):
    v = {"leaf": 1} if leaf is None else leaf
    for _ in range(depth):
        v = {key: v}
    return v


def _nest_kids(depth):
    v = {"leaf": 1}
    for _ in range(depth):
        v = {"kids": [v]}
    return v


class _L(list):
    pass


class _D(dict):
    pass


def setup():
    global values, _schema, _defs, _direct, _var_cases, _limit
    from graphql import (GraphQLInt, GraphQLList, GraphQLNonNull, GraphQLScalarType,
                         build_schema, parse)
    from graphql.execution import values
    from graphql.language.parser import MAX_NESTING_DEPTH as _limit

    _schema = build_schema(_SDL)
    _defs = parse(_QUERY).definitions[0].variable_definitions
    node = _schema.type_map["Node"]
    pair = _schema.type_map["Pair"]
    json_t = _schema.type_map["Json"]
    int_list = GraphQLList(GraphQLInt)

    def list_type(depth, inner=GraphQLInt, non_null=False):
        t = inner
        for _ in range(depth):
            t = GraphQLList(GraphQLNonNull(t) if non_null else t)
        return GraphQLNonNull(t) if non_null else t

    n = _limit
    d = []  # (label, value, type) for direct calls
    d += [("int/1", 1, GraphQLInt), ("int/list", [1, 2], GraphQLInt),
          ("list/scalar", 1, int_list), ("list/[]", [], int_list), ("list/()", (), int_list),
          ("list/[1,2]", [1, 2], int_list), ("list/(1,2)", (1, 2), int_list),
          ("list/None", None, int_list), ("list/str", "abc", int_list),
          ("list/dict", {"a": 1}, int_list), ("list/set", {1, 2}, int_list),
          ("list/sub", _L([1, 2]), int_list), ("list/gen", range(3), int_list),
          ("list/nested-value", _nest_list(n + 50), int_list),
          ("nn-list", [1, None], GraphQLNonNull(GraphQLList(GraphQLNonNull(GraphQLInt))))]
    for depth in (n - 1, n, n + 1, n + 2):
        for nn in (False, True):
            t = list_type(depth, non_null=nn)
            tag = f"L{depth}{'!' if nn else ''}"
            d += [(tag + "/full", _nest_list(depth), t),
                  (tag + "/scalar", 1, t),
                  (tag + "/short", _nest_list(depth - 3), t),
                  (tag + "/over", _nest_list(depth + 3), t),
                  (tag + "/empty-inner", _nest_list(depth - 1, leaf=[]), t),
                  (tag + "/empty-mid", _nest_list(depth // 2, leaf=[]), t),
                  (tag + "/empty", [], t),
                  (tag + "/tuple", tuple(_nest_list(depth - 1)) if depth > 1 else (1,), t),
                  (tag + "/wide-first", [_nest_list(depth - 1), [], []], t),
                  (tag + "/wide-last", [[], [], _nest_list(depth - 1)], t),
                  (tag + "/wide-mid", [[], _nest_list(depth - 1), [], None, 7], t)]
    for depth in (0, 1, n - 1, n, n + 1, n + 2):
        tag = f"O{depth}"
        d += [(tag + "/child", _nest_obj(depth), node),
              (tag + "/child-nn", _nest_obj(depth), GraphQLNonNull(node)),
              (tag + "/child-none", _nest_obj(depth, leaf=None if depth else {"leaf": 1}), node),
              (tag + "/child-str", _nest_obj(depth, leaf="no object"), node),
              (tag + "/child-list", _nest_obj(depth, leaf=[{"leaf": 1}]), node),
              (tag + "/child-tags", _nest_obj(depth, leaf={"tags": ["a", "b"]}), node),
              (tag + "/child-empty-tags", _nest_obj(depth, leaf={"tags": []}), node),
              (tag + "/child-scalar-tags", _nest_obj(depth, leaf={"tags": "a"}), node),
              (tag + "/child-leaf", _nest_obj(depth, leaf={"leaf": [[1]]}), node),
              (tag + "/child-json", _nest_obj(depth, leaf={"json": _nest_list(n + 9)}), node),
              (tag + "/child-unknown", _nest_obj(depth, leaf={"nope": _nest_obj(n + 9)}), node),
              (tag + "/unknown-key", _nest_obj(depth, key="nope"), node),
              (tag + "/dict-sub", _D(_nest_obj(depth)), node),
              (tag + "/in-list", [_nest_obj(depth), {"leaf": 2}], GraphQLList(node)),
              (tag + "/in-list-last", [{"leaf": 2}, None, _nest_obj(depth)], GraphQLList(node))]
    for depth in (1, n // 2 - 1, n // 2, n // 2 + 1, n):
        tag = f"K{depth}"
        d += [(tag + "/kids", _nest_kids(depth), node),
              (tag + "/kids-in-list", [_nest_kids(depth)], GraphQLList(node)),
              (tag + "/kids-wide", {"kids": [{"leaf": 1}, _nest_kids(depth), {"leaf": 3}],
                                    "child": {"leaf": 4}, "tags": ["x"]}, node)]
    d += [("json/deep-list", _nest_list(n + 50), json_t),
          ("json/deep-obj", _nest_obj(n + 50), json_t),
          ("json/custom", _nest_obj(n + 50, key="a"), GraphQLScalarType("Json")),
          ("pair/ok", {"a": 1, "b": [1, 2]}, pair),
          ("pair/b-nested", {"a": 1, "b": _nest_list(n + 5)}, pair),
          ("pair/list", [{"a": 1, "b": [1]}, {"a": 2}, "x", None, 3], GraphQLList(GraphQLNonNull(pair))),
          ("pair/multi", {"b": [1], "a": 1, "c": 2}, pair)]
    _direct = d

    _var_cases = [
        ("ids-small", {"ids": [1, 2, 3]}),
        ("ids-scalar", {"ids": 5}),
        ("ids-bad", {"ids": [1, "x", 2.5]}),
        ("ids-nested", {"ids": [[1]]}),
        ("node-ok", {"node": _nest_obj(n - 1)}),
        ("node-limit", {"node": _nest_obj(n)}),
        ("node-deep", {"node": _nest_obj(n + 1)}),
        ("node-kids-deep", {"node": _nest_kids(n // 2 + 1)}),
        ("node-deep-then-ids", {"node": _nest_obj(n + 1), "ids": [1]}),
        ("ids-then-node-deep", {"ids": ["bad"], "node": _nest_obj(n + 1)}),
        ("pairs", {"pairs": [{"a": 1, "b": [1, 2]}, {"a": 2}]}),
        ("pairs-bad", {"pairs": [{"b": [1]}, None]}),
        ("grid", {"grid": [[1, 2], [], [3]]}),
        ("grid-scalar", {"grid": 1}),
        ("json-deep", {"json": _nest_list(n + 50)}),
        ("one", {"one": 1}),
        ("none", {}),
    ]
    for _, inp in _var_cases:           # warm imports / lazy caches outside the traced region
        _variables(inp)
    for _, v, t in _direct:
        values.input_is_nested_too_deeply(v, t)
    _variables({"ids": [1, 2, 3]})


def make_inputs(seed, split="dev"):
    # The benchmark's single fixed input; deterministic metric, no held-out split.
    return {"ids": list(range(WIDTH))}


def _variables(inputs):
    try:
        return values.get_variable_values(_schema, _defs, inputs)
    except BaseException as e:  # observable error behaviour
        return e


def _direct_call(v, t):
    try:
        return values.input_is_nested_too_deeply(v, t)
    except BaseException as e:
        return e


def run(inputs):
    out = [_variables(inputs)]
    out.append(_direct_call(inputs["ids"], _schema.query_type.fields["f"].args["ids"].type))
    out.extend(_variables(inp) for _, inp in _var_cases)
    out.extend(_direct_call(v, t) for _, v, t in _direct)
    return out


def _canon(o, depth=0):
    if isinstance(o, BaseException):
        from graphql import GraphQLError
        if isinstance(o, GraphQLError):
            return ["GraphQLError", o.message, [n.kind for n in o.nodes or []],
                    _canon(o.path), type(o.original_error).__name__]
        return ["exc", type(o).__name__, str(o)]
    if isinstance(o, bool) or o is None or isinstance(o, (int, float, str)):
        return [type(o).__name__, o]
    if depth > 12:
        return ["deep", type(o).__name__]
    if isinstance(o, tuple) and hasattr(o, "_fields"):
        return [type(o).__name__, [[f, _canon(getattr(o, f), depth + 1)] for f in o._fields]]
    if isinstance(o, (list, tuple)):
        return [type(o).__name__, [_canon(x, depth + 1) for x in o]]
    if isinstance(o, dict):
        return [type(o).__name__, [[_canon(k, depth + 1), _canon(v, depth + 1)] for k, v in o.items()]]
    return ["obj", type(o).__name__, str(o)]


def normalize(out):
    import hashlib
    big = out[0]
    if isinstance(big, tuple) and hasattr(big, "_fields"):
        ids = big.coerced.get("ids")
        src = big.sources["ids"].value if "ids" in big.sources else None
        h = hashlib.sha256(repr((type(ids).__name__, ids)).encode()).hexdigest()
        head = ["ok", type(big).__name__, list(big.coerced), list(big.sources),
                len(ids) if isinstance(ids, list) else None, h,
                type(src).__name__, len(src) if isinstance(src, list) else None]
    else:
        head = ["other", _canon(big)]
    labels = ["wide-direct"] + [l for l, _ in _var_cases] + [l for l, _, _ in _direct]
    return [head] + [[l, _canon(o)] for l, o in zip(labels, out[1:], strict=True)]


def validate(expected, got, inputs=None, seed=0, split="dev"):
    return got == expected


def evaluate_outputs(expected, got, inputs=None, seed=0, split="dev", expected_outputs=None):
    """The scalar is the parent-recorded tracemalloc peak (kind=peak_alloc_bytes), not anything
    in the outputs; this grader only reports exact-output agreement (1.0 = identical)."""
    return 1.0 if got == expected else 0.0
