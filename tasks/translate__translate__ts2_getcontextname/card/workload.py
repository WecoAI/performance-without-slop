"""Workload for translate/translate::tsunit.getcontextname.

Mirrors tests/translate/storage/test_ts2.py: parse Qt TS 2.x files with tsfile
(tsfile.addunit calls tsunit.getcontextname once per message) and read the
context/id of every unit. The bulk is one large lupdate-style context, plus
several contexts and edge cases (comment or non-name nodes before <name>,
<name> after the messages, empty <name/>, messages directly under <TS>,
units detached from a store, contexts without <name>).
"""

TARGET_MODULES = ["translate.storage.ts2"]  # diagnostic only

BIG_MESSAGES = 1500
BIG_FILES = 8


def _message(index, extra=""):
    return (
        "<message>\n"
        f'<location filename="src/mainwindow.cpp" line="{index}"/>\n'
        f"<source>Save changes to document {index}</source>\n"
        f"{extra}"
        f"<translation>Enregistrer le document {index}</translation>\n"
        "</message>\n"
    )


def _head(lang="fr_FR"):
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n'
        f'<TS version="2.1" language="{lang}">\n'
    )


def _big(seed, n):
    chunks = [_head(), "<context>\n<name>MainWindow</name>\n"]
    for index in range(n):
        extra = ""
        if (index + seed) % 97 == 0:
            extra = f"<comment>disambig {index}</comment>\n"
        chunks.append(_message(index, extra))
    chunks.append("</context>\n</TS>\n")
    return "".join(chunks).encode()


def _multi(seed):
    chunks = [_head("de_DE")]
    for c in range(12):
        chunks.append(f"<context>\n<name>Dialog{c + seed}</name>\n")
        if c % 3 == 0:
            chunks.append("<comment>context comment</comment>\n")
        for m in range(40):
            chunks.append(_message(c * 100 + m))
        chunks.append("</context>\n")
    # duplicate context name: units belong to the second node
    chunks.append("<context>\n<name>Dialog" + str(seed) + "</name>\n")
    chunks.append(_message(9999))
    chunks.append("</context>\n</TS>\n")
    return "".join(chunks).encode()


def _edge():
    return (
        _head()
        + "<context>\n<!-- generated --><?pi data?>\n<name>Commented</name>\n"
        + _message(1)
        + "</context>\n"
        + "<context>\n<comment>before name</comment>\n<name>LateName</name>\n"
        + _message(2)
        + "</context>\n"
        + "<context>\n"
        + _message(3)
        + _message(4)
        + "<name>AfterMessages</name>\n</context>\n"
        + "<context>\n<name></name>\n"
        + _message(5)
        + "</context>\n"
        + "<context>\n<name>  spaced &amp; escaped  </name>\n"
        + _message(6)
        + _message(7, '<message id="x"/>')
        + "</context>\n"
        + '<message id="toplevel">\n<source>Top level</source>\n'
        + "<translation>Haut</translation>\n</message>\n"
        + "</TS>\n"
    ).encode()


def setup():
    global ts2, etree, BytesIO
    from io import BytesIO

    from lxml import etree

    from translate.storage import ts2

    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    if split != "dev":
        seed += 100_000
    seed %= 1000
    big = [_big(seed * BIG_FILES + k, BIG_MESSAGES) for k in range(BIG_FILES)]
    return {"files": [*big, _multi(seed), _edge()], "seed": seed}


def _call(fn):
    try:
        value = fn()
    except Exception as exc:  # noqa: BLE001
        return ["exc", type(exc).__name__, str(exc)]
    return ["ok", type(value).__name__, value]


def _detached(seed):
    out = []
    unit = ts2.tsunit(f"Detached {seed}")
    out.append(_call(unit.getcontextname))
    unit.setcontext(f"Ctx{seed}")
    out.append(_call(unit.getcontextname))
    out.append(_call(unit.getcontext))
    unit.setcontext("")
    out.append(_call(unit.getcontextname))
    # context element without <name>, with an empty <name/>, with a namespaced name
    for build in (
        lambda: etree.Element("context"),
        lambda: _with_child(etree.Element("context"), "name", None),
        lambda: _with_child(etree.Element("context"), "{urn:x}name", "ns"),
        lambda: _with_child(etree.Element("context"), "comment", "c"),
    ):
        parent = build()
        u = ts2.tsunit(f"in parent {seed}")
        parent.append(u.xmlelement)
        out.append(_call(u.getcontextname))
        out.append(_call(u.getcontext))
    # store built from scratch through addunit
    store = ts2.tsfile()
    for i in range(30):
        u = ts2.tsunit(f"new {i}")
        store.addunit(u, contextname=f"Gen{i % 4}")
        out.append(_call(u.getcontextname))
    return out


def _with_child(parent, tag, text):
    child = etree.SubElement(parent, tag)
    if text is not None:
        child.text = text
    return parent


def run(inputs):
    result = []
    for data in inputs["files"]:
        try:
            store = ts2.tsfile(BytesIO(data))
        except Exception as exc:  # noqa: BLE001
            result.append(["exc", type(exc).__name__, str(exc)])
            continue
        units = [
            [
                _call(u.getcontextname),
                _call(u.getcontext),
                _call(u.getid),
                u.source,
                u.target,
            ]
            for u in store.units
        ]
        result.append(
            {
                "contexts": [str(k) for k in store._context_nodes],
                "current": store._contextname,
                "units": units,
                "out": _call(lambda: bytes(store).decode()),
            }
        )
    result.append(_detached(inputs["seed"]))
    return result


def normalize(out):
    return out
