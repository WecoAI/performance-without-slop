"""Workload for HKUDS/RAG-Anything::Parser._text_to_content_blocks.

Timed input is a ~10k-line markdown document of the kind parse_text_file sees
from a converted PDF: paragraphs, headings, lists, fenced code, links and a
small share of images. The upstream regression
tests/test_plain_text_direct.py::TestMarkdownImageAltIsSingleLine::
test_unclosed_alt_on_many_lines_stays_fast is a file of unclosed ``![a`` lines.
That shape is checked on a short fixture inside normalize, not as the timed
input: a document that is 97% one prefix can be special-cased.
"""
import os
import random
import tempfile

TARGET_MODULES = ["raganything.parser"]   # diagnostic only

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24

_ROOT = None


def _root():
    global _ROOT
    if _ROOT is None:
        _ROOT = tempfile.mkdtemp(prefix="pb_rag_md_")
        with open(os.path.join(_ROOT, "real.png"), "wb") as fh:
            fh.write(PNG)
        with open(os.path.join(_ROOT, "fake.png"), "wb") as fh:
            fh.write(b"not an image at all")
    return _ROOT


def setup():
    global MineruParser
    from raganything.parser import MineruParser
    run(make_inputs(0))


_WORDS = (
    "the parser keeps image alt text on one line and leaves prose, lists and "
    "fenced blocks unchanged when a document is converted from a paper"
).split()


def _paragraph(r, n):
    return " ".join(r.choice(_WORDS) for _ in range(n)).capitalize() + "."


def _document(r, n_lines):
    """A mixed markdown file. Images are a few percent of the lines, not the bulk."""
    lines = []
    while len(lines) < n_lines:
        kind = r.randrange(20)
        if kind < 8:
            lines.append(_paragraph(r, r.randint(8, 24)))
            lines.append("")
        elif kind < 11:
            lines.append("#" * r.randint(1, 3) + " " + _paragraph(r, r.randint(2, 6))[:-1])
            lines.append("")
        elif kind < 14:
            lines.append("")
            for i in range(r.randint(2, 5)):
                lines.append("%s %s" % ("- " if r.random() < 0.5 else "%d. " % (i + 1), _paragraph(r, 6)))
            lines.append("")
        elif kind < 16:
            lines.append("```python")
            lines.append("def f(x):")
            lines.append("    return x + %d" % r.randrange(10))
            lines.append("```")
            lines.append("")
        elif kind < 18:
            lines.append("See [%s](https://example.com/%d) and `code_%d`." % (
                _paragraph(r, 2)[:-1], r.randrange(100), r.randrange(100)))
        elif kind == 18:
            lines.append("![figure %d](real.png)" % r.randrange(50))
            lines.append("![missing %d](nope_%d.png)" % (r.randrange(20), r.randrange(20)))
            lines.append("![fake](fake.png) and code `![not](real.png)` plus escaped \\![no](real.png)")
        else:
            # A few unclosed alts, so that branch is still reached. Not the document.
            lines.append("![alt %d" % r.randrange(30))
            lines.append(_paragraph(r, 5))
    return lines[:n_lines]


def _pathological(r):
    """Short copy of the upstream unclosed-alt regression, checked after the clock."""
    lines = ["# notes", ""]
    lines.extend("![a" for _ in range(40))
    lines.append("![real image](real.png)")
    lines.append(_paragraph(r, 8))
    return lines


def make_inputs(seed):
    r = random.Random(seed)
    n = 10000 + r.randrange(-200, 200)
    root = _root()
    path = os.path.join(root, "doc_%d.md" % seed)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(_document(r, n)) + "\n")
    side = os.path.join(root, "unclosed_%d.md" % seed)
    with open(side, "w", encoding="utf-8") as fh:
        fh.write("\n".join(_pathological(r)) + "\n")
    return path, side


def _parse(path):
    try:
        return MineruParser().parse_text_file(path)
    except Exception as exc:  # noqa: BLE001
        return exc


def run(inputs):
    path, side = inputs
    return _parse(path), side


def _dump(blocks):
    if isinstance(blocks, BaseException):
        return ["exc", type(blocks).__name__, str(blocks)]
    root = os.path.realpath(_root())
    res = []
    for b in blocks:
        item = []
        for k, v in b.items():
            if k == "img_path" and isinstance(v, str):
                v = v.replace(root, "<ROOT>")
            item.append([k, type(v).__name__, v])
        res.append(item)
    return [type(blocks).__name__, res]


def normalize(out):
    """Timed document, then the short unclosed-alt file (after the clock)."""
    main, side = out
    return [_dump(main), _dump(_parse(side))]
