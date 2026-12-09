"""Workload for fasouto/termaid::_occupancy. Mirrors the repo benchmark
tests/test_corner_cases.py::TestStructuralEdgeCases::test_100_nodes_chain
(render a 100-node `graph LR` chain), plus the same chain top-down and a few
small fixture graphs (fan-out/fan-in, related/unrelated edges, self references,
subgraphs) so every branch of the occupancy split is checked for equality."""

TARGET_MODULES = ["termaid.routing.router"]   # diagnostic only

_FIXTURES = [
    "graph TD\n    A --> B & C & D\n",
    "graph TD\n    A & B & C --> D\n",
    "flowchart TD\n    A --> E\n    B --> E\n    C --> D\n    C --> E\n",
    "graph LR\n    A & B --> C & D\n",
    "flowchart TD\n  subgraph A\n    a1 --> r\n  end\n  subgraph B\n    c --> d\n  end\n  a1 --> c\n",
    "graph LR\n    A --> A & B\n",
    "graph LR\n    A --> B\n    B --> C\n    A --> C\n    B --> D\n    C --> D\n",
]


def setup():
    global target
    from termaid import render as target           # imported from the tree the parent selected
    run(make_inputs(0, split="dev"))              # warm caches outside the timed region


def make_inputs(seed, split="dev"):
    # seed 0 (dev) is exactly the benchmark's chain; other seeds/splits rename the nodes
    key = seed if split == "dev" else seed + 100_000
    prefix = "N" if key == 0 else f"S{key}N"
    chain = "-->".join(f"{prefix}{i}" for i in range(100))
    return [f"graph LR\n  {chain}", f"graph TD\n  {chain}"] + list(_FIXTURES)


def run(inputs):
    out = []
    for src in inputs:
        try:
            out.append(target(src))                # the production entry point only
        except Exception as e:                     # render() swallows errors itself; keep any leak observable
            out.append(e)
    return out


def normalize(out):
    res = []
    for o in out:
        if isinstance(o, BaseException):
            res.append(["exc", type(o).__name__, str(o)])
        else:
            res.append([type(o).__name__, o])
    return res
