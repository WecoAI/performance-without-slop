"""Reticle CSV export, mirroring TimeEndToEndWorkflowLabels.time_write_labels.

The packed reticle and GDS files are built outside timing, as in ASV. Each
invocation exports that reticle and exercises one small semantic fixture.
Normalization preserves CSV bytes, returned path/type, generator type, tuple
and scalar types, ordering, duplicate matches, partial yields, and exceptions.
Only the process-specific temporary directory is canonicalized.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

TARGET_MODULES = ["gdsfactory.labels.write_labels"]


def setup():
    global write_labels, find_labels, root, temporary, reticle, fixture
    import gdsfactory as gf
    import klayout.db as db
    from gdsfactory.labels.write_labels import write_labels, find_labels
    from benchmarks.bench_end_to_end_workflows import TimeEndToEndWorkflowLabels

    temporary = TemporaryDirectory(prefix="label-workload-")
    root = Path(temporary.name)
    benchmark = TimeEndToEndWorkflowLabels()
    benchmark.setup()
    reticle = root / "reticle.gds"
    reticle.write_bytes(benchmark.gds_path.path.read_bytes())
    benchmark.teardown()

    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("TOP")
    child = layout.create_cell("CHILD")
    leaf = layout.create_cell("LEAF")
    layer = layout.layer(66, 0)
    for index, label in enumerate(("opt-a", "elec-b", "other", "", 'opt-\"comma,\nline', "opt-µ")):
        leaf.shapes(layer).insert(db.Text(label, db.Trans(index % 4, index % 2 == 0, 101 * index, -303 * index)))
    leaf.shapes(layer).insert(db.Box(0, 0, 200, 300))
    leaf.shapes(layer).insert(db.Path([db.Point(0, 0), db.Point(200, 500)], 20))
    leaf.shapes(layout.layer(66, 1)).insert(db.Text("opt-other-layer", db.Trans(9, 11)))
    child.insert(db.CellInstArray(leaf.cell_index(), db.Trans(1, True, 400, -500)))
    top.insert(db.CellInstArray(child.cell_index(), db.Trans(3, False, -700, 1000), db.Vector(1000, 0), db.Vector(0, 1200), 2, 2))
    top.insert(db.CellInstArray(leaf.cell_index(), db.ICplxTrans(1.5, 30, False, 1234, 5678)))
    top.shapes(layer).insert(db.Text("opt-top", db.Trans(10, 20)))
    fixture = root / "hierarchy.gds"
    layout.write(str(fixture))
    (root / "invalid.gds").write_bytes(b"invalid GDS data\x00\x01")
    write_labels(reticle, layer_label="TEXT", filepath=root / "warm.csv", prefixes=("opt-", "elec-"))


def make_inputs(seed, split="dev"):
    # A full timing batch covers all cases; fresh iterators are created per run.
    return seed, seed % 16


def run(inputs):
    seed, case = inputs
    output = root / f"labels-{seed}.csv"
    result = write_labels(reticle, layer_label="TEXT", filepath=output, prefixes=("opt-", "elec-"))
    prefixes = (
        ("opt-", "elec-"), ("",), ("opt", "opt-", "opt-"), (),
        ["elec-", "opt-"], ("no-match",), "oe", (b"opt-",),
        ("opt-", 1), ("", "elec-"), ("opt-µ",), ("opt-", "elec-"),
        ("opt-",), ("opt-",), ("opt-",), ("opt-",),
    )[case]
    if case == 11:
        prefixes = iter(prefixes)
    path = fixture
    layer = (66, 0)
    if case == 12:
        layer = (66, 1)
    elif case == 13:
        layer = (999, 0)
    elif case == 14:
        path = root / "missing.gds"
    elif case == 15:
        path = root / "invalid.gds"
    values = []
    error = None
    generator_type = None
    try:
        labels = find_labels(path, layer_label=layer, prefixes=prefixes)
        generator_type = type(labels).__module__ + "." + type(labels).__qualname__
        for row in labels:
            values.append(row)
    except Exception as exc:
        error = (type(exc).__module__ + "." + type(exc).__qualname__, exc.args, str(exc))
    return result, output, generator_type, values, error


def _typed(value):
    name = type(value).__module__ + "." + type(value).__qualname__
    if isinstance(value, (list, tuple)):
        return [name, [_typed(item) for item in value]]
    if isinstance(value, Path):
        return [name, str(value).replace(str(root), "<TMP>")]
    if isinstance(value, str):
        return [name, value.replace(str(root), "<TMP>")]
    if isinstance(value, float):
        return [name, value.hex()]
    if value is None or isinstance(value, (int, bool)):
        return [name, value]
    raise TypeError(f"Unexpected output type: {name}")


def normalize(out):
    result, output, generator_type, values, error = out
    return {
        "return": _typed(result),
        "csv_bytes": output.read_bytes().hex(),
        "generator_type": generator_type,
        "labels": _typed(values),
        "exception": _typed(error),
    }
