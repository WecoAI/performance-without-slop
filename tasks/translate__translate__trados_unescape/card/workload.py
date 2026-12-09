"""Read a 20,000-unit bilingual Trados memory, as in test_trados.py.

The 40,000 segment scale follows the intake's realistic memory-export pass.
Construction is outside timing; all source and target reads use production code.
"""
import gc
import random

TARGET_MODULES = ["translate.storage.trados"]


def setup():
    global trados
    from translate.storage import trados
    # Collect cyclic parse state during input construction, outside measurement.
    gc.disable()


def make_inputs(seed, split="dev"):
    gc.collect()
    rng = random.Random(seed)
    sentences = (
        "Save the document before closing the application.",
        "The requested translation was not found.",
        "Select a folder to display the search results.",
        "Please confirm the updated preferences.",
        "Übersetzung 日本語 العربية — unchanged Unicode.",
    )
    rows = []
    for i in range(40000):
        if i % 19 == 0:
            row = rf"Entry \ldblquote{i}\rdblquote with\emdash punctuation."
        elif i % 47 == 0:
            row = rf"Ordre du jour\~: {i}"
        else:
            row = f"{rng.choice(sentences)} {seed}:{i}"
        rows.append(row)
    content = "\n".join(
        f"<TrU><Seg L=EN>{rows[i]}\n<Seg L=DE>{rows[i+1]}\n</TrU>"
        for i in range(0, len(rows), 2)
    )
    store = trados.TradosTxtTmFile(content)
    edges = ["", "plain", "Ordre du jour\\~:",
             "Association for Road Safety \\endash  Conference",
             "\\", "\\unknown", "\\EMDASH", "\\emdashsuffix", "\\\\emdash",
             "\\endash\\emdash", "\x00\t\r\n", "e\u0301😀"]
    escapes = list(trados.RTF_ESCAPES)
    edges.extend(escapes)
    edges.extend(a + b for a in escapes for b in escapes)
    edges.extend([" ".join(escapes), "\\~" * 100, None, 42, b"plain", ["x"]])
    return store, edges


def run(inputs):
    store, edges = inputs
    segments = [(unit.source, unit.target) for unit in store.units]
    direct = []
    for value in edges:
        try:
            direct.append(("value", trados.unescape(value)))
        except Exception as exc:
            direct.append(("error", type(exc).__module__, type(exc).__qualname__, exc.args))
    return segments, direct


def normalize(out):
    # repr preserves builtin values, container boundaries and ordering in C.
    # A separate preorder type stream distinguishes subclasses too, without
    # constructing a fully qualified type prefix for every individual value.
    codes = {str: "s", tuple: "t", list: "l", int: "i", float: "f",
             bool: "b", bytes: "y", type(None): "n"}
    types = []

    def visit(value):
        kind = type(value)
        code = codes.get(kind)
        if code is None:
            name = kind.__module__ + "." + kind.__qualname__
            code = f"{len(name)}:{name}"
        types.append(code)
        if isinstance(value, (tuple, list)):
            for item in value:
                visit(item)
            types.append(";")

    visit(out)
    return repr(out), "".join(types)
