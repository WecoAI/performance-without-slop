"""Goal mode, the default harness: one run is one Pi session with three tools and a budget.

The harness starts Pi once (`pi --mode rpc`, never restarted) in a sandboxed copy of the task's repository at its
base commit, sends one task message, and serves three tools to the agent through a small Pi extension
(goal_ext/goal_tools.ts) that forwards to this process on 127.0.0.1 with a per-run token:

  measure   copies the agent's target files onto a fresh copy of the original tree (outside the agent's tree), runs
            the task's evaluator there and, for tasks whose card has a `test_cmd`, the project's tests; stores the
            result as a numbered snapshot and returns the ratio, the noise, the tests and whether it can be submitted
  submit n  makes snapshot n the answer; the last accepted submit counts. Refused for a snapshot the evaluator
            rejected or whose tests newly fail
  watch     time and money used and left

Rules:
  * Only the target files are scored. Edits elsewhere are reported by measure as left out, never refused. A target
    that is a symlink or not a regular file makes the snapshot invalid.
  * Budget: $5 at list price or one hour of run clock by default. The clock pauses while measure waits for the
    evaluation lock (paths.eval_lock); the measurement itself counts. Streamed partial responses and compaction
    calls are priced. The session is killed the moment a cap is reached.
  * When the agent ends its turn with budget left, it gets a reminder with the time and money left, each time,
    until it replies DONE (is_done) or the budget ends.
  * A measure rejected by the noise gate or by an evaluator-side failure is measured again, at most MEASURE_RETRIES
    more times, with the clock paused.
  * At a time or money cut, the best submittable snapshot measured after the last accepted submit becomes the
    answer if its ratio is lower than the submitted one's (or than 1.0 when nothing was submitted). A session the
    agent ended itself keeps the agent's choice.
  * A provider error ends the turn: the session is retried after a back-off, at most MAX_PROVIDER_ERRORS in a row.
  * After the session the submitted snapshot is measured RESCORES more times; the run score is scoring.run_score of
    those checks. A check rejected only for noise is measured again (NOISE_RESCORE_RETRIES extra per run). No
    submit = 1.0. In-run measurements are never the score. Any error after setup still writes a (partial) record.

The agent never sees the evaluator, the card or the evaluation tree, and the project's tests run in a sandbox of
their own: see goal_sandbox.py. The prompts are short built-in defaults that a prompt directory overrides: see
prompts.py.
"""
from __future__ import annotations

import datetime as _dt
import difflib
import fcntl
import hashlib
import http.server
import json
import os
import queue
import re
import secrets
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from . import changes, goal_sandbox, prompts
from .agents.pi import KEY_ENV, PROVIDER, SECRET_ENV
from .evaluate import check_ready, evaluate
from .loop import reset_tree
from .paths import baseline_dir, eval_lock, task_python
from .pricing import canonical, scale, tokens_usd
from .scoring import run_score
from .tasks import load_card, load_task

ARM = "goal"
RESCORES = 3
NOISE_RESCORE_RETRIES = 3    # extra checks per run for checks rejected only by the noise gate
MEASURE_RETRIES = 2          # extra evaluations per measure, off the clock, after noise or an evaluator-side failure
RETRY_BACKOFF_S = 30         # wait before the session is retried after a provider error
MAX_PROVIDER_ERRORS = 3      # provider errors in a row that are retried; one more ends the run
EVAL_TIMEOUT_S = 2700        # per evaluation: a backstop, the evaluators have their own deadlines
TEST_TIMEOUT_S = 600
EXT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "goal_ext", "goal_tools.ts")

# Reasoning level (pi --thinking) of each model in the published results: the vendor's recommended or default
# setting for agentic coding. --effort overrides it; a model that is not listed runs with Pi's default.
REASONING = {
    "claude-fable-5-2": "high", "claude-opus-5-5": "high", "claude-sonnet-5-5": "high", "claude-haiku-5-5": "high",
    "gpt-6.2-astra": "medium", "gpt-6.2-sol": "medium", "gpt-6-luna": "medium",
    "gemini-4-carbon": "high", "gemini-4-neon": "high",
    "glm-5.3-flash": "high", "deepseek-v4.1-flash": "high",
}
# (context window, output cap) in tokens of the same models. A model that is not listed gets Pi's defaults.
MODEL_LIMITS = {
    "claude-fable-5-2": (1000000, 128000), "claude-opus-5-5": (1000000, 128000),
    "claude-sonnet-5-5": (1000000, 128000), "claude-haiku-5-5": (1000000, 128000),
    "gpt-6.2-astra": (1050000, 128000), "gpt-6.2-sol": (1050000, 128000), "gpt-6-luna": (1050000, 128000),
    "gemini-4-carbon": (1048576, 65536), "gemini-4-neon": (1048576, 65536),
    "glm-5.3-flash": (1000000, 131072), "deepseek-v4.1-flash": (1000000, 384000),
}

# Not edits: tool and test output that measure leaves out of its list of changes outside the target files.
SCOPE_IGNORE_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis", ".venv",
                     ".tox", ".nox", ".benchmarks", ".eggs", "build", "htmlcov", "target", "node_modules"}
SCOPE_IGNORE_FILES = re.compile(r"(^|/)(\.coverage(\..*)?|coverage\.xml|.*\.py[co]|.*\.[oa])$")

# Gates that say the evaluation failed on the evaluator's side (its setup, its baseline, a crash), not the candidate.
EVALUATOR_GATES = ("oracle_output_missing", "metric_lines", "byte_metric_no_baseline")
EVALUATOR_GATE_PREFIXES = ("rc_", "baseline_", "config_", "freeze_")
# A config_* gate whose detail names a candidate process (B<i>, BW<i>) was raised by the candidate's own code: the
# candidate's failure, as harbor/grade.py reads it (that file runs alone in a container and keeps its own copy).
CANDIDATE_PROCESS = re.compile(r"BW?\d*(:|\s|$)")


def evaluators_side(m: Dict[str, Any]) -> bool:
    """A refused measurement or check whose gate says the evaluator failed, not the candidate."""
    gate = str(m.get("gate"))
    return retry_gate(m.get("gate")) and not (gate.startswith("config_")
                                              and CANDIDATE_PROCESS.match(m.get("detail") or ""))
# Provider errors that a retry cannot fix.
FATAL_PROVIDER_ERROR = re.compile(r"\b(401|403)\b|unauthori[sz]ed|invalid[ _]api[ _]key|authentication|"
                                  r"insufficient[ _]quota|billing", re.I)

KIND_WORDS = {"wall": "run time", "throughput": "throughput", "peak_memory_bytes": "peak memory",
              "peak_alloc_bytes": "peak allocated memory", "peak_rss": "peak resident memory",
              "memory_bytes": "memory in use", "alloc_count": "number of allocations",
              "output_size": "size of the output"}


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------ small rules
# The reminder asks the agent to reply DONE. A reply ends the session when:
#   * its first line starts with DONE (after markdown such as ** or #): "DONE", "DONE.", "**DONE**",
#     "DONE - snapshot 3 submitted", "DONE. Snapshot 5 is my final answer.";
#   * its last line starts with DONE, or ends with DONE right after a sentence end: "...\nDONE, nothing more",
#     "I will stop here. DONE";
#   * the whole reply is a bare "Done." (any case).
# Not DONE: "I am not DONE.", a "- DONE: ..." checklist line, "Done with the first idea" (DONE is case-sensitive
# except for the bare reply), "DONE:" as a label.
_DONE_START = re.compile(r"^[*_#>`\s]*DONE(?![\w:])")
_DONE_END = re.compile(r"(?:^|[.!?]\s+)[*_`]*DONE[*_`.!\s]*$")
_DONE_BARE = re.compile(r"^[*_`\s]*done[.!*_`\s]*$", re.I)


def is_done(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    return bool(_DONE_BARE.match(t) or _DONE_START.match(lines[0]) or _DONE_START.match(lines[-1])
                or _DONE_END.search(lines[-1]))


def retry_gate(gate: Any) -> bool:
    """A rejection that is not the candidate's fault: host noise, or a failure on the evaluator's side."""
    g = str(gate or "")
    return g == "noise" or g in EVALUATOR_GATES or g.startswith(EVALUATOR_GATE_PREFIXES)


def base_test_refusal(test_base: Optional[Dict[str, Any]]) -> str:
    """Why the project-test gate cannot be used on this machine, or "" when it can. A base run that does not exit 0
    or 1 (collection error, no tests collected, timeout), exits 1 without naming a failing test (something failed
    before the tests ran), or could not import a test module (unittest), did not really run: every candidate would
    pass such a gate."""
    if test_base is None:
        return ""
    rc, failed = test_base.get("rc"), test_base.get("failed") or []
    if rc == 0 or (rc == 1 and failed and not any("unittest.loader._FailedTest" in f for f in failed)):
        return ""
    why = f"exited {rc}" if rc != 1 else ("has a test module that could not be imported" if failed else
                                          "exited 1 with no failing test named")
    return (f"the project's tests did not run on the original code: the test command {why} "
            f"({test_base.get('summary', '')}), so it cannot tell a broken candidate from a good one. Check the "
            "task's setup (`pws setup --force`) and the card's test_cmd")


def test_verdict(base: Dict[str, Any], cand: Dict[str, Any]) -> Dict[str, Any]:
    """A candidate fails the project's tests only on failures the original does not have."""
    new = sorted(set(cand["failed"]) - set(base["failed"]))
    # exit 1 with no failing test named: the tests did not run (the rule base_test_refusal applies to the original)
    broke = (cand["rc"] not in (0, 1) or (base["rc"] == 0 and cand["rc"] != 0)
             or (cand["rc"] == 1 and not cand["failed"]))
    return {"ok": not new and not broke, "new_failures": new[:10], "broke": broke, "summary": cand["summary"],
            "seconds": cand["seconds"]}


def parse_tests(out: str, rc: int, seconds: float) -> Dict[str, Any]:
    # pytest's `FAILED path::name` / `ERROR path` lines and unittest's `FAIL: name (where)`; not unittest's
    # `FAILED (failures=N)` summary
    # Names are cut to 200 characters and 200 names: the tests run candidate code, whose output must not become a
    # channel back to the agent.
    failed = sorted(set(re.findall(r"^(?:FAILED|ERROR)\s+([^\s(]\S*)", out, re.M))
                    | {f"{n} ({w})" for n, w in re.findall(r"^(?:FAIL|ERROR): (\S+) \(([^)]+)\)", out, re.M)})
    failed = sorted({x[:200] for x in failed})[:200]
    summary = ([x for x in out.splitlines() if re.search(r"\d+ (passed|failed|error)|^Ran \d+ test|^(OK|FAILED)\b", x)]
               or [out[-160:]])[-1]
    return {"rc": rc, "failed": failed, "summary": summary.strip()[:200], "seconds": round(seconds, 1)}


def rescore(check_once, n: int = RESCORES, extra: int = NOISE_RESCORE_RETRIES
            ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """n checks of the submitted snapshot. A check rejected only by the noise gate says the machine was noisy, not
    that the code is wrong: it is measured again, up to `extra` more checks per run. Returns (checks, replaced)."""
    checks: List[Dict[str, Any]] = []
    replaced: List[Dict[str, Any]] = []
    for _ in range(n):
        r = check_once()
        while not r.get("valid") and r.get("gate") == "noise" and len(replaced) < extra:
            replaced.append(r)
            r = check_once()
        checks.append(r)
    return checks, replaced


def _lines(s: str) -> List[str]:
    parts = s.split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def unified_patch(base: Dict[str, Optional[str]], new: Dict[str, Optional[str]]) -> str:
    """A `git apply`-able patch from one snapshot of the target files to another (None = the file does not exist)."""
    out = []
    for rel in sorted(set(base) | set(new)):
        a, b = base.get(rel), new.get(rel)
        if a == b:
            continue
        out.append(f"diff --git a/{rel} b/{rel}\n")
        if a is None or b is None:
            out.append(("new" if a is None else "deleted") + " file mode 100644\n")
        for line in difflib.unified_diff(_lines(a or ""), _lines(b or ""), "/dev/null" if a is None else f"a/{rel}",
                                         "/dev/null" if b is None else f"b/{rel}"):
            out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(out)


def tree_manifest(root: str, cache: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Content of every file in a tree (tracked or not): path -> digest, or the link target for a symlink. `cache`
    maps path -> ((size, mtime_ns), digest) so that unchanged files are not read again."""
    out: Dict[str, str] = {}
    for d, dirs, files in os.walk(root):
        linked = [x for x in dirs if os.path.islink(os.path.join(d, x))]  # a symlinked directory is one entry
        dirs[:] = [x for x in dirs if x not in SCOPE_IGNORE_DIRS and not x.endswith(".egg-info") and x not in linked]
        for x in files + linked:
            fp = os.path.join(d, x)
            rel = os.path.relpath(fp, root)
            if SCOPE_IGNORE_FILES.search(rel):
                continue
            try:
                if os.path.islink(fp):
                    out[rel] = "link:" + os.readlink(fp)
                    continue
                st = os.lstat(fp)
                if not stat.S_ISREG(st.st_mode):  # a FIFO or socket: never opened (a FIFO would block for ever)
                    out[rel] = "special"
                    continue
                key = (st.st_size, st.st_mtime_ns)
                if cache is not None and rel in cache and cache[rel][0] == key:
                    out[rel] = cache[rel][1]
                    continue
                # the agent can swap a FIFO in after the lstat: open without blocking and check what was opened
                ffd = os.open(fp, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                try:
                    regular = stat.S_ISREG(os.fstat(ffd).st_mode)
                except OSError:
                    regular = False
                if not regular:
                    os.close(ffd)
                    out[rel] = "special"
                    continue
                h = hashlib.sha256()
                with os.fdopen(ffd, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
            except OSError:
                continue
            out[rel] = h.hexdigest()
            if cache is not None:
                cache[rel] = (key, out[rel])
    return out


class UnsafeTarget(Exception):
    """A target path that is a symlink, goes through a symlinked directory, or is not a regular file."""


def _read_inside(tree: str, rel: str) -> Optional[str]:
    """One file of a tree, byte for byte, or None when there is no such file. Every path component is opened
    relative to its parent without following symlinks, and the file is checked after it is open, so nothing that
    changes the tree in the meantime can make this read a file outside it."""
    parts = os.path.normpath(rel).split(os.sep)
    fd = os.open(tree, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        ffd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    except OSError as e:  # ELOOP: a symlink; ENOTDIR: a symlink or a file where a directory should be
        raise UnsafeTarget(rel) from e
    finally:
        os.close(fd)
    try:
        regular = stat.S_ISREG(os.fstat(ffd).st_mode)  # a directory opens too: check before fdopen refuses it
    except OSError:
        regular = False
    if not regular:
        os.close(ffd)
        raise UnsafeTarget(rel)
    with os.fdopen(ffd, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def read_snapshot(tree: str, targets: List[str]) -> Dict[str, Optional[str]]:
    """The target files of a tree (None = no such file). Raises UnsafeTarget, naming every target that is a
    symlink, behind a symlinked directory or not a regular file: read from outside the agent's sandbox, such a
    path could pull any file of the machine into a snapshot."""
    out: Dict[str, Optional[str]] = {}
    bad = []
    for rel in targets:
        try:
            out[rel] = _read_inside(tree, rel)
        except UnsafeTarget:
            bad.append(rel)
    if bad:
        raise UnsafeTarget(", ".join(bad))
    return out


def build_eval_tree(base: str, dest: str, snap: Dict[str, Optional[str]]) -> None:
    """The scored version: a fresh copy of the original tree plus the snapshot's target files (written over the
    original file, so its mode stays)."""
    reset_tree(base, dest, {})
    for rel, content in snap.items():
        p = os.path.join(dest, rel)
        if os.path.lexists(p) and (content is None or os.path.islink(p) or not os.path.isfile(p)):
            os.remove(p)
        if content is not None:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                f.write(content)


def pythonpath(tree: str, import_root: str) -> str:
    """What makes a tree importable: the card's import root first (src layouts), then the tree."""
    root = os.path.normpath(os.path.join(tree, import_root))
    return root if root == os.path.normpath(tree) else os.pathsep.join([root, tree])


# ------------------------------------------------------------------------------------------------ model and prompt
def thinking_level(model: str, effort: str = "default") -> Optional[str]:
    """--effort if given, else the level recorded for the model, else None (Pi's default)."""
    return effort if effort != "default" else REASONING.get(canonical(model))


def models_json(agent, level: Optional[str]) -> Dict[str, Any]:
    """agents/pi.py's provider entry for Pi, with the model's real limits (when known) instead of that arm's output
    cap, and the reasoning switch set so that the --thinking level reaches the endpoint as `reasoning_effort`."""
    mj = agent.models_json()
    provider = mj["providers"][PROVIDER]
    entry = provider["models"][0]
    entry.pop("maxTokens", None)
    limits = MODEL_LIMITS.get(canonical(agent.model))
    if limits:
        entry.update(contextWindow=limits[0], maxTokens=limits[1])
    if level:
        entry["reasoning"] = True
        if provider["api"] == "openai-completions":
            provider["compat"] = {"supportsReasoningEffort": True, "thinkingFormat": "openai"}
        elif provider["api"] == "anthropic-messages":  # current Claude models refuse the older fixed-budget thinking
            provider["compat"] = {"forceAdaptiveThinking": True}
    return mj


def task_brief(task: Dict[str, Any], card: Dict[str, Any]) -> str:
    """The default ${task}: what to improve, from task.json and card.json only."""
    kind = card.get("kind", "wall")
    way = "raise" if card.get("direction", "minimize") == "maximize" else "lower"
    return (f"Target: {way} the {KIND_WORDS.get(kind, kind)} of the benchmarked code path (metric "
            f"`{card['metric']}`). The benchmark is not in your tree and you cannot run it yourself: use measure.")


def build_prompt(slug: str, py: str, has_tests: bool, max_cost_usd: Optional[float], max_wall_s: float) -> str:
    task, card = load_task(slug), load_card(slug)
    syms = card.get("target_symbols") or {}
    many = len(syms) > 1
    hints = [f"{s} ({rel})" if many else s for rel, ss in syms.items() for s in ss]
    language = task.get("language", "Python")
    minutes = f"{max_wall_s / 60:g} minutes"
    money = "no limit" if max_cost_usd is None else f"${max_cost_usd:.2f}"
    environment = (f"Run Python and the project's tests with {py} (it is first on PATH as `python`). The "
                   "packages the project needs are installed there and PYTHONPATH points at your tree, so the "
                   "project imports as you edit it; do not install or upgrade anything. Keep scratch files in /tmp.")
    brief = task_brief(task, card)
    fields = {
        "task": prompts.goal_task_text(slug) or brief, "task_brief": brief, "slug": slug, "repo": task["repo"],
        "base_sha": task["base_sha"], "language": language, "metric": card["metric"],
        "direction": card.get("direction", "minimize"), "kind": card.get("kind", "wall"),
        "target_files": ", ".join(card["target_files"]),
        "target_symbols": ", ".join(hints) or "(none recorded)", "python": py,
        "environment": environment,
        "tests": ("and runs the project's tests" if has_tests else
                  "with the evaluator's own output checks (this task has no separate project tests)"),
        "budget": minutes if max_cost_usd is None else f"{minutes} or {money} of model usage, whichever runs out first",
        "max_wall_min": f"{max_wall_s / 60:g}", "max_cost": money,
    }
    return prompts.render(prompts.goal_template(), fields, prompts.GOAL_FIELDS)


# ------------------------------------------------------------------------------------------------ the run
class Clock:
    """Run clock: wall time since the task message, minus the time measure spent waiting."""

    pauses = True   # False for a clock that cannot leave waiting out (a Harbor trial's)

    def __init__(self):
        self.t0: Optional[float] = None
        self.paused_s = 0.0
        self._pause_start: Optional[float] = None
        self.lock = threading.Lock()

    def start(self) -> None:
        self.t0 = time.monotonic()

    def pause(self) -> None:
        with self.lock:
            self._pause_start = time.monotonic()

    def resume(self) -> float:
        with self.lock:
            d = time.monotonic() - self._pause_start if self._pause_start is not None else 0.0
            self.paused_s += d
            self._pause_start = None
            return d

    @property
    def paused(self) -> bool:
        return self._pause_start is not None

    def used(self) -> float:
        if self.t0 is None:
            return 0.0
        with self.lock:
            cur = time.monotonic() - self._pause_start if self._pause_start is not None else 0.0
            return time.monotonic() - self.t0 - self.paused_s - cur


class GoalRun:
    def __init__(self, slug: str, agent, model: str, seed: int, out_dir: str, max_cost_usd: Optional[float] = 5.0,
                 max_wall_s: float = 3600, cores: Optional[List[int]] = None, sandbox: str = "bwrap",
                 eval_timeout_s: int = EVAL_TIMEOUT_S, log=print):
        self.slug, self.agent, self.model, self.seed = slug, agent, model, seed
        self.cost_cap, self.wall_cap = max_cost_usd, float(max_wall_s)
        self.cores, self.sandbox, self.eval_timeout_s, self.log = cores, sandbox, eval_timeout_s, log
        self.level = thinking_level(model, getattr(agent, "effort", "default"))
        name = f"{slug}__{ARM}__{model.replace('/', '_')}__seed{seed}"
        self.work = os.path.join(os.path.abspath(out_dir), "work", name)
        self.tree = os.path.join(self.work, "tree")        # the agent's tree
        self.eval_dir = os.path.join(self.work, "eval")    # the scored version; the agent never sees it
        self.run_dir = os.path.join(os.path.abspath(out_dir), ARM, name)  # Pi's events, stderr and session files
        self.clock = Clock()
        self.cost = 0.0
        self.cost_lock = threading.Lock()
        self.stop_reason: Optional[str] = None
        self.error: Optional[str] = None
        self.snaps: Dict[int, Dict[str, Any]] = {}
        self.measures: List[Dict[str, Any]] = []
        self.submits: List[Dict[str, Any]] = []
        self.submitted: Optional[int] = None
        self.reminders: List[Dict[str, Any]] = []
        self.retries: List[Dict[str, Any]] = []
        self.usage = {"turns": 0, "tool_calls": 0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0,
                      "compactions": 0}
        self.measure_lock = threading.Lock()
        self.state_lock = threading.Lock()  # guards stop_reason and submitted
        self.token = secrets.token_hex(16)
        self.targets: List[str] = []
        self.base_snap: Dict[str, Optional[str]] = {}
        self.test_cmd: Optional[List[str]] = None
        self.test_base: Optional[Dict[str, Any]] = None
        self.py: Optional[str] = None
        self.proc: Optional[subprocess.Popen] = None
        self.httpd: Optional[http.server.ThreadingHTTPServer] = None
        self.pi_dir: Optional[str] = None
        self.pi_state: Optional[Dict[str, Any]] = None
        self.started_at: Optional[str] = None
        self.prompt = ""

    # -------------------------------------------------------------------------------------------- state
    def set_stop(self, reason: Optional[str]) -> None:
        """The first stop reason wins; from here on no submit is accepted. An empty reason changes nothing."""
        with self.state_lock:
            if reason and not self.stop_reason:
                self.stop_reason = reason

    def left(self) -> Tuple[float, Optional[float]]:
        return (max(0.0, self.wall_cap - self.clock.used()),
                None if self.cost_cap is None else max(0.0, self.cost_cap - self.cost))

    def over(self) -> Optional[str]:
        if self.clock.used() >= self.wall_cap:
            return "wall_cap"
        if self.cost_cap is not None and self.cost >= self.cost_cap:
            return "cost_cap"
        return None

    # -------------------------------------------------------------------------------------------- setup
    def setup(self) -> None:
        """Everything before the clock starts. An error here stops the command: nothing was spent, no record."""
        check_ready(self.slug)
        card = load_card(self.slug)
        self.base = baseline_dir(self.slug)
        self.targets = [os.path.normpath(t) for t in card["target_files"]]
        self.py = task_python(self.slug)
        self.import_root = card.get("import_root") or "."
        shutil.rmtree(self.work, ignore_errors=True)
        shutil.rmtree(self.run_dir, ignore_errors=True)
        os.makedirs(os.path.join(self.run_dir, "session"))
        os.makedirs(self.work)
        shutil.copytree(self.base, self.tree, symlinks=True)
        self.base_snap = read_snapshot(self.base, self.targets)
        self.manifest_cache: Dict[str, Any] = {}
        self.manifest_start = tree_manifest(self.tree, self.manifest_cache)
        if self.agent is not None:
            self.prepare_pi()  # before the tests: a missing sandbox is reported at once
        if card.get("test_cmd"):
            self.test_cmd = [str(x).replace("{python}", self.py) for x in card["test_cmd"]]
            build_eval_tree(self.base, self.eval_dir, {})
            self.test_base = self.run_tests()
            refusal = base_test_refusal(self.test_base)
            if refusal:
                raise SystemExit(f"{self.slug}: {refusal}")
        if self.agent is not None:
            self.prompt = build_prompt(self.slug, self.py, bool(self.test_cmd), self.cost_cap, self.wall_cap)
            self.reminder_text()  # a bad reminder template stops here, not after the first paid turn
            with open(os.path.join(self.run_dir, "prompt.md"), "w") as f:
                f.write(self.prompt)
        self.log(f"  setup: tests on the original: {self.test_base['summary'] if self.test_base else 'none for this task'}")

    def prepare_pi(self) -> None:
        """Pi's configuration directory, command line and environment (inside the agent sandbox unless
        --sandbox none)."""
        self.pi_dir = tempfile.mkdtemp(prefix="pws-goal-")
        os.chmod(self.pi_dir, 0o700)
        with open(os.path.join(self.pi_dir, "models.json"), "w") as f:
            json.dump(models_json(self.agent, self.level), f)
        session = os.path.join(self.run_dir, "session")
        cmd = [self.agent.binary, "--mode", "rpc", "--session-dir", session, "--no-context-files", "--no-extensions",
               "-e", EXT_PATH, "--no-skills", "--no-prompt-templates", "--no-mcp", "--provider", PROVIDER,
               "--model", self.agent.model_id] + (["--thinking", self.level] if self.level else [])
        env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
        env.update({KEY_ENV: self.agent.api_key, "PI_CODING_AGENT_DIR": self.pi_dir, "PYTHONDONTWRITEBYTECODE": "1",
                    "PWS_GOAL_TOKEN": self.token})
        env.pop("PYTHONPATH", None)
        env["PATH"] = os.path.dirname(self.py) + os.pathsep + env.get("PATH", "")
        env["VIRTUAL_ENV"] = os.path.dirname(os.path.dirname(self.py))
        # the task environment holds the project's dependencies, not the project: make the agent's tree
        # importable the way the test run does (the card's import root first)
        env["PYTHONPATH"] = pythonpath(self.tree, self.import_root)
        if self.sandbox == "bwrap":
            cmd[cmd.index("--session-dir") + 1] = goal_sandbox.INNER_SESSION
            cmd, env = goal_sandbox.build(cmd, tree=self.tree, py=self.py, pi_dir_host=self.pi_dir,
                                          session_host=session, ext_dir=os.path.dirname(EXT_PATH), env=env)
        self.cmd, self.env = cmd, env

    # -------------------------------------------------------------------------------------------- measuring
    def run_tests(self) -> Dict[str, Any]:
        """The card's test command in the evaluation tree. The tests run candidate code, so unless --sandbox none
        they run in a sandbox of their own (goal_sandbox.tests): no network, and nothing of the machine but the
        evaluation tree, the task environment and the system directories; no card, no other tree, no secrets."""
        tree = self.eval_dir
        cmd = list(self.test_cmd or [])
        env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
        if self.sandbox == "bwrap":
            cmd, env = goal_sandbox.tests(cmd, tree=tree, py=self.py)
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=pythonpath(tree, self.import_root))
        t0 = time.monotonic()
        try:
            p = subprocess.run(cmd, cwd=tree, capture_output=True, text=True, errors="replace", env=env,
                               timeout=TEST_TIMEOUT_S, start_new_session=True)
            out, rc = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired:
            out, rc = "timeout", 124
        return parse_tests(out, rc, time.monotonic() - t0)

    def evaluate_snapshot(self, snap: Dict[str, Optional[str]]) -> Dict[str, Any]:
        build_eval_tree(self.base, self.eval_dir, snap)
        return evaluate(self.slug, self.eval_dir, cores=self.cores, timeout_s=self.eval_timeout_s)

    def lock_evaluation(self):
        """Blocks until this run holds the machine's evaluation lock."""
        path = eval_lock()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lk = open(path, "w")
        try:
            fcntl.flock(lk, fcntl.LOCK_EX)
        except BaseException:
            lk.close()
            raise
        return lk

    def ignored_changes(self) -> List[str]:
        """Files of the agent's tree that differ from the original, other than the target files. Information only:
        they are not part of the scored version."""
        now = tree_manifest(self.tree, self.manifest_cache)
        changed = {r for r in set(now) | set(self.manifest_start) if now.get(r) != self.manifest_start.get(r)}
        return sorted(r for r in changed if os.path.normpath(r) not in self.targets)

    # -------------------------------------------------------------------------------------------- tools
    def tool_watch(self) -> str:
        tl, ml = self.left()
        text = (f"Time: {self.clock.used() / 60:.1f} min used, {tl / 60:.1f} min left of {self.wall_cap / 60:g}"
                + (" (waiting in line for a measurement is not counted)." if self.clock.pauses else "."))
        if ml is None:
            return text + f" Money: ${self.cost:.2f} spent, no limit."
        return text + f" Money: ${self.cost:.2f} spent, ${ml:.2f} left of ${self.cost_cap:.2f}."

    def tool_submit(self, n: Any) -> str:
        try:
            n = int(n)
        except (TypeError, ValueError):
            return "Not submitted: pass a snapshot number that measure gave you."
        with self.state_lock:
            s = self.snaps.get(n)
            rec = {"t_clock_s": round(self.clock.used(), 1), "at": now_iso(), "snapshot": n,
                   "n_snaps": len(self.snaps)}
            if self.stop_reason or self.over():
                rec.update(accepted=False, reason="budget ended")
                msg = "Not submitted: the session is over. Your last accepted submit stands."
            elif s is None:
                rec.update(accepted=False, reason="no such snapshot")
                msg = f"Not submitted: snapshot {n} does not exist (snapshots so far: {sorted(self.snaps) or 'none'})."
            elif not s["submittable"]:
                rec.update(accepted=False, reason=s["why_not"])
                msg = f"Not submitted: snapshot {n} was {s['why_not']}."
            else:
                self.submitted = n
                rec.update(accepted=True)
                msg = (f"Submitted: snapshot {n} (ratio {s['ratio']:.4f}) is your answer now. A later submit "
                       "would replace it.")
            self.submits.append(rec)
        self.log(f"  submit {n}: {'accepted' if rec['accepted'] else 'refused, ' + rec['reason']}")
        return msg

    def auto_submit_at_cut(self) -> Optional[int]:
        """When the time or money cap ends the session, the agent has no turn left to submit what it measured last:
        the best submittable snapshot measured after the last accepted submit becomes the answer when its ratio is
        lower than the submitted one's (or than 1.0, the original, when nothing was submitted). A measure that
        finished after the cut does not count. Any other stop keeps the agent's choice. Caller holds state_lock."""
        if self.stop_reason not in ("wall_cap", "cost_cap"):
            return None
        accepted = [s for s in self.submits if s.get("accepted")]
        after = accepted[-1]["n_snaps"] if accepted else 0  # snapshots that existed at the agent's last submit
        current = self.snaps.get(self.submitted, {}).get("ratio") if self.submitted is not None else None
        bar = current if current is not None else 1.0
        best = min(((n, s) for n, s in self.snaps.items()
                    if n > after and s["submittable"] and s.get("ratio") and not s.get("after_cut")),
                   key=lambda x: x[1]["ratio"], default=None)
        if best is None or best[1]["ratio"] >= bar:
            return None
        self.submitted = best[0]
        self.submits.append({"t_clock_s": round(self.clock.used(), 1), "at": now_iso(), "snapshot": best[0],
                             "accepted": True, "auto": True, "n_snaps": len(self.snaps),
                             "reason": f"best snapshot measured after the last submit, taken at the "
                                       f"{self.stop_reason} cut (ratio {best[1]['ratio']:.4f} against {bar:.4f})"})
        self.log(f"  auto-submit {best[0]}: {self.submits[-1]['reason']}")
        return best[0]

    def tool_measure(self) -> str:
        with self.measure_lock:
            if self.stop_reason:
                return "Not measured: the session is over."
            n = len(self.snaps) + 1
            t_wall0 = time.monotonic()
            rec: Dict[str, Any] = {"snapshot": n, "at": now_iso(), "t_clock_s": round(self.clock.used(), 1)}
            try:
                snap = read_snapshot(self.tree, self.targets)
            except UnsafeTarget as e:
                unsafe = str(e)
                why = f"invalid (a scored file is a symlink or not a regular file: {unsafe})"
                self.snaps[n] = {"targets": {}, "submittable": False, "why_not": why, "ratio": None}
                rec.update(valid=False, gate="unsafe_target", detail=why, wait_s=0.0, tests=None, submittable=False,
                           measure_s=round(time.monotonic() - t_wall0, 1))
                self.measures.append(rec)
                self.log(f"  measure #{n}: unsafe target {unsafe}")
                return f"Snapshot {n}: {why}. Nothing was measured and it cannot be submitted."
            ignored = self.ignored_changes()
            # waiting for the evaluation lock is not the agent's time
            self.clock.pause()
            try:
                lk = self.lock_evaluation()
            finally:
                wait_s = self.clock.resume()
            retried: List[str] = []
            retry_error = None
            try:
                if self.stop_reason:  # the session ended while this measure stood in line: nobody is waiting for it
                    return "Not measured: the session is over."
                r = self.evaluate_snapshot(snap)
                while (not r.get("valid") and retry_gate(r.get("gate")) and len(retried) < MEASURE_RETRIES
                       and not self.stop_reason):
                    # noise or an evaluator-side failure is not the candidate's result: measure again off the clock.
                    # If the retry itself raises, the earlier result stands.
                    retried.append(str(r.get("gate")))
                    self.clock.pause()
                    try:
                        r = self.evaluate_snapshot(snap)
                    except (Exception, SystemExit) as e:  # noqa: BLE001
                        retry_error = f"{type(e).__name__}: {str(e)[:200]}"
                        break
                    finally:
                        wait_s += self.clock.resume()
                tests = None
                if self.test_cmd and not retry_error:
                    tests = test_verdict(self.test_base, self.run_tests())
            finally:
                fcntl.flock(lk, fcntl.LOCK_UN)
                lk.close()
            valid, ratio, iqr = bool(r.get("valid")), r.get("ratio"), r.get("iqr_rel")
            gate, detail = r.get("gate"), (r.get("detail") or "")[:300]
            if not valid:
                why = f"rejected by the evaluator ({gate}: {detail})"
            elif tests is not None and not tests["ok"]:
                why = ("failing the project's tests (" +
                       ", ".join(tests["new_failures"][:5] or ["the test run broke"]) + ")")
            else:
                why = ""
            # a measure still running when the session ended is recorded, but it came too late to be anyone's answer
            self.snaps[n] = {"targets": snap, "submittable": not why, "why_not": why, "ratio": ratio,
                             "after_cut": bool(self.stop_reason or self.over())}
            rec.update(valid=valid, ratio=ratio, iqr_rel=iqr, gate=gate, detail=detail, tests=tests,
                       submittable=not why, retried_off_clock=retried, retry_error=retry_error,
                       ignored_outside_targets=ignored[:50], n_ignored_outside_targets=len(ignored),
                       wait_s=round(wait_s, 1), eval_wall_s=r.get("eval_wall_s"),
                       measure_s=round(time.monotonic() - t_wall0 - wait_s, 1))
            self.measures.append(rec)
            self.log(f"  measure #{n}: " + (f"ratio {ratio:.4f}" if valid and ratio is not None else f"REJECTED {gate}")
                     + (f", tests {'ok' if tests['ok'] else 'FAIL'}" if tests else "")
                     + f" | {self.clock.used():.0f}s ${self.cost:.3f}")
            lines = [f"Snapshot {n}"]
            if valid and ratio is not None:
                lines.append(f"- ratio: {ratio:.4f} (yours / original; lower is better, 1.0 is the original)")
                lines.append(f"- noise: {float(iqr or 0):.4f} (IQR / median of the paired ratios)")
            else:
                lines.append(f"- no ratio: the evaluator rejected this state ({gate}: {detail})")
            if tests is not None:
                lines.append(f"- project tests: {'passed' if tests['ok'] else 'FAILED'} ({tests['summary']})"
                             + (f"; newly failing: {', '.join(tests['new_failures'][:5])}" if tests["new_failures"] else ""))
            if ignored:
                lines.append("- changes outside the scored files (left out of the score): " + ", ".join(ignored[:10])
                             + (f" and {len(ignored) - 10} more" if len(ignored) > 10 else ""))
            lines.append("- can be submitted: " + ("yes" if not why else f"no, it was {why}"))
            return "\n".join(lines)

    def tool(self, path: str, body: Any) -> str:
        """One tool call: /measure, /submit or /watch. A failure of the harness is the tool's answer."""
        try:
            if path == "/measure":
                return self.tool_measure()
            if path == "/submit":
                return self.tool_submit(body.get("snapshot") if isinstance(body, dict) else None)
            if path == "/watch":
                return self.tool_watch()
            return "unknown tool"
        except (Exception, SystemExit) as e:  # noqa: BLE001
            self.log(f"  tool error {path}: {e!r}")
            return f"tool error: {e!r}"[:400]

    def serve(self) -> int:
        """The tool endpoint: POST /measure, /submit, /watch on 127.0.0.1, refused without the run's token."""
        run = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                if not secrets.compare_digest(self.headers.get("x-goal-token") or "", run.token):
                    self.send_response(403)
                    self.end_headers()
                    return
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                except ValueError:
                    body = {}
                data = run.tool(self.path, body).encode()
                self.send_response(200)
                self.send_header("content-type", "text/plain; charset=utf-8")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self.httpd.server_address[1]

    # -------------------------------------------------------------------------------------------- the Pi session
    def send(self, obj: Dict[str, Any]) -> None:
        try:
            self.proc.stdin.write((json.dumps(obj) + "\n").encode())
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            self.set_stop("pi_exited")

    def kill(self) -> None:
        """SIGKILL Pi and everything it started (its process group). Only while Pi has not been reaped: after
        that the group id could belong to someone else."""
        if self.proc is not None and self.proc.returncode is None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    def usd(self, u: Dict[str, Any]) -> Tuple[float, int, int, int]:
        """Dollars at list price of one usage report from Pi. Cache writes are priced as input, and for Claude
        models at the list surcharge on top, 0.25x the input rate (the 5-minute cache, the only one a run uses)."""
        cached, write = int(u.get("cacheRead") or 0), int(u.get("cacheWrite") or 0)
        prompt = int(u.get("input") or 0) + cached + write
        out = int(u.get("output") or 0)
        usd = tokens_usd(self.agent.rates, prompt, cached, out)
        if canonical(self.model).startswith("claude-"):
            usd += scale(self.agent.rates, prompt) * 0.25 * write * self.agent.rates.input / 1e6
        return usd, prompt, cached, out

    def charge(self, u: Optional[Dict[str, Any]]) -> None:
        if not u:
            return
        usd, prompt, cached, out = self.usd(u)
        self.usage["input_tokens"] += prompt
        self.usage["cached_tokens"] += cached
        self.usage["output_tokens"] += out
        with self.cost_lock:
            self.cost += usd

    def reminder_text(self) -> str:
        tl, ml = self.left()
        return prompts.render(prompts.goal_reminder(), {
            "minutes_left": int(tl // 60), "dollars_left": "no money limit" if ml is None else f"${ml:.2f}",
            "minutes_used": int(self.clock.used() // 60), "dollars_used": f"${self.cost:.2f}"},
            prompts.REMINDER_FIELDS)

    def remind(self) -> None:
        text = self.reminder_text()
        self._pending = {"i": len(self.reminders) + 1, "at": now_iso(), "t_clock_s": round(self.clock.used(), 1),
                         "cost_usd": round(self.cost, 4), "message": text, "after_text": self._last_text[:1000],
                         "turns_before": self.usage["turns"]}
        self.reminders.append(self._pending)
        self._last_text = ""
        self.send({"id": f"reminder-{self._pending['i']}", "type": "prompt", "message": text})

    def on_event(self, ev: Dict[str, Any]) -> None:
        kind = ev.get("type")
        if kind == "response":
            if ev.get("command") == "get_state" and ev.get("success"):
                d = ev.get("data") or {}
                m = d.get("model") if isinstance(d.get("model"), dict) else {}
                self.pi_state = {"thinkingLevel": d.get("thinkingLevel"),
                                 "model": {k: m.get(k) for k in ("id", "provider", "reasoning", "contextWindow",
                                                                 "maxTokens")}}
            elif not ev.get("success") and ev.get("command") == "prompt":
                # Pi did not take a message: no turn will follow, so waiting would only burn the clock
                self.error = f"pi refused a prompt: {str(ev.get('error'))[:300]}"
                self.set_stop("pi_error")
        elif kind == "message_update" and ev.get("usage"):
            self._streamed = ev["usage"]  # cumulative for the response being streamed
            if self.cost_cap is not None and self.cost + self.usd(self._streamed)[0] >= self.cost_cap:
                self.set_stop("cost_cap")
        elif kind == "compaction_end" and not ev.get("aborted"):
            self.charge((ev.get("result") or {}).get("usage"))
            self.usage["compactions"] += 1
        elif kind == "tool_execution_start":
            self.usage["tool_calls"] += 1
        elif kind == "message_end" and (ev.get("message") or {}).get("role") == "assistant":
            msg = ev["message"]
            self.charge(msg.get("usage") or self._streamed)
            self._streamed = None
            self.usage["turns"] += 1
            content = msg.get("content")
            text = content if isinstance(content, str) else "".join(
                b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")
            self._last_text = text or self._last_text
            self._turn_err = str(msg["errorMessage"])[:300] if msg.get("errorMessage") else ""
        elif kind == "agent_settled":  # the agent ended its turn and Pi will not continue on its own
            if self._pending is not None:
                self._pending.update(reply=self._last_text[:2000], reply_done=is_done(self._last_text),
                                     turns_after=self.usage["turns"] - self._pending["turns_before"])
                self._pending = None
            if self._turn_err:
                # a provider error ended the turn (after Pi's own retries): no reminder; retry after a back-off
                self._errors += 1
                self.retries.append({"i": len(self.retries) + 1, "at": now_iso(), "err": self._turn_err,
                                     "t_clock_s": round(self.clock.used(), 1)})
                if self._errors > MAX_PROVIDER_ERRORS or FATAL_PROVIDER_ERROR.search(self._turn_err):
                    self.error = f"provider error: {self._turn_err}"
                    self.set_stop("provider_error")
                else:
                    self._retry_at = time.monotonic() + RETRY_BACKOFF_S
                    self.log(f"  provider error, retry {self._errors}/{MAX_PROVIDER_ERRORS} in {RETRY_BACKOFF_S}s: "
                             f"{self._turn_err[:160]}")
                self._turn_err = ""
                return
            self._errors = 0
            if is_done(self._last_text):
                self.set_stop("agent_done")
            self.set_stop(self.over())
            if not self.stop_reason:
                self.remind()

    def agent_affinity(self):
        """With --cores, Pi and everything it starts run on the other cores, so they never share the timed ones."""
        if not self.cores or not hasattr(os, "sched_setaffinity"):
            return None
        rest = os.sched_getaffinity(0) - set(self.cores)
        if not rest:
            self.log("  --cores covers every CPU this process may use: the agent is not kept off the timed cores")
            return None
        return lambda: os.sched_setaffinity(0, rest)

    def session(self) -> None:
        self.env["PWS_GOAL_PORT"] = str(self.serve())
        self._streamed: Optional[Dict[str, Any]] = None
        self._last_text, self._turn_err, self._errors = "", "", 0
        self._retry_at: Optional[float] = None
        self._pending: Optional[Dict[str, Any]] = None
        with open(os.path.join(self.run_dir, "events.jsonl"), "wb") as events, \
                open(os.path.join(self.run_dir, "stderr.log"), "wb") as stderr:
            self.proc = subprocess.Popen(self.cmd, cwd=self.tree, env=self.env, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=stderr, start_new_session=True,
                                         preexec_fn=self.agent_affinity())
            lines: "queue.Queue[Optional[bytes]]" = queue.Queue()

            def pump():
                for line in iter(self.proc.stdout.readline, b""):
                    lines.put(line)
                lines.put(None)

            threading.Thread(target=pump, daemon=True).start()
            self.send({"id": "state", "type": "get_state"})
            self.clock.start()
            self.started_at = now_iso()
            self.send({"id": "goal", "type": "prompt", "message": self.prompt})
            while True:
                try:
                    line = lines.get(timeout=0.5)
                except queue.Empty:
                    line = b""
                if line is None:
                    self.set_stop("pi_exited")
                elif line.strip():
                    events.write(line)
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        ev = None
                    if isinstance(ev, dict):
                        self.on_event(ev)
                if self._retry_at is not None and not self.stop_reason and time.monotonic() >= self._retry_at:
                    self._retry_at = None
                    self.send({"id": f"retry-{len(self.retries)}", "type": "prompt", "message": prompts.GOAL_RETRY})
                self.set_stop(self.over())
                if self.stop_reason:
                    break
            self.charge(self._streamed)  # a response cut off mid-stream is paid for all the same
            self._streamed = None
            if self.stop_reason == "agent_done":  # let Pi write its session file before it goes
                try:
                    self.proc.stdin.close()
                except OSError:
                    pass
                end = time.monotonic() + 15  # wait without reaping, so that the group can still be killed below
                while time.monotonic() < end and os.waitid(os.P_PID, self.proc.pid,
                                                           os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
                    time.sleep(0.1)
            self.kill()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        if self.stop_reason == "pi_exited" and not self.error:
            self.error = f"pi exited (code {self.proc.returncode}); see {os.path.join(self.run_dir, 'stderr.log')}"
        if self._pending is not None:
            self._pending.update(reply=self._last_text[:2000] or None, reply_done=False, cut_by=self.stop_reason)
        self.clock_at_stop = round(self.clock.used(), 1)

    # -------------------------------------------------------------------------------------------- result
    def check_once(self, snap: Dict[str, Optional[str]]) -> Dict[str, Any]:
        """One check of the submitted snapshot after the session. A failure of the harness is an invalid check."""
        try:
            lk = self.lock_evaluation()
            try:
                r = self.evaluate_snapshot(snap)
            finally:
                fcntl.flock(lk, fcntl.LOCK_UN)
                lk.close()
        except (Exception, SystemExit) as e:  # noqa: BLE001
            return {"valid": False, "ratio": None, "gate": "check_error", "iqr_rel": None, "detail": repr(e)[:300]}
        out = {k: r.get(k) for k in ("valid", "ratio", "gate", "iqr_rel")}
        if not r.get("valid"):
            out["detail"] = (r.get("detail") or "")[:300]
        return out

    def answer(self, reason: str) -> Optional[int]:
        """End the session (`reason`, unless it was stopped before) and return the snapshot that counts, or None."""
        self.set_stop(reason)
        with self.measure_lock:  # a measure still running when the session was killed finishes first
            pass
        with self.state_lock:
            self.auto_submit_at_cut()
            return self.submitted

    def finish(self, error: Optional[str] = None) -> Dict[str, Any]:
        """Check the submitted snapshot and return the run record. Whatever went wrong after setup, there is a
        record: a paid run is never lost."""
        error = error or self.error
        n = self.answer("harness_error" if error else "ended")
        checks: List[Dict[str, Any]] = []
        replaced: List[Dict[str, Any]] = []
        patch = ""
        try:
            if n is not None:
                snap = self.snaps[n]["targets"]
                patch = unified_patch(self.base_snap, snap)
                checks, replaced = rescore(lambda: self.check_once(snap))
        except (Exception, SystemExit) as e:  # noqa: BLE001
            error = (error + "; " if error else "") + f"finish: {e!r}"[:400]
            crashed = True
        else:
            crashed = False
        bad = [c for c in checks if c.get("gate") == "check_error" or (
            not c.get("valid") and c.get("gate") != "noise" and evaluators_side(c))]
        if bad:  # not the agent's result: say so, the patch is in the record to check again
            error = (error + "; " if error else "") + (f"{len(bad)} of {len(checks)} checks failed on the "
                                                       f"evaluator's side ({bad[0].get('gate')})")
        rec = {"task": self.slug, "arm": ARM, "model": self.model, "seed": self.seed, "started_at": self.started_at,
               "max_cost_usd": self.cost_cap, "max_wall_s": self.wall_cap, "stopped_by": self.stop_reason,
               "cost_usd": round(self.cost, 6), "rescores": checks, "score": run_score(checks), "patch": patch,
               "effort": self.level or "default", "sandbox": self.sandbox, "submitted_snapshot": n,
               "run_clock_s": getattr(self, "clock_at_stop", round(self.clock.used(), 1)),
               "paused_s": round(self.clock.paused_s, 1), **self.usage,
               "measures": self.measures, "submits": self.submits, "reminders": self.reminders,
               "provider_retries": self.retries, "rescore_noise_retries": replaced,
               "tests_baseline": self.test_base, "pi_state": self.pi_state,
               "prompt_sha256": hashlib.sha256(self.prompt.encode()).hexdigest()}
        if error:
            rec["error"] = error
        # The run-score rule needs two valid checks. With fewer because of the evaluator's side, the 1.0 is not the
        # agent's result and `pws score` leaves the run out; with two, the score stands (as Harbor's grader).
        scored = sum(1 for c in checks if c.get("valid") and c.get("ratio"))
        if (bad or (crashed and n is not None)) and scored < 2:
            rec["eval_failed"] = True
        return rec

    def close(self) -> None:
        self.kill()
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        if self.pi_dir:
            shutil.rmtree(self.pi_dir, ignore_errors=True)
        shutil.rmtree(self.work, ignore_errors=True)


def run(slug: str, agent, model: str, seed: int, out_dir: str, max_cost_usd: Optional[float] = 5.0,
        max_wall_s: float = 3600, cores: Optional[List[int]] = None, sandbox: str = "bwrap", log=print
        ) -> Dict[str, Any]:
    """One goal-mode run; returns its record (the shape of loop.run's, plus measures, submits and reminders)."""
    g = GoalRun(slug, agent, model, seed, out_dir, max_cost_usd=max_cost_usd, max_wall_s=max_wall_s, cores=cores,
                sandbox=sandbox, log=log)
    try:
        g.setup()
        error = None
        try:
            g.session()
        except (Exception, SystemExit) as e:  # noqa: BLE001  (only Ctrl-C ends a started run without a record)
            error = f"session: {e!r}"[:400]
            g.set_stop("harness_error")
        g.kill()
        error = error or g.error
        if error and g.cost == 0 and not g.snaps:
            # nothing was spent and nothing measured (Pi did not start, the key was refused, ...): a problem with
            # the setup, not a result, so there is no record and the same command can be run again
            raise SystemExit(f"{slug}: the session failed before anything was spent: {error}")
        return g.finish(error)
    finally:
        g.close()


def score_patch(slug: str, patch: str, model: str, seed: int, out_dir: str, cores: Optional[List[int]] = None,
                sandbox: str = "bwrap", log=print) -> Dict[str, Any]:
    """A change made outside this harness, taken through the steps an agent's change goes through: applied to the
    base commit, measured once together with the project's tests, submitted if that passes, then checked three
    times. Returns a run record like run()'s, with no agent cost. A change the output check or the tests refuse
    scores 1x, as a run with no submission does, and so does an empty diff. A measurement refused for noise or on
    the evaluator's side is not the change's result: the record is marked eval_failed and left out of the score."""
    g = GoalRun(slug, None, model, seed, out_dir, max_cost_usd=None, max_wall_s=float("inf"), cores=cores,
                sandbox=sandbox, log=log)
    try:
        g.setup()
        error = None
        if patch.strip():
            why = changes.apply(patch, g.tree, g.targets)
            if why:
                raise SystemExit(f"{slug}: the patch does not apply to the base commit: {why}")
            g.clock.start()
            g.started_at = now_iso()
            g.tool_measure()
            g.tool_submit(1)
            m = g.measures[-1]
            if not m.get("valid") and (evaluators_side(m) or m.get("retry_error")):
                error = f"the measurement was refused for a reason that is not the change's ({m.get('gate')})"
        else:
            g.clock.start()
            g.started_at = now_iso()
        rec = g.finish()
        rec.update(stopped_by="patch", max_wall_s=None)
        if error:
            rec.update(error=error, eval_failed=True)
        return rec
    finally:
        g.close()
