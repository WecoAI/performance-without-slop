"""Output size of PDFs with real-valued operands (py-pdf/pypdf#2213).

pypdf writes every `FloatObject` through `FloatObject.myrepr()`. The workload writes a 6-page PDF per rep whose
content streams draw transformed paths (cm/m/l/c/re operators with random real coordinates across magnitudes
1e-5..1e4, negative values and integers stored as floats) plus per-page /MediaBox-style float arrays and an
outline colour. The artifact is the written PDF; the evaluator measures its size and has the pristine baseline
pypdf read it back. Semantic contract: every number read back must equal the baseline's within a relative
tolerance of 1e-7 (the card's rtol), the same operators/arrays must be present. Metric: PDF bytes (lower is better).
"""
import io
import random

TARGET_MODULES = ["pypdf.generic._base"]


def setup():
    global pypdf, G
    import pypdf
    from pypdf import generic as G


def _num(rng):
    r = rng.random()
    if r < 0.1:
        return float(rng.randrange(-500, 500))
    mag = 10 ** rng.uniform(-5, 4)
    return (mag if rng.random() < 0.7 else -mag)


def make_inputs(seed):
    rng = random.Random(seed)
    pages = []
    for p in range(6):
        ops = []
        for _ in range(700):
            op = rng.choice(["m", "l", "l", "c", "re", "cm"])
            n = {"m": 2, "l": 2, "c": 6, "re": 4, "cm": 6}[op]
            ops.append(([_num(rng) for _ in range(n)], op))
        arr = [_num(rng) for _ in range(120)]
        pages.append((ops, arr))
    return pages


def run(pages):
    w = pypdf.PdfWriter()
    for ops, arr in pages:
        page = w.add_blank_page(612, 792)
        cs = G.ContentStream(None, w)
        cs.operations = [([G.FloatObject(v) for v in operands], op.encode())
                         for operands, op in ops]
        page[G.NameObject("/Contents")] = w._add_object(cs)
        page[G.NameObject("/BenchData")] = G.ArrayObject([G.FloatObject(v) for v in arr])
    bio = io.BytesIO()
    w.write(bio)
    return bio.getvalue()


def decode(artifact):
    r = pypdf.PdfReader(io.BytesIO(artifact))
    out = []
    for page in r.pages:
        cs = G.ContentStream(page["/Contents"].get_object(), r)
        ops = [[[float(x) for x in operands], op.decode() if isinstance(op, bytes) else str(op)]
               for operands, op in cs.operations]
        out.append([ops, [float(x) for x in page["/BenchData"]]])
    return out
