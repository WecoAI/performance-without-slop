"""Brace-format test semantics exercised over a large localization catalog."""
import random
import re

TARGET_MODULES = ["translate.filters.checks.standard"]


def setup():
    global checker
    from translate.filters.checks import StandardChecker
    checker = StandardChecker()


def make_inputs(seed, split="dev"):
    rng = random.Random(seed)
    # Anonymous, named, reordered, missing, extra and mixed cases from test_format.
    cases = [
        ("String {} and number {}", "String {} en nommer {}"),
        ("String {1}", "Nommer {} en string {}"),
        ("String {1} and number {0}", "Nommer {0} en string {1}"),
        ("String {}, {}", "String {}"),
        ("String {}", "String {} en nommer {}"),
        ("String {}", "Nommer {1}"), ("String {0}", "Nommer {1}"),
        ("String {0} {}", "Nommer {1}"),
        ("String {str} and number {num}", "Nommer {num} en string {str}"),
        ("String {str} and number {num}", "Nommer {num} en string %s"),
        ("String {str} and number {num}", "Nommer {onbekend} en string {str}"),
    ]
    # Include malformed and escaped syntax: regex semantics intentionally differ
    # from string.Formatter. Multiple messages and their order are observable.
    fragments = ["", "{", "}", "{{", "}}", "{{x}}", "{{{x}}}", "{}",
                 "{0}", "{00}", "{1}", "{9}", "{0012}", "{x}", "{y}",
                 "{z}", "{x!r}", "{x:02d}", "{x.y}", "{x[0]}", "{١}",
                 "{²}", "{ x }", "{\n}", "{a{b}", "{{}", "{}}", "{0}{1}{}"]
    cases.extend((a, b) for a in fragments for b in fragments)
    for _ in range(300):
        cases.append(tuple(" / ".join(rng.choices(fragments, k=rng.randrange(1, 5))) for _ in range(2)))
    # One pass over 16,000 UI messages, with one eighth containing placeholders.
    # Distinct prose prevents an exact repeated-input cache from being useful.
    rows = []
    for i in range(16000):
        n = rng.randrange(1000000)
        if i % 8:
            rows.append((f"Open document {i} version {n} and save changes.",
                         f"Ouvrir le document {i} version {n} et enregistrer."))
        else:
            name = "user" if i % 16 == 0 else "name"
            rows.append((f"Document {i}: Hello {{name}}, {{count}} messages ({n}).",
                         f"Document {i}: Bonjour {{{name}}}, {{count}} messages ({n})."))
    # Set iteration in upstream messages is process-randomized. Keep at most
    # one extra name per side, without sorting or weakening output comparison.
    def names(text):
        fields = re.findall(r"{[^}]*}", re.sub(r"{{|}}", "", text))
        return {v for v in fields if not re.match(r"^{[0-9]*}$", v)}
    cases = [(a, b) for a, b in cases
             if len(names(a) - names(b)) <= 1 and len(names(b) - names(a)) <= 1]
    rows.extend(cases)
    return rows


def run(inputs):
    results = []
    for source, target in inputs:
        try:
            results.append(checker.pythonbraceformat(source, target))
        except Exception as exc:
            results.append(("exception", type(exc).__module__, type(exc).__qualname__,
                            exc.args, str(exc), vars(exc)))
    return results


def normalize(out):
    # A lossless typed value graph: repeated values share a node, while ordered
    # child references preserve every occurrence. This avoids allocating and
    # serializing repeated exception trees after the timed region. The tables
    # are local to this call; nothing is cached between workload executions.
    nodes = []
    known = {}
    kinds = {}

    def encode(value):
        cls = type(value)
        kind = kinds.get(cls)
        if kind is None:
            kind = cls.__module__ + "." + cls.__qualname__
            kinds[cls] = kind
        if isinstance(value, (tuple, list)):
            category = "sequence"
            payload = tuple(encode(item) for item in value)
        elif isinstance(value, dict):
            category = "mapping"
            payload = tuple((encode(k), encode(v)) for k, v in value.items())
        elif isinstance(value, float):
            category = "float"
            payload = value.hex()
        else:
            category = "scalar"
            payload = value
        key = (kind, category, payload)
        node = known.get(key)
        if node is None:
            node = len(nodes)
            known[key] = node
            nodes.append([kind, category, payload])
        return node

    root = encode(out)
    return [root, nodes]
