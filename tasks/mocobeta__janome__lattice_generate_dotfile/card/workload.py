"""Workload for mocobeta/janome::Lattice.generate_dotfile.

Mirrors tests/test_tokenizer.py::TestTokenizer::test_tokenize_dotfile: Tokenizer().tokenize(text, dotfile=path)
(the only production caller of Lattice.generate_dotfile), on the test sentence plus a few short passages of
the repository's own test corpus (tests/text_lemon.txt), all below Tokenizer.MAX_CHUNK_SIZE so the dot file is written.
"""
import os
import random
import tempfile

TARGET_MODULES = ["janome.lattice"]   # diagnostic only

TEST_TEXT = "すもももももももものうち"


def _corpus():
    import janome
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(janome.__file__))))
    with open(os.path.join(root, "tests", "text_lemon.txt"), encoding="utf-8") as f:
        return f.read()


def setup():
    global tokenizer, outdir, corpus
    from janome.tokenizer import Tokenizer
    tokenizer = Tokenizer()
    # The FST matcher returns its outputs from a set, so the per-position lattice node order (and with it the
    # dot file) follows str/bytes hash randomization, which the harness cannot pin (python -I ignores
    # PYTHONHASHSEED). Sort the system dictionary matches so the lattice handed to generate_dotfile is identical
    # in every process; the lattice and generate_dotfile themselves are untouched.
    lookup = tokenizer.sys_dic.lookup
    tokenizer.sys_dic.lookup = lambda s, matcher: sorted(lookup(s, matcher))
    outdir = tempfile.mkdtemp(prefix="pb_dot_")
    corpus = _corpus()
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    texts = [TEST_TEXT]
    for n in (40, 60, 80, 100):
        start = r.randrange(0, len(corpus) - n)
        texts.append(corpus[start:start + n])
    return texts


def run(inputs):
    out = []
    for k, text in enumerate(inputs):
        path = os.path.join(outdir, f"lattice{k}.gv")
        if os.path.exists(path):
            os.remove(path)
        try:
            tokens = list(tokenizer.tokenize(text, dotfile=path))
            err = None
        except Exception as e:  # noqa: BLE001
            tokens, err = [], f"{type(e).__name__}: {e}"
        dot = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                dot = f.read()
        out.append((tokens, err, dot))
    return out


def normalize(out):
    return [
        {"tokens": [[type(t).__name__, str(t), t.surface, t.node_type] for t in tokens], "error": err, "dot": dot}
        for tokens, err, dot in out
    ]
