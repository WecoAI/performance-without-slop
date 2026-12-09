"""Workload for ClawBio/ClawBio::compute_ka_ks.

Mirrors skills/dnasp/tests/test_dnasp.py::TestRunAnalysisNewModules::test_all_analyses_run:
parse the bundled DEMO_FASTA and call run_analysis() with every analysis except
"divergence" (which reaches compute_ka_ks via the "kaks" module). A few extra
seeded random coding alignments (with gaps/ambiguous bases and stops) widen
coverage of compute_ka_ks edge paths.
"""
import contextlib
import dataclasses
import io
import math
import os
import random
import tempfile

TARGET_MODULES = ["dnasp"]   # diagnostic only

_CODONS = None


def setup():
    global dn, _CODONS
    import dnasp as dn                           # imported from the tree the parent selected
    _CODONS = sorted(dn.GENETIC_CODE)
    run(make_inputs(-1, split="warm"))           # warm caches outside the timed region (seed unused by reps)


def _random_alignment(r, n_seq, n_codons):
    base = [r.choice(_CODONS) for _ in range(n_codons)]
    seqs = []
    for _ in range(n_seq):
        s = []
        for c in base:
            c = list(c)
            for i in range(3):
                u = r.random()
                if u < 0.04:
                    c[i] = r.choice("ACGT")
                elif u < 0.045:
                    c[i] = r.choice("-N")
            s.append("".join(c))
        seqs.append("".join(s))
    return seqs


def _mutated_demo_fasta(r):
    """DEMO_FASTA with a few seeded point mutations (and an occasional N/gap)
    so that every rep sees a fresh but realistic alignment of the same
    shape (same names, length and reading frame)."""
    lines = dn.DEMO_FASTA.splitlines()
    seq_idx = [i for i, ln in enumerate(lines) if ln and not ln.startswith(">")]
    rows = {i: list(lines[i]) for i in seq_idx}
    L = len(rows[seq_idx[0]])
    for _ in range(r.randint(4, 10)):
        i = r.choice(seq_idx)
        pos = r.randrange(L)
        u = r.random()
        if u < 0.1:
            rows[i][pos] = r.choice("N-")
        else:
            rows[i][pos] = r.choice([b for b in "ACGT" if b != rows[i][pos]])
    for i in seq_idx:
        lines[i] = "".join(rows[i])
    return "\n".join(lines) + "\n"


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    d = tempfile.mkdtemp(prefix="pb-dnasp-")
    p = os.path.join(d, "demo.fas")
    with open(p, "w", encoding="utf-8") as f:
        f.write(_mutated_demo_fasta(r))
    aln = dn.parse_fasta(p)
    extra = []
    for _ in range(2):
        seqs = _random_alignment(r, r.randint(3, 6), r.randint(10, 30))
        extra.append((seqs, None))
        extra.append((seqs[1:], seqs[0]))
    extra.append((["ATGAAA", "ATG"], None))      # ragged / degenerate inputs
    extra.append((["ATGAA"], "ATGAA"))
    extra.append((["ATGTAA", "ATGTAG"], None))   # terminal stop
    return {"aln": aln, "extra": extra}


def run(inputs):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        results = dn.run_analysis(inputs["aln"], analyses=dn.VALID_ANALYSES - {"divergence"})
    extra = []
    for seqs, og in inputs["extra"]:
        try:
            extra.append(dn.compute_ka_ks(seqs, outgroup=og))
        except Exception as e:                   # capture raised errors as results
            extra.append(("EXC", type(e).__name__, str(e)))
    return {"results": results, "extra": extra, "log": buf.getvalue()}


def _norm(x):
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return {"__type__": type(x).__name__,
                "fields": [[f.name, _norm(getattr(x, f.name))] for f in dataclasses.fields(x)]}
    if isinstance(x, float):
        if math.isnan(x):
            return ["float", "nan"]
        return ["float", repr(x)]
    if isinstance(x, (bool, int, str)) or x is None:
        return [type(x).__name__, x]
    if isinstance(x, dict):
        return ["dict", [[_norm(k), _norm(v)] for k, v in x.items()]]
    if isinstance(x, (list, tuple)):
        return [type(x).__name__, [_norm(v) for v in x]]
    if isinstance(x, (set, frozenset)):
        return [type(x).__name__, sorted(repr(v) for v in x)]
    return [type(x).__name__, repr(x)]


def normalize(out):
    return _norm(out)
