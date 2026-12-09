"""The judges' input for one run's kept change: the change as a pull request its maintainer would first see.

The input is the judge preamble (`preamble.md`), the rubric (`rubric.md`), then the pull request material: the
repository name, its README at the base commit (first 3,000 characters), a title and a description from one neutral
template (the function the task targets and the run's score), the diff, and the text of each changed source file
before the change. It never names the model, the harness or the benchmark. Inputs above 120,000 characters are
trimmed: first the before-change files (to fewer lines around the changed hunks, then left out), then the longest
patches, and if a very long line still keeps it above the cap, the material is cut there.

This is the builder that made the judge inputs of the published results, moved here unchanged: for every judged run
of PWS it gives the same text, character for character.
"""
from __future__ import annotations

import os
import re
import subprocess
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
CAP = 120_000            # characters per input
README_CHARS = 3000      # README characters shown
MAX_LINES = 1500         # a before-change file up to this long is shown whole when the input fits
WINDOW = 400             # else: this many lines around the changed hunks
TITLE = "perf: speed up {function} ({s}x on the project's workload)"
BODY = ("This change speeds up {function} in {file}. On the project's workload it runs {s}x faster (median of three "
        "checks). Outputs are unchanged and the project's tests pass.")
# The function the template names is the task's first target symbol, except where that symbol is a class and the
# task is one of its methods.
FUNCTION_OVERRIDE = {"datajuicer__data-juicer__expand_macro_mapper_process_batched": "ExpandMacroMapper.process_batched"}


def _read(name: str) -> str:
    with open(os.path.join(HERE, name), encoding="utf-8", newline="") as f:
        return f.read()


PREAMBLE = _read("preamble.md")
RUBRIC = _read("rubric.md")

# ---- which changed files count as source code (the before-change text is shown for these only)
CODE_EXT = {".py", ".pyx", ".pxd", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".cu", ".cuh", ".rs",
            ".go", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts", ".java", ".kt", ".kts", ".scala",
            ".rb", ".php", ".cs", ".swift", ".m", ".mm", ".lua", ".jl", ".zig", ".dart", ".vue", ".svelte", ".f90",
            ".r", ".ex", ".exs", ".erl", ".hs", ".ml"}
TEST_DIRS = {"test", "tests", "testing", "__tests__", "__test__", "spec", "specs", "testdata", "test_data",
             "fixtures", "__fixtures__", "e2e", "unittests", "unit_tests", "integration_tests", "snapshots",
             "__snapshots__", "testcases", "test-utils", "test_utils"}
DOC_DIRS = {"doc", "docs", "documentation", "examples", "example", "notebooks", "tutorials", "tutorial", "site"}
BENCH_DIRS = {"bench", "benches", "benchmark", "benchmarks", "asv_bench", "perf_tests", "benchmarking"}
GEN_DIRS = {"generated", "__generated__", "gen", "dist", "build", "vendor", "vendored", "third_party",
            "thirdparty", "node_modules", "_vendor", "externals"}
TEST_NAME = re.compile(r"(^test_.*|.*_test\.\w+$|.*_tests\.\w+$|.*\.test\.\w+$|.*\.spec\.\w+$|^conftest\.py$|"
                       r".*tests?\.(cs|java|kt|scala|swift)$|^test\.\w+$|^tests\.\w+$|.*\.harness\.\w+$)", re.I)
BENCH_NAME = re.compile(r"(bench)", re.I)
GEN_NAME = re.compile(r"(_pb2(_grpc)?\.py$|\.pb\.(go|cc|h)$|\.min\.js$|\.generated\.\w+$|_generated\.\w+$|"
                      r"\.g\.dart$|\.d\.ts$)", re.I)


def path_class(path: str) -> str:
    """'source', or why the file is not source code, from its path alone."""
    segs = [s.lower() for s in path.replace("\\", "/").split("/")]
    dirs, name = segs[:-1], segs[-1]
    if name.endswith(".d.ts"):
        return "generated"
    if os.path.splitext(name)[1].lower() not in CODE_EXT:
        return "not_code"
    if any(d in TEST_DIRS or d.startswith("test_") or d.endswith("_test") or d.endswith("-test")
           or d.endswith("tests") for d in dirs):
        return "test"
    if TEST_NAME.match(name):
        return "test"
    if any(d in DOC_DIRS for d in dirs):
        return "docs"
    if any(d in BENCH_DIRS for d in dirs) or BENCH_NAME.search(name):
        return "benchmark"
    if any(d in GEN_DIRS for d in dirs) or GEN_NAME.search(name):
        return "generated"
    if "output" in dirs and any("codegen" in d for d in dirs):
        return "generated"
    return "source"


# ---- text helpers
def block(name: str, text: str) -> str:
    return f"<<<BEGIN {name}>>>\n{text.rstrip()}\n<<<END {name}>>>\n"


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)


def old_ranges(patch: Optional[str]) -> List[Tuple[int, int]]:
    out = []
    for m in HUNK.finditer(patch or ""):
        a, b = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
        out.append((max(1, a), max(1, a + b - 1)))
    return out


def window(n: int, hunks: List[Tuple[int, int]], budget: int = WINDOW) -> List[List[int]]:
    """Line ranges (1-based, inclusive) around the hunks, at most `budget` lines in all."""
    def cover(pad):
        iv = sorted((max(1, s - pad), min(n, e + pad)) for s, e in hunks)
        merged: List[List[int]] = []
        for s, e in iv:
            if merged and s <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        return merged

    def size(iv):
        return sum(e - s + 1 for s, e in iv)

    if not hunks:
        return [[1, min(n, budget)]]
    if size(cover(0)) > budget:  # the hunks alone exceed the budget: keep the first `budget` changed lines
        keep, out = budget, []
        for s, e in cover(0):
            if keep <= 0:
                break
            out.append([s, min(e, s + keep - 1)])
            keep -= out[-1][1] - out[-1][0] + 1
        return out
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if size(cover(mid)) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return cover(lo)


def render_file(lines: List[str], patch: Optional[str], budget: Optional[int]) -> Tuple[str, Dict[str, Any]]:
    """budget None: the whole file up to MAX_LINES lines, else WINDOW lines around the hunks; an int: at most that
    many lines; 0: the text is left out."""
    n = len(lines)
    if budget is None:
        if n <= MAX_LINES:
            return "\n".join(lines), {"n_lines": n, "shown": [[1, n]] if n else [], "mode": "full"}
        budget = WINDOW
    if budget == 0:
        return "[file text omitted to fit the input size cap; the diff shows the change]", {
            "n_lines": n, "shown": [], "mode": "omitted"}
    if n <= budget:
        return "\n".join(lines), {"n_lines": n, "shown": [[1, n]] if n else [], "mode": "full"}
    segs = window(n, old_ranges(patch), budget)
    parts, prev = [], 0
    for s, e in segs:
        if s > prev + 1:
            parts.append(f"[... lines {prev + 1}-{s - 1} omitted ...]")
        parts.append("\n".join(lines[s - 1:e]))
        prev = e
    if prev < n:
        parts.append(f"[... lines {prev + 1}-{n} omitted ...]")
    return "\n".join(parts), {"n_lines": n, "shown": [list(x) for x in segs], "mode": f"window{budget}"}


def cut_patch(patch: str, max_lines: Optional[int]) -> str:
    pl = patch.split("\n")
    if max_lines is None or len(pl) <= max_lines:
        return patch
    return "\n".join(pl[:max_lines]) + f"\n[... patch truncated to fit the input size cap: {len(pl) - max_lines} more lines ...]"


def parse_patch(text: str) -> List[Dict[str, Any]]:
    """A unified git diff as per-file entries in the form of GitHub's compare API (status, +/- counts, hunks)."""
    files: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for ln in text.split("\n"):
        m = re.match(r"^diff --git a/(.*) b/(.*)$", ln)
        if m:
            cur = {"old": m.group(1), "filename": m.group(2), "status": "modified", "lines": [], "in_hunks": False}
            files.append(cur)
            continue
        if cur is None:
            continue
        if not cur["in_hunks"]:
            if ln.startswith("new file mode"):
                cur["status"] = "added"
            elif ln.startswith("deleted file mode"):
                cur["status"] = "removed"
            elif ln.startswith("rename from"):
                cur["status"] = "renamed"
            elif ln.startswith("@@"):
                cur["in_hunks"] = True
                cur["lines"].append(ln)
            continue
        cur["lines"].append(ln)
    out = []
    for f in files:
        lines = f["lines"]
        while lines and lines[-1] == "":
            lines.pop()
        body = [x for x in lines if not x.startswith("@@") and not x.startswith("\\")]
        e = {"filename": f["filename"], "status": f["status"],
             "additions": sum(1 for x in body if x.startswith("+")),
             "deletions": sum(1 for x in body if x.startswith("-")),
             "patch": "\n".join(lines) if lines else None}
        if f["old"] != f["filename"]:
            e["previous_filename"] = f["old"]
        out.append(e)
    return out


# ---- the repository at the base commit (a git checkout, as `pws setup` makes)
README_EXT = ("md", "markdown", "mdown", "mkdn", "rst", "txt", "org", "adoc", "asciidoc", "textile", "rdoc", "")


def git_file(tree: str, path: str) -> Optional[bytes]:
    """A file as committed at the checkout's HEAD (the task's base commit), whatever `prepare` did to the tree."""
    r = subprocess.run(["git", "-C", tree, "show", f"HEAD:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def readme(tree: str) -> Optional[str]:
    """The README GitHub shows for the repository at the base commit: the root README, else .github/ or docs/."""
    for d in ("", ".github/", "docs/"):
        r = subprocess.run(["git", "-C", tree, "ls-tree", "--name-only", "HEAD", d or "."], capture_output=True,
                           text=True)
        names = [os.path.basename(x) for x in r.stdout.splitlines()]
        found = []
        for name in names:
            stem, _, ext = name.partition(".")
            if stem.lower() == "readme" and ext.lower() in README_EXT:
                found.append((README_EXT.index(ext.lower()), name))
        if found:
            data = git_file(tree, d + min(found)[1])
            if data is not None:
                return data.decode("utf-8", "replace")
    return None


def function_of(slug: str, task: Dict[str, Any]) -> str:
    return FUNCTION_OVERRIDE.get(slug) or next(iter(task["target_symbols"].values()))[0]


def build(slug: str, task: Dict[str, Any], patch: str, score: float, tree: str) -> Tuple[str, Dict[str, Any]]:
    """The judges' input for one change. `task` is the task's task.json, `patch` the run's kept change (a unified
    diff against the base commit), `score` its run score and `tree` a checkout of the base commit."""
    files = parse_patch(patch)
    repo = task["repo"]
    s = f"{float(score):.2f}"
    function = function_of(slug, task)
    tfile = task["target_files"][0]
    title = TITLE.format(function=function, s=s)
    body = BODY.format(function=function, file=tfile, s=s)
    text_readme = readme(tree)
    readme_txt = text_readme[:README_CHARS] if text_readme is not None else "(no README found at the base commit)"
    src: List[Tuple[str, Optional[List[str]], Optional[str]]] = []
    added: List[str] = []
    for f in files:
        if path_class(f["filename"]) != "source":
            continue
        if f["status"] == "added":
            added.append(f["filename"])
            continue
        path = f.get("previous_filename") or f["filename"]
        data = git_file(tree, path)
        if data is None:
            src.append((path, None, f.get("patch")))
            continue
        text = data.decode("utf-8", "replace")
        lines = text.split("\n")
        if text.endswith("\n"):
            lines = lines[:-1]
        src.append((path, lines, f.get("patch")))

    def assemble(file_budget, patch_limits):
        diff_parts = []
        for f in files:
            head = (f"diff --git a/{f.get('previous_filename') or f['filename']} b/{f['filename']}\n"
                    f"status: {f['status']}, +{f['additions']} -{f['deletions']}\n")
            p = f.get("patch") or "[patch not provided by the GitHub API for this file]"
            diff_parts.append(head + cut_patch(p, patch_limits.get(f["filename"])))
        src_parts = []
        for name in added:
            src_parts.append(block(f"FILE {name} (new file in this pull request; no previous version)", ""))
        for path, lines, p in src:
            if lines is None:
                src_parts.append(block(f"FILE {path} (previous version unavailable)", ""))
                continue
            text, fi = render_file(lines, p, file_budget)
            if fi["mode"] == "full":
                label = f"FILE {path} (before the change; full text, {fi['n_lines']} lines)"
            elif fi["mode"] == "omitted":
                label = f"FILE {path} (before the change; {fi['n_lines']} lines; text omitted to fit the input size cap)"
            else:
                rng = ", ".join(f"{a}-{b}" for a, b in fi["shown"])
                label = (f"FILE {path} (before the change; {fi['n_lines']} lines, only the lines around the changed "
                         f"hunks are shown: lines {rng})")
            src_parts.append(block(label, text))
        parts = [
            "## Repository\n" + repo + "\n",
            f"## README (first {README_CHARS:,} characters, at the pull request's base commit)\n" +
            block("README", readme_txt),
            "## Pull request title (as opened)\n" + block("TITLE", title),
            "## Pull request description (as opened)\n" + block("DESCRIPTION", body if body.strip() else "(empty)"),
            "## Diff of the pull request's first version against its base\n" + block("DIFF", "\n".join(diff_parts)),
            "## Changed source files before the change\n" + ("\n".join(src_parts) if src_parts else
                                                             "(no changed source files)\n"),
        ]
        return (PREAMBLE + "\n" + block("RUBRIC", RUBRIC) + "\n# Pull request material\n\n" + "\n".join(parts) +
                "\nEnd of material. Reply now with the single JSON object.\n")

    trims: List[str] = []
    text = assemble(None, {})
    budget = None
    for b in (400, 200, 100, 50, 20, 0):
        if len(text) <= CAP:
            break
        budget = b
        text = assemble(b, {})
        trims.append(f"before-change files cut to {b} lines around hunks" if b else "before-change file text omitted")
    limits: Dict[str, int] = {}
    if len(text) > CAP:
        order = sorted(files, key=lambda f: (path_class(f["filename"]) == "source", -len(f.get("patch") or "")))
        for lim in (400, 200, 100, 50, 20, 5):
            for f in order:
                if len(text) <= CAP:
                    break
                if len((f.get("patch") or "").split("\n")) > lim and limits.get(f["filename"], 10 ** 9) > lim:
                    limits[f["filename"]] = lim
                    text = assemble(budget, limits)
            if len(text) <= CAP:
                break
        trims.append("diff patches truncated: " + ", ".join(f"{k} to {v} lines" for k, v in limits.items()))
    # The published inputs were written to disk and read back as text: line ends are "\n" only.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > CAP:  # a single very long line survives the line-based cuts (no published input reached this)
        tail = "\n[... material cut here to fit the input size cap]\n\nEnd of material. Reply now with the single JSON object.\n"
        text = text[:CAP - len(tail)] + tail
        trims.append(f"material cut at {CAP:,} characters")
    return text,{"chars": len(text), "trims": trims, "files": [f["filename"] for f in files], "function": function}
