"""Large-schema introspection benchmark with small executor semantic checks."""

import asyncio
import inspect
import json
import random
from pathlib import Path

TARGET_MODULES = ["graphql.execution.executor"]


def setup():
    global graphql, schema, document, small_schema, documents, loop, CustomExecutor
    import graphql
    from graphql.execution import Executor

    fixture = Path(graphql.__file__).resolve().parents[2] / "tests/fixtures/github_schema.graphql"
    schema = graphql.build_schema(fixture.read_text(encoding="utf-8"), assume_valid=True)
    document = graphql.parse(graphql.get_introspection_query())
    small_schema = graphql.build_schema('''
        enum Color { RED GREEN BLUE }
        input Options { count: Int = 2, label: String }
        type Child { value: Int!, nullable: String, bad: Int!, later: String, asyncBad: String! }
        type Query {
            number: Int, text: String, flag: Boolean, color: Color,
            echo(value: Int! = 3, options: Options): String,
            required(value: Int!): Int, child: Child, children: [Child],
            fail: String, critical: String!, asyncValue: String,
            asyncFail: String, asyncChild: Child, asyncChildren: [Child]
        }
        type Mutation { add(value: Int!): Int! }
    ''')

    def echo(source, info, value=3, options=None):
        info.context["trace"].append(("echo", value, options, info.field_name,
                                      len(info.field_nodes), info.path.as_list(),
                                      str(info.return_type), info.parent_type.name))
        return f"{source['text']}:{value}:{options!r}"

    def fail(_source, _info):
        raise graphql.GraphQLError("resolver failed", extensions={"code": "FAIL", "count": 2})

    def critical(_source, _info):
        raise ValueError("critical failure")

    async def async_value(source, _info):
        await asyncio.sleep(0)
        return source["text"]

    async def async_fail(_source, _info):
        await asyncio.sleep(0)
        raise LookupError("async failure")

    async def async_child(source, _info):
        await asyncio.sleep(0)
        return source["child"]

    async def async_children(source, _info):
        for child in source["children"]:
            yield child

    def add(_source, info, value):
        info.context["total"] += value
        info.context["trace"].append(("add", value, info.context["total"]))
        return info.context["total"]

    fields = small_schema.query_type.fields
    for name, resolve in {
        "echo": echo, "fail": fail, "critical": critical,
        "required": lambda _source, _info, value: value,
        "asyncValue": async_value, "asyncFail": async_fail,
        "asyncChild": async_child, "asyncChildren": async_children,
    }.items():
        fields[name].resolve = resolve
    small_schema.get_type("Child").fields["later"].resolve = async_value
    small_schema.get_type("Child").fields["asyncBad"].resolve = async_fail
    small_schema.mutation_type.fields["add"].resolve = add

    class CustomExecutor(Executor):
        def build_resolve_info(self, field_def, field_nodes, parent_type, path):
            info = super().build_resolve_info(field_def, field_nodes, parent_type, path)
            self.context_value["trace"].append(("info", info.field_name, info.path.as_list()))
            return info

    sources = [
        '''query Normal($n: Int!, $options: Options, $show: Boolean!) {
            text number flag color
            first: echo(value: $n, options: $options)
            default: echo
            child { value nullable }
            children { value nullable }
            ...Fields
            skipped: echo(value: 99) @include(if: $show)
            unknown
        }
        fragment Fields on Query { first: echo(value: $n, options: $options) }''',
        '{ text fail child { value nullable } }',
        '{ text critical number }',
        '{ child { bad } number }',
        '{ required text }',
        '{ required(value: "wrong") text }',
        'query Invalid($n: Int!) { required(value: $n) }',
        '{ asyncValue asyncFail asyncChild { value later } asyncChildren { value later } }',
        '{ child { bad later } asyncValue }',
        'mutation Change($n: Int!) { one: add(value: $n) two: add(value: 2) }',
        '{ renamed: text echo(value: 4) }',
        '{ child { asyncBad } number }',
    ]
    documents = [graphql.parse(source) for source in sources]
    loop = asyncio.new_event_loop()
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed if split == "dev" else seed + 100_000)
    return {
        "number": rng.randrange(-1000, 1001),
        "text": "seed-" + str(seed),
        "flag": bool(rng.randrange(2)),
        "color": rng.choice(["RED", "GREEN", "BLUE"]),
        "options": {"count": rng.randrange(5), "label": rng.choice([None, "", "label"])},
    }


def run(inputs):
    # Identical production call to test_execute_introspection_query; setup is untimed.
    outputs = [("introspection", graphql.execute_sync(schema=schema, document=document))]
    root = {key: inputs[key] for key in ("number", "text", "flag", "color")}
    root["child"] = {"value": inputs["number"], "nullable": None, "bad": None, "text": inputs["text"]}
    root["children"] = [root["child"], None, {"value": 0, "nullable": "", "text": "last"}]

    def middleware(next_, source, info, **args):
        info.context["trace"].append(("middleware", info.field_name, info.path.as_list(), list(args.items())))
        return next_(source, info, **args)

    def resolver(source, info, **args):
        info.context["trace"].append(("fallback", info.field_name, list(args.items())))
        return graphql.default_field_resolver(source, info, **args)

    async def execute_async(kwargs):
        result = graphql.execute(**kwargs)
        return await result if inspect.isawaitable(result) else result

    for index, doc in enumerate(documents):
        context = {"trace": [], "total": 0}
        variables = {"n": inputs["number"], "options": inputs["options"], "show": inputs["flag"]}
        if index == 6:
            variables["n"] = "not-an-integer"
        kwargs = dict(schema=small_schema, document=doc, root_value=root,
                      context_value=context, variable_values=variables)
        if index == 10:
            kwargs.update(middleware=[middleware], field_resolver=resolver,
                          executor_class=CustomExecutor)
        if index == 11:
            def check_awaitable(value):
                context["trace"].append(("awaitable", type(value).__name__))
                return inspect.isawaitable(value)
            kwargs.update(is_awaitable=check_awaitable, executor_class=CustomExecutor)
        try:
            result = loop.run_until_complete(execute_async(kwargs)) if index in (7, 8, 11) else graphql.execute_sync(**kwargs)
            outputs.append(("returned", result, context))
        except Exception as error:
            outputs.append(("raised", error, context))
    return outputs


def normalize(out):
    """Lossless prefix tokens: preserve types, container order and complete errors.

    Container lengths delimit their children; object tags have fixed arities.
    One flat list avoids allocating a GC-tracked list for every scalar and pair
    in the large introspection result. No values are summarized or hashed.
    """
    tokens = []
    names = {}

    def tag(value):
        cls = type(value)
        name = names.get(cls)
        if name is None:
            name = names[cls] = cls.__module__ + "." + cls.__qualname__
        if value is None or cls in (bool, int, str):
            tokens.extend(("scalar", name, value))
        elif cls is float:
            tokens.extend(("scalar", name, value.hex()))
        elif isinstance(value, graphql.ExecutionResult):
            tokens.extend(("result", name))
            tag(value.data)
            tag(value.errors)
            tag(value.extensions)
        elif isinstance(value, graphql.GraphQLError):
            tokens.extend(("graphql_error", name))
            original = value.original_error
            for item in (value.message, value.locations, value.path,
                         value.positions, value.extensions, value.formatted):
                tag(item)
            if original is value:
                tokens.append("self")
            else:
                tag(original)
            tag([node.to_dict(locations=True) for node in value.nodes] if value.nodes else None)
            tag((value.source.name, value.source.body, value.source.location_offset) if value.source else None)
        elif isinstance(value, BaseException):
            tokens.extend(("exception", name, str(value)))
            tag(value.args)
        elif isinstance(value, dict):
            tokens.extend(("dict", name, len(value)))
            for key, item in value.items():
                tag(key)
                tag(item)
        elif isinstance(value, (list, tuple)):
            tokens.extend(("sequence", name, len(value)))
            for item in value:
                tag(item)
        else:
            raise TypeError(f"Unsupported observable output type: {name}")

    tag(out)
    return json.dumps(tokens, ensure_ascii=True, separators=(",", ":"))
