"""Workload for chenxiachan/textfold::semantic.normalize.

Mirrors tests/test_replace.py::Ids::test_arxiv_and_pdf_ids_are_as_they_were (and the Markdown import path of
tests/test_replace.py / test_capture.py): Markdown text -> markdown.to_html -> semantic.normalize. The Markdown is
rendered once per input set (outside the timed region); run() calls only semantic.normalize, the production entry
point, with the arguments local.py / adapt.py pass (resolve_img, sizes=True for Markdown, plain for PDF/ids path).
Corpus: the test's own texts plus the repository's own Markdown documents (README, docs/*.md).
"""
import random
from pathlib import Path

TARGET_MODULES = ["textfold.semantic"]   # diagnostic only

TEXT = """# Heat pump diary

What the house did in the cold week.

## Monday

The heat pump ran all night. Its COP stayed above three, even at minus five.

The buffer tank held its heat until the morning. Nobody felt the change.

Same line again.

Same line again.

## Tuesday

A cold front arrived early. The buffer tank emptied by noon and the backup heater started.

The neighbours asked how loud it was.
"""

EXTRA = """# A note with everything

Abstract
: a definition list

## 1 Methods

Inline math $a^2 + b^2 = c^2$ and display:

$$
\\begin{equation}\\label{eq:one} E = mc^2 \\end{equation}
$$

See Eq. \\eqref{eq:one} and a footnote[^1].

| Col A | Col B |
|:------|------:|
| 1 | 2 |
| 3 | 4 |

Table: Two columns of numbers.

![Figure 1: a picture](img/fig1.png)

<div><script>alert(1)</script><a href="javascript:x()">bad</a> <a href="https://example.org">good</a></div>

```mermaid
graph TD; A-->B;
```

> A quotation
> in two lines.

1. one
2. two
   - nested
   - list

## References

1. A. Author, A paper, 2020.

[^1]: The footnote's words.
"""


def _corpus():
    import textfold
    root = Path(textfold.__file__).resolve().parent.parent
    names = ["README.md", "README.zh-CN.md", "CONTRIBUTING.md", "SECURITY.md"] + \
        sorted(str(p.relative_to(root)) for p in (root / "docs").glob("*.md"))
    return [TEXT, EXTRA, "## One\n\nFirst words.\n\nSecond words.\n"] + \
        [(root / n).read_text(encoding="utf-8") for n in names]


def setup():
    global target
    from textfold.semantic import normalize as target   # imported from the tree the parent selected
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    from textfold import markdown
    r = random.Random(seed if split == "dev" else seed + 100_000)
    docs = _corpus()
    r.shuffle(docs)
    out = []
    for i, md in enumerate(docs):
        html = markdown.to_html(md)[0]
        out.append((html, i % 3))   # mode 0: Markdown import (sizes, resolver); 1: plain; 2: resolve_img identity
    return out


def _resolve(src):
    return None if src.startswith("data:") else "img/" + src.rsplit("/", 1)[-1]


def run(inputs):
    res = []
    for html, mode in inputs:
        try:
            if mode == 0:
                res.append(["ok", target(html, resolve_img=_resolve, sizes=True)])
            elif mode == 1:
                res.append(["ok", target(html)])
            else:
                res.append(["ok", target(html, resolve_img=lambda s: s)])
        except Exception as e:   # noqa: BLE001 - an error is an observable result too
            res.append(["err", type(e).__name__, str(e)])
    return res


def normalize(out):
    return [[type(x[1]).__name__] + list(x) for x in out]
