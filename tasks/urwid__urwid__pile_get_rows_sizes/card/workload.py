"""Workload for urwid/urwid::Pile.get_rows_sizes.

Mirrors tests/widgets/test_listbox.py::ZeroHeightContentsTest::test_listbox_all_zero_rows_keys:
a ListBox over a SimpleFocusListWalker of Piles (some with no visible rows), driven with
keypresses and rendered.  Scaled up with nested Piles mixing zero-height rows (empty Piles,
weight 0 rows), Dividers and Text, plus box-, flow- and fixed-size Pile renders, so that the
production paths (ListBox.keypress/render -> Pile.rows/render/keypress -> Pile.get_rows_sizes)
dominate the timed region.
"""
import random
import warnings

TARGET_MODULES = ["urwid.widget.pile"]   # diagnostic only

KEYS = ("page up", "page down", "up", "down", "home", "end")


def setup():
    global urwid
    import urwid as _urwid  # imported from the tree the parent selected
    urwid = _urwid
    warnings.simplefilter("ignore")
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    specs = []
    for _ in range(6):
        n_items = r.randint(5, 14)
        items = []
        for _ in range(n_items):
            kind = r.choice(("empty", "empty", "div", "text", "nested", "nested", "zero_nested", "given"))
            items.append((kind, r.randint(0, 3), r.choice(("ab", "abc def", "x\ny", ""))))
        width = r.randint(2, 12)
        height = r.randint(3, 9)
        focus = r.randrange(n_items)
        keys = [r.choice(KEYS) for _ in range(6)]
        specs.append((items, width, height, focus, keys))
    return specs


def _child(kind, n, txt):
    u = urwid
    if kind == "empty":
        return u.Pile([])
    if kind == "div":
        return u.Divider("-", top=n % 2)
    if kind == "text":
        return u.Text(txt)
    if kind == "given":
        return (n, u.SolidFill("#"))
    if kind == "zero_nested":
        return u.Pile([u.Pile([]) for _ in range(n + 1)])
    # nested: Pile of empty Piles, Dividers and selectable Edits
    return u.Pile(
        [u.Pile([]), u.Divider(), u.Pile([u.Pile([]), u.Text(txt)]), u.Edit("", txt)][: n + 1]
        + [u.Pile([])]
    )


def _box_pile(items):
    u = urwid
    contents = []
    for i, (kind, n, txt) in enumerate(items):
        if kind == "given":
            contents.append((n, u.SolidFill("#")))
        elif kind == "empty":
            contents.append(("weight", 0, u.SolidFill(".")) if i % 2 else u.Pile([]))
        elif kind == "zero_nested":
            contents.append(("weight", n, u.Filler(u.Pile([u.Pile([])]))))
        else:
            contents.append(("pack", _child(kind, n, txt)))
    return u.Pile(contents)


def _sizes(p, size, focus):
    try:
        res = p.get_rows_sizes(size, focus)
        return ["ok", [list(res[0]), list(res[1]), [list(a) for a in res[2]]],
                sorted(p._cache_hidden_packs), sorted(p._cache_hidden_weights)]
    except Exception as e:  # noqa: BLE001
        return ["err", type(e).__name__, str(e)]


def _canvas(c):
    return [[t.decode("utf-8", "replace") for t in c.text], c.cursor, c.rows(), c.cols()]


def run(inputs):
    u = urwid
    out = []
    for items, width, height, focus, keys in inputs:
        rec = []
        size = (width, height)
        # ListBox over Piles, as in the repo benchmark
        piles = [u.Pile([_child(k, n, t) for k, n, t in items[j:] + items[:j]]) for j in range(len(items))]
        lb = u.ListBox(u.SimpleFocusListWalker(piles))
        lb.focus_position = focus
        for key in keys:
            try:
                r = lb.keypress(size, key)
            except Exception as e:  # noqa: BLE001
                r = ("err", type(e).__name__, str(e))
            rec.append([key, r, lb.focus_position])
            try:
                rec.append(_canvas(lb.render(size, focus=True)))
            except Exception as e:  # noqa: BLE001
                rec.append(["err", type(e).__name__, str(e)])
        for p in piles:
            rec.append(_sizes(p, (width,), True))
            rec.append(_sizes(p, (width,), False))
            rec.append(p.rows((width,), True))
        # Box and fixed Piles
        bp = _box_pile(items)
        for sz in ((width, height), (width, 0), (width, height * 3)):
            rec.append(_sizes(bp, sz, True))
            try:
                rec.append(_canvas(bp.render(sz, focus=True)))
            except Exception as e:  # noqa: BLE001
                rec.append(["err", type(e).__name__, str(e)])
            for key in keys[:3]:
                try:
                    rec.append([key, bp.keypress(sz, key), bp.focus_position])
                except Exception as e:  # noqa: BLE001
                    rec.append(["err", type(e).__name__, str(e)])
        rec.append(_sizes(bp, (), True))
        fp = u.Pile([("pack", u.Text(t or "z")) for _k, _n, t in items[:4]] + [("pack", u.Pile([]))])
        rec.append(_sizes(fp, (), True))
        rec.append(_sizes(fp, (), False))
        out.append(rec)
    return out


def normalize(out):
    def conv(x):
        if isinstance(x, (list, tuple)):
            return [type(x).__name__, [conv(v) for v in x]]
        if x is None or isinstance(x, (bool, int, float, str)):
            return [type(x).__name__, x]
        if isinstance(x, bytes):
            return ["bytes", x.decode("latin-1")]
        return [type(x).__name__, repr(x)]
    return conv(out)
