"""Parallel AST traversal: repository benchmark plus observable semantic probes."""
from dataclasses import replace
import base64
import gc
import io
import pickle
from pathlib import Path
import random

TARGET_MODULES = ["graphql.language.visitor"]


def setup():
    global gql, schema, fixtures, DummyVisitor
    import graphql as gql

    fixtures = Path(gql.__file__).resolve().parents[2] / "tests" / "fixtures"
    schema = gql.parse((fixtures / "github_schema.graphql").read_text())

    class DummyVisitor(gql.Visitor):
        @staticmethod
        def enter(*args):
            pass

        @staticmethod
        def leave(*args):
            pass

    global Recorder, EnterOnly, LeaveOnly
    class Recorder(gql.Visitor):
        def __init__(self, events, label, mode, action, phase, seed, active=False):
            super().__init__()
            self.label = label
            self.active = active
            self.events = events
            self.mode, self.action, self.phase, self.seed = mode, action, phase, seed

        def record(self, when, node, key, parent, path, ancestors):
            self.events.append((self.label, when, node, key, parent,
                           tuple(path), tuple(ancestors),
                           parent is None or (parent[key] is node if isinstance(parent, (list, tuple))
                                              else getattr(parent, key) is node)))
            if not self.active or when != self.phase:
                return None
            if node.kind == "field" and getattr(node.name, "value", None) == "field":
                if self.mode == "action":
                    return self.action
                if self.mode == "replace":
                    return replace(node, name=gql.NameNode(value="changed"))
                if self.mode == "error":
                    raise ValueError("callback failure", self.seed % 17, when)
            if self.mode == "scalar" and node.kind == "name" and node.value == "x":
                return self.action
            return None

        def enter(self, *args):
            return self.record("enter", *args)

        def leave(self, *args):
            return self.record("leave", *args)

    class EnterOnly(gql.Visitor):
        def __init__(self, events, mode):
            super().__init__()
            self.events, self.mode = events, mode

        def enter_field(self, *args):
            self.events.append(("enter_only", args[0], tuple(args[3])))
            if self.mode == "missing":
                return gql.SKIP
            return None

    class LeaveOnly(gql.Visitor):
        def __init__(self, events):
            super().__init__()
            self.events = events

        def leave_field(self, *args):
            self.events.append(("leave_only", args[0], tuple(args[3])))

    # The repo benchmark reuses this visitor and its dispatch cache.
    global benchmark_visitor
    benchmark_visitor = gql.ParallelVisitor([DummyVisitor()] * 25)
    gql.visit(schema, benchmark_visitor)
    gc.collect()
    gc.disable()


def make_inputs(seed, split="dev"):
    # Collect visitor closure cycles before timing, keeping semantic tracing from
    # introducing unrelated, irregular full-heap collections into visit().
    gc.collect()
    rng = random.Random(seed)
    names = ["a", "b", "c", "d"]
    rng.shuffle(names)
    query = "query Q($v: Int = 2) { " + " ".join(
        f'{name}: field(arg: $v) {{ x y z }}' for name in names
    ) + ' tail(arg: {key: [1, 2.5, true, null, "s"]}) ...F } fragment F on Thing { end }'
    return {
        "query": gql.parse(query),
        "sink": gql.parse((fixtures / "kitchen_sink.graphql").read_text()),
        "sdl": gql.parse((fixtures / "schema_kitchen_sink.graphql").read_text()),
        "seed": seed,
    }


def probe(root, mode, action, phase, seed):
    events = []

    def recorder(label, active=False):
        return Recorder(events, label, mode, action, phase, seed, active)

    first = recorder("first", True)
    visitors = [gql.Visitor(), first, EnterOnly(events, mode), recorder("second"), LeaveOnly(events)]
    if mode == "duplicate":
        visitors = [first, first, recorder("last")]
    elif mode == "empty":
        visitors = []
    elif mode == "inert":
        visitors = [gql.Visitor()] * 3
    elif mode == "nested":
        visitors = [gql.ParallelVisitor(visitors), recorder("outer")]
    parallel = gql.ParallelVisitor(visitors)
    results = []
    # Reuse exercises persistent BREAK state and clearing SKIP at the matching node.
    for _ in range(2):
        try:
            result = gql.visit(root, parallel)
            results.append(("return", result, result is root))
        except Exception as exc:
            results.append(("raise", type(exc).__module__, type(exc).__qualname__, exc.args, str(exc)))
        results.append(("skipping", tuple(parallel.skipping)))
    return results, events, root


def run(inputs):
    # Keep the benchmark's 25 identical no-op visitors and original schema fixture.
    result = gql.visit(schema, benchmark_visitor)
    outputs = [("benchmark", result, result is schema, tuple(benchmark_visitor.skipping))]
    root = inputs["query"]
    for phase in ("enter", "leave"):
        for action in (None, gql.SKIP, False, gql.BREAK, True, gql.REMOVE, Ellipsis):
            outputs.append(probe(root, "action", action, phase, inputs["seed"]))
        for action in (0, 1, "", "replacement"):
            outputs.append(probe(root, "scalar", action, phase, inputs["seed"]))
        for mode in ("replace", "error", "missing", "duplicate", "empty", "inert", "nested"):
            outputs.append(probe(root, mode, None, phase, inputs["seed"]))
    for key in ("sink", "sdl"):
        outputs.append(probe(inputs[key], "record", None, "leave", inputs["seed"]))
    return outputs


def normalize(out):
    """Encode the complete result graph, with types, order, values and sharing.

    Pickle captures AST dataclass fields, locations, sources, tuples, enums and
    exception records. Tokens normally omit their linked-list edges when pickled;
    persistent references plus a flat token table retain those edges too, without
    recursive traversal of the entire source token chain. No data is unpickled.
    """
    from graphql.language import Token

    tokens, token_ids = [], {}

    class ResultPickler(pickle.Pickler):
        def persistent_id(self, obj):
            if isinstance(obj, Token):
                ident = id(obj)
                if ident not in token_ids:
                    token_ids[ident] = len(tokens)
                    tokens.append(obj)
                return ("Token", token_ids[ident])
            return None

    buffer = io.BytesIO()
    encoder = ResultPickler(buffer, protocol=5)
    encoder.dump(out)
    index = 0
    while index < len(tokens):
        token = tokens[index]
        encoder.dump((type(token), tuple(getattr(token, key) for key in token.__slots__)))
        index += 1
    return {"result_graph_pickle_base64": base64.b64encode(buffer.getvalue()).decode()}
