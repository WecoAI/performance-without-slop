"""Workload for translate/translate::DialectStrings.strip_inline_comments_from_line.

Mirrors the intake benchmark (strip inline comments on .strings lines: mostly
plain ``"key" = "value";`` entries, plus real ``/* */`` comments and ``/*``
inside quotes) through the production entry point: parsing an OS X .strings
file, which calls the function once per entry line. A batch of small files
covering comment placement, escapes and unterminated comments is parsed
alongside so the parsed units and the re-serialized file are checked exactly.
"""
import gc
import random

TARGET_MODULES = ["translate.storage.properties"]   # diagnostic only

ENTRIES = 6000

EDGE_FILES = [
    '"k1" /* between key and equals */ = "v1";\n',
    '"k2" = /* between equals and value */ "v2";\n',
    '"k3" = "v3" /* after value */;\n',
    '"k4" = "v4"; /* after terminator */\n',
    '"k5" = "v5"; /* never closed\n',
    '"k6" /* one */ = /* two */ "v6" /* three */;\n',
    '"k7\\" /* not */" = "v7";\n',
    '"k8" = "a \\"quoted /* not a comment */\\" b";\n',
    '"k9"\t/* tab before */\t=\t"v9";\n',
    '"k10" = "v10/*" /* real */;\n',
    '"k11" = "v11 */ stray";\n',
    '"k12" /**/ = "v12";\n',
    '"k13" = "café 中文 /* é */" /* über */;\n',
    '"k14" = "trailing backslash \\\\";\n',
    '"k15" =  "spaces"   /* spaced */   ;\n',
    '"k16" = "v16" /* a */ /* b */;\n',
    '/* header comment */\n"k17" = "v17";\n\n/* second */\n"k18" /* x */ = "v18";\n',
    '/* multi\n   line */\n"k19" = "v19"; /* tail */\n',
    'unquoted /* c */ = value;\n',
    '"k20" = "v20" /* unterminated with "quote\n',
    '"k21" = "/";\n"k22" = "*";\n"k23" = "a/b*c";\n',
    '"k24" = "v24"/*tight*/;\n',
    '"k25" = "v25"; /*/ slash-star-slash */\n"k26" /*/ open */ = "v26";\n',
    'k27\\ /* esc space */ = v27;\n"k28" = "v28" \\/* esc slash */;\n',
    '"k29" = "v29"; /*/\n"k30" = "v30" \\"/* q */;\n',
    '',
]


def setup():
    global target
    from translate.storage.properties import stringsutf8file as target
    run(make_inputs(0, split="dev"))


def _entry(r, index):
    kind = r.randrange(40)
    if kind == 0:
        return (f'"key.item.{index}" /* engineer note {index} */ = '
                f'"Value {index} for the settings panel";\n')
    if kind == 1:
        return f'"key.item.{index}" = "Value with /* not a comment */ {index}";\n'
    if kind == 2:
        return f'"key.item.{index}" = "Say \\"hello\\" to item {index}";\n'
    if kind == 3:
        return f'/* Label for item {index} */\n"key.label.{index}" = "Label {index}";\n'
    return f'"key.section.{index}" = "Open document {index} and save your changes.";\n'


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    big = "".join(_entry(r, i) for i in range(ENTRIES))
    k = seed % len(EDGE_FILES)
    return [s.encode("utf-8") for s in [big] + EDGE_FILES[k:] + EDGE_FILES[:k]]


def _unit(u):
    return [u.name, u.source, u.target, u.getnotes(), u.missing, u.getid(),
            u.getlocations(), list(u.comments)]


def run(inputs):
    outs = []
    store = None
    for data in inputs:
        try:
            store = target.parsestring(data)
            outs.append(("ok", repr([_unit(u) for u in store.units]), bytes(store)))
        except Exception as e:  # noqa: BLE001 - errors are part of the observable result
            outs.append(("err", type(e).__name__, str(e)))
    # Parsed stores are reference cycles; reclaim them here so cyclic-GC cost lands
    # deterministically in every sample instead of at random points.
    store = None
    gc.collect()
    return outs


def normalize(out):
    res = []
    for o in out:
        if o[0] == "ok":
            res.append(["ok", o[1], o[2].decode("utf-8", "surrogateescape")])
        else:
            res.append(list(o))
    return res
