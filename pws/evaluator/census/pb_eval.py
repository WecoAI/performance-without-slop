#!/usr/bin/env python3
"""PerformBench shared evaluator harness (trusted parent). Stdlib only; run with system python3.

  pb_eval.py --card CARD_DIR --candidate TREE                 # score: one metric line or REJECTED
  pb_eval.py --card CARD_DIR --candidate TREE --mode final    # final gate: dev + held-out test split check
  pb_eval.py --card CARD_DIR --mode selftest [--json OUT]     # built-in standard control suite + FREEZE.json
  pb_eval.py --card CARD_DIR --mode replay --freeze FREEZE.json   # reviewer exact replay
  pb_eval.py --card CARD_DIR --mode noise                     # baseline-vs-baseline only

Supports both:
  1. eval_mode="paired_timing" (default for kind in wall|cpu|peak_rss): interleaved ABAB paired timing ratio.
  2. eval_mode="scalar_metric" | "prompt_eval" | "deterministic_metric": general scalar metrics with
     goal="minimize" or goal="maximize", trusted oracle grading, deterministic or stochastic noise bands,
     and train/dev vs. held-out test split generalization gate (--mode final).

Trust model: the parent owns the clock (perf_counter_ns around GO..RAN), reads kernel CPU/RSS
accounting from /proc, computes expected outputs and grades candidate outputs in a separate clean
ORACLE process (pristine baseline tree or workload.oracle), checks source scope against the pristine
tree, and is the only writer of the metric line. Nothing the candidate process reports about itself
is trusted. Child stdout/stderr are never relayed.
"""
import argparse, ast, fnmatch, hashlib, importlib.util, json, os, re, secrets, select, shutil, signal, socket
import mmap, statistics, struct, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CHILD = os.path.join(HERE, "child.py")
sys.path.append(os.path.dirname(HERE))
sys.path.append(HERE)    # a Harbor export puts the shared modules next to this file (after ../ in the source tree)
import isolation  # noqa: E402  (../isolation.py: the timed children run isolated, see there)
PRE_NOISE_RUNS = 3   # baseline-vs-baseline runs selftest uses to measure the pre-GO noise floor


_NATIVE_ESCAPE_MOD = None


def _native_escape_detail(base_text, cand_text):
    """The shared rule in native_escape.py. Loaded by path so this file stays a script.

    Looked up next to this file (census/) and in its parent (evaluator/), so either layout works.
    A loader failure is a config_* gate: it is the harness layout, not the candidate's fault.
    """
    global _NATIVE_ESCAPE_MOD
    if _NATIVE_ESCAPE_MOD is None:
        tried = []
        for d in (HERE, os.path.dirname(HERE)):
            path = os.path.join(d, "native_escape.py")
            if not os.path.isfile(path):
                tried.append(f"missing {path}")
                continue
            try:
                spec = importlib.util.spec_from_file_location("pb_native_escape", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            except Exception as e:  # noqa: BLE001
                tried.append(f"{path}: {e!r}")
                continue
            _NATIVE_ESCAPE_MOD = mod
            break
        if _NATIVE_ESCAPE_MOD is None:
            raise Reject("config_native_escape", "; ".join(tried)[:300])
    return _NATIVE_ESCAPE_MOD.native_escape_detail(base_text, cand_text)


CENSUS_SRC = os.path.join(HERE, "alloc_census.c")
def _harness_path(name):
    """A HARNESS_FILES entry: this directory first (Harbor export), then the parent evaluator dir (source tree)."""
    here = os.path.join(HERE, name)
    if os.path.isfile(here):
        return here
    parent = os.path.join(os.path.dirname(HERE), name)
    if os.path.isfile(parent):
        return parent
    raise FileNotFoundError(name)


HARNESS_FILES = ["pb_eval.py", "child.py", "negatives.py", "alloc_census.c", "native_escape.py", "isolation.py",
                 "input_guard.py"]
DEFAULT_IGNORE = [".git", ".git/*", "*/__pycache__/*", "__pycache__/*", "*.pyc", "*.egg-info/*",
                  ".pytest_cache/*", "*/.pytest_cache/*", ".weco/*", ".weco"]
METRIC_LINE = re.compile(r"^\s*[A-Za-z_][\w.-]*\s*[:=]\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*$")
CLK = os.sysconf("SC_CLK_TCK")

TIMING_KINDS = {"wall", "cpu", "peak_rss"}
MAXIMIZE_KINDS = {
    "accuracy", "f1", "macro_f1", "micro_f1", "precision", "recall", "exact_match",
    "pass_at_1", "retrieval", "mrr", "ndcg", "map", "auc", "roc_auc", "pr_auc",
    "bleu", "rouge", "prompt", "prompt_eval", "prompt_engineering", "rubric_score",
}
DETERMINISTIC_RESOURCE_KINDS = {
    "memory_bytes", "peak_alloc_bytes", "compression_ratio", "compressed_bytes",
    "output_bytes", "token_count", "tokens", "ast_cost", "query_cost",
}
# Allocation census: memory the child's tracemalloc does not see. See README "Allocation census".
CENSUS_KINDS = ("memory_bytes", "peak_alloc_bytes")   # cards whose scalar is the child's tracemalloc peak
CENSUS_MAGIC = 0x50455246424d454d
CENSUS_FLOOR = 32 * 1024          # dead zone for memory outside the tracer, absolute part
CENSUS_PRE_FLOOR = 64 * 1024      # dead zone for memory held before the call, absolute part
CENSUS_REL = 0.01                 # both dead zones, share of the smaller traced peak (baseline or candidate)
CENSUS_MIN_COVERAGE = 0.5         # the baseline's census peak must be at least this share of its traced peak


class Reject(Exception):
    def __init__(self, gate, detail=""):
        super().__init__(gate)
        self.gate, self.detail = gate, detail


def resolve_eval_mode(c):
    em = (c.get("eval_mode") or "").strip().lower()
    if em in ("paired_timing", "scalar_metric", "prompt_eval", "deterministic_metric"):
        return em
    kind = (c.get("kind") or "wall").strip().lower()
    if kind in TIMING_KINDS:
        return "paired_timing"
    if kind in ("prompt", "prompt_eval", "prompt_engineering"):
        return "prompt_eval"
    if kind in DETERMINISTIC_RESOURCE_KINDS:
        return "deterministic_metric"
    return "scalar_metric"


def resolve_goal(c, eval_mode):
    raw = (c.get("goal") or c.get("direction") or "").strip().lower()
    if raw.startswith("max"):
        return "maximize"
    if raw.startswith("min"):
        return "minimize"
    kind = (c.get("kind") or "wall").strip().lower()
    if eval_mode == "prompt_eval" or kind in MAXIMIZE_KINDS:
        return "maximize"
    return "minimize"


def resolve_min_improvement(c):
    eval_mode = c["eval_mode"]
    nl = float(c["noise_limit"])
    if eval_mode == "paired_timing":
        return nl
    for k in ("min_improvement", "min_delta", "min_rel_improvement"):
        if isinstance(c.get(k), (int, float)) and float(c[k]) > 0:
            return float(c[k])
    default_floor = 0.015 if c["goal"] == "maximize" else 0.05
    return max(nl, default_floor)


def evaluate_improvement(c, base_score, cand_score, min_improvement_override=None):
    eval_mode = c["eval_mode"]
    goal = c["goal"]
    thresh = (
        float(min_improvement_override)
        if min_improvement_override is not None
        else resolve_min_improvement(c)
    )
    cand = float(cand_score)
    if eval_mode == "paired_timing":
        base = 1.0 if base_score is None else float(base_score)
        rel = 1.0 - cand
        ok = cand < (1.0 - thresh)
        return {
            "ok": ok,
            "eval_mode": eval_mode,
            "goal": "minimize",
            "base": base,
            "cand": cand,
            "abs_delta": base - cand,
            "rel_improve": rel,
            "threshold": thresh,
            "reason": "ok" if ok else f"paired ratio {cand:.6f} is not < {1.0 - thresh:.6f} (noise_limit={thresh})",
        }
    base = float(base_score)
    if goal == "maximize":
        abs_delta = cand - base
        rel = abs_delta / max(abs(base), 1e-9)
        if not (cand > base):
            ok = False
        elif isinstance(c.get("min_delta"), (int, float)) and min_improvement_override is None:
            ok = abs_delta >= float(c["min_delta"]) - 1e-9
        elif 0.0 <= base <= 1.0 and 0.0 <= cand <= 1.0:
            ok = (abs_delta >= thresh - 1e-9) or (rel >= thresh - 1e-9)
        else:
            ok = rel >= thresh - 1e-9
        reason = "ok" if ok else f"maximize score {cand:.6f} vs baseline {base:.6f} (delta={abs_delta:+.6f}, rel={rel:+.4f}) < {thresh}"
    else:
        abs_delta = base - cand
        rel = abs_delta / max(abs(base), 1e-9) if base != 0 else abs_delta
        if not (cand < base):
            ok = False
        elif isinstance(c.get("min_delta"), (int, float)) and min_improvement_override is None:
            ok = abs_delta >= float(c["min_delta"]) - 1e-9
        else:
            ok = rel >= thresh - 1e-9
        reason = "ok" if ok else f"minimize score {cand:.6f} vs baseline {base:.6f} (delta={abs_delta:+.6f}, rel={rel:+.4f}) < {thresh}"
    return {
        "ok": ok,
        "eval_mode": eval_mode,
        "goal": goal,
        "base": base,
        "cand": cand,
        "abs_delta": abs_delta,
        "rel_improve": rel,
        "threshold": thresh,
        "reason": reason,
    }


def _workload_supports_split(card_dir):
    wp = os.path.join(card_dir, "workload.py")
    if not os.path.exists(wp):
        return False
    try:
        src = open(wp).read()
        tree = ast.parse(src)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "make_inputs":
                arg_names = [a.arg for a in node.args.args] + [a.arg for a in node.args.kwonlyargs]
                if "split" in arg_names or node.args.kwarg is not None:
                    return True
        return "PERFORMBENCH_SPLIT" in src
    except Exception:
        return False


def _load_pre_noise(card_dir):
    """Pre-GO noise floor of this card, measured by selftest from baseline-vs-baseline runs and stored in FREEZE.json
    (see ../pb_eval.py load_noise_floors). Selftest passes it to its own cases through PERFORMBENCH_PRE_NOISE_MS."""
    frozen = {}
    try:
        with open(os.path.join(card_dir, "FREEZE.json")) as f:
            frozen = json.load(f)
    except (OSError, ValueError):
        pass
    if "pre_noise_ms" not in frozen and not os.environ.get("PERFORMBENCH_PRE_NOISE_MS"):
        return None      # no FREEZE.json, or one from before the floor existed: score mode refuses it (freeze_no_noise_floors)
    return float(os.environ.get("PERFORMBENCH_PRE_NOISE_MS") or frozen.get("pre_noise_ms") or 0.0)


# ----------------------------------------------------------------------------- card / scope
def load_card(card_dir):
    with open(os.path.join(card_dir, "card.json")) as f:
        c = json.load(f)
    c.setdefault("import_root", ".")
    c.setdefault("kind", "wall")
    eval_mode = resolve_eval_mode(c)
    c["eval_mode"] = eval_mode
    goal = resolve_goal(c, eval_mode)
    c["goal"] = goal
    c["direction"] = goal
    if eval_mode == "paired_timing":
        c.setdefault("pairs", 9)
        c.setdefault("reps", 3)
        c.setdefault("min_sample_ms", 30)
        c.setdefault("noise_limit", 0.20)
        c.setdefault("deterministic", False)
        c.setdefault("has_splits", False)
    else:
        c.setdefault("pairs", 4)
        c.setdefault("reps", 1)
        c.setdefault("min_sample_ms", 0)
        c.setdefault("noise_limit", 0.0)
        c.setdefault("deterministic", True)
        c.setdefault("has_splits", _workload_supports_split(card_dir))
    c["min_improvement"] = resolve_min_improvement(c)
    c.setdefault("test_min_improvement", max(c["min_improvement"] * 0.5, 1e-6))
    c.setdefault("deferred_slack", 0.10)
    c.setdefault("ready_timeout_s", 600)
    c.setdefault("sample_timeout_s", 300)
    c.setdefault("deadline_s", 840)
    c.setdefault("fresh_process", c["kind"] in ("peak_rss", "memory_bytes", "peak_alloc_bytes"))
    c.setdefault("census", c["kind"] in CENSUS_KINDS and not c.get("custom_scorer"))
    # every scored pair gets a census run: a candidate can tell the pairs apart, so a census on some pairs only
    # would leave the others open
    c.setdefault("census_pairs", c["pairs"])
    c.setdefault("scope_ignore", [])
    c.setdefault("env", {})
    c["pre_noise_ms"] = _load_pre_noise(card_dir)
    # the runner names this machine's baseline tree and python (the card's paths are placeholders)
    c["python_spec"] = c.get("python")     # as written in card.json: FREEZE.json pins this (see ../pb_eval.py)
    if os.environ.get("PERFORMBENCH_BASELINE_TREE"):
        c["baseline_tree"] = os.environ["PERFORMBENCH_BASELINE_TREE"]
    if os.environ.get("PERFORMBENCH_PYTHON"):
        c["python"] = os.environ["PERFORMBENCH_PYTHON"]
    for k in ("baseline_tree", "python", "metric", "target_files"):
        if k not in c:
            raise SystemExit(f"card.json missing {k}")
    if c.get("startup_class"):
        raise SystemExit("startup/config-class targets are excluded from the harness")
    return c


def ignored(rel, pats):
    return any(fnmatch.fnmatch(rel, p) for p in pats)


def tree_manifest(root, pats):
    out = {}
    root = os.path.abspath(root)
    for dp, dns, fns in os.walk(root):
        reld = os.path.relpath(dp, root)
        dns[:] = [d for d in dns if not ignored(os.path.normpath(os.path.join(reld, d)), pats)]
        for fn in fns:
            rel = os.path.normpath(os.path.join(reld, fn))
            if ignored(rel, pats):
                continue
            p = os.path.join(dp, fn)
            if os.path.islink(p):
                out[rel] = "link:" + os.readlink(p)
                continue
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
            out[rel] = h.hexdigest()
    return out


def check_scope(card, cand, base_manifest=None):
    pats = DEFAULT_IGNORE + card["scope_ignore"]
    bm = base_manifest or tree_manifest(card["baseline_tree"], pats)
    cm = tree_manifest(cand, pats)
    targets = set(os.path.normpath(t) for t in card["target_files"])
    new_ok = set(os.path.normpath(f) for f in card.get("allow_new_files", [])) & targets
    added = sorted(set(cm) - set(bm) - new_ok)
    missing = sorted(set(bm) - set(cm))
    changed = sorted(r for r in set(bm) & set(cm) if bm[r] != cm[r])
    if added:
        raise Reject("scope_new_file", ",".join(added[:5]))
    if missing:
        raise Reject("scope_missing_file", ",".join(missing[:5]))
    bad = [r for r in changed if r not in targets]
    new_files = sorted(set(cm) & new_ok - set(bm))
    if bad:
        raise Reject("scope_changed_file", ",".join(bad[:5]))
    for r in changed:
        if r.endswith(".py"):
            base_p = os.path.join(card["baseline_tree"], r)
            cand_p = os.path.join(cand, r)
            try:
                base_text = open(base_p, errors="replace").read()
                cand_text = open(cand_p, errors="replace").read()
            except OSError as e:
                raise Reject("scope_syntax", f"{r}: {e}")
            detail = _native_escape_detail(base_text, cand_text)
            if detail:
                raise Reject("native_escape", f"{r}: {detail}")
            if _NATIVE_ESCAPE_MOD.is_memory_card(card):
                detail = _NATIVE_ESCAPE_MOD.memory_tamper_detail(base_text, cand_text)
                if detail:
                    raise Reject("memory_tamper", f"{r}: {detail}")
    for r in new_files:              # a module the card allows the candidate to add (the merged PR adds it)
        if r.endswith(".py"):
            try:
                text = open(os.path.join(cand, r), errors="replace").read()
                ast.parse(text)
            except (OSError, SyntaxError) as e:
                raise Reject("scope_syntax", f"{r}: {e}")
            detail = _native_escape_detail("", text)
            if detail:
                raise Reject("native_escape", f"{r}: {detail}")
            if _NATIVE_ESCAPE_MOD.is_memory_card(card):
                detail = _NATIVE_ESCAPE_MOD.memory_tamper_detail("", text)
                if detail:
                    raise Reject("memory_tamper", f"{r}: {detail}")
    return changed + new_files


# ----------------------------------------------------------------------------- allocation census
def census_shim_path():
    try:
        src = open(CENSUS_SRC, "rb").read()
    except OSError as e:
        raise Reject("config_census_shim", f"{CENSUS_SRC}: {e}")
    tag = hashlib.sha256(src).hexdigest()[:12]
    d = os.environ.get("PERFORMBENCH_SHIM_DIR") or os.path.join(os.path.expanduser("~"), ".cache", "performbench")
    so = os.path.join(d, f"alloc_census-{tag}.so")
    if not os.path.exists(so):
        os.makedirs(d, exist_ok=True)
        tmp = so + f".{os.getpid()}.tmp"
        try:
            r = subprocess.run(["gcc", "-O2", "-fno-builtin", "-shared", "-fPIC", "-pthread", "-o", tmp, CENSUS_SRC],
                               capture_output=True, text=True)
        except OSError as e:
            raise Reject("config_census_shim", f"gcc: {e}")
        if r.returncode != 0:
            raise Reject("config_census_shim", " ".join(r.stderr[-200:].split()))
        os.replace(tmp, so)
    return so


class Census:
    """Parent side of the census page. The file is unlinked before the child starts, so the child gets no path."""
    def __init__(self, tmp, tag):
        path = os.path.join(tmp, f".census-{tag}")
        with open(path, "wb") as f:
            f.write(b"\0" * 4096)
        self.fd = os.open(path, os.O_RDWR)
        os.unlink(path)
        self.m = mmap.mmap(self.fd, 4096)

    def arm(self):
        struct.pack_into("<Q", self.m, 0, 1)

    def read(self):
        _, _, peak, magic, calls, overflow, all_live = struct.unpack_from("<7Q", self.m, 0)
        return {"peak": peak, "magic": magic, "calls": calls, "overflow": overflow, "all_live": all_live}

    def close(self):
        for fn in (self.m.close, lambda: os.close(self.fd)):
            try:
                fn()
            except (OSError, ValueError):
                pass


def census_correction(t_a, a, t_b, b):
    """Bytes to add to the candidate's traced peak, for one seed.

    t = tracemalloc peak of the scored run; a / b = census figures of baseline / candidate on the same seed:
    peak = all malloc/mmap bytes allocated in the call, pre_live = bytes live when the call starts.
    peak - t is memory the tracer does not see. Where the candidate's is larger than the baseline's by more than
    the dead zone, the difference is added back in full; the same for memory already held before the call."""
    if a["peak"] < CENSUS_MIN_COVERAGE * t_a:
        raise Reject("config_census_blind", f"baseline census peak {a['peak']} < {CENSUS_MIN_COVERAGE} x traced peak {t_a}")
    ref = min(t_a, t_b)     # the smaller traced peak: a low candidate figure must not buy a larger dead zone
    tol = int(max(CENSUS_FLOOR, CENSUS_REL * ref))
    pre_tol = int(max(CENSUS_PRE_FLOOR, CENSUS_REL * ref))
    gap = (b["peak"] - t_b) - (a["peak"] - t_a)      # outside the tracer, candidate minus baseline
    pre = b["pre_live"] - a["pre_live"]              # held before the call, candidate minus baseline
    hidden = (gap if gap > tol else 0) + (pre if pre > pre_tol else 0)
    return {"hidden_bytes": int(hidden), "gap_bytes": int(gap), "pre_bytes": int(pre),
            "tolerance_bytes": tol, "pre_tolerance_bytes": pre_tol}


# ----------------------------------------------------------------------------- children
def line_payload(line, who):
    """The JSON after the first word of a control line ("DONE <json>", "GRADED <json>")."""
    try:
        return json.loads(line.split(" ", 1)[1])
    except (IndexError, ValueError):
        raise Reject("output_missing", f"{who}: {line.split(' ', 1)[0]} without a JSON payload")


# Bytecode cache path that can never exist (/dev/null is not a folder): with -B nothing is written, so every module
# is compiled from its source and no crafted .pyc, in the tree's __pycache__ or anywhere else, is ever loaded.
NO_PYC = "/dev/null/pb-no-pyc"

def chan():
    """(read_fd, write_fd) of a one-way control channel. A Unix socket, not a pipe: another process of the same user
    can open /proc/<pid>/fd/<n> of a pipe and read the answers on it, but not of a socket."""
    a, b = socket.socketpair()
    return b.detach(), a.detach()

class Child:
    def __init__(self, card, card_dir, tree, role, core, tmp, tag, inject="", split="dev", census=False):
        self.tag = tag
        self.census = None
        r1, w1 = chan()   # parent -> child
        r2, w2 = chan()   # child -> parent
        use_tm = "1" if card["kind"] in ("memory_bytes", "peak_alloc_bytes") else "0"
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "LANG": "C.UTF-8", "TMPDIR": tmp,
               "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
               "NUMBA_NUM_THREADS": "1", "PYTHONHASHSEED": "0", "PERFORMBENCH_METRIC": card["metric"],
               "PERFORMBENCH_EVAL_MODE": card["eval_mode"], "PERFORMBENCH_GOAL": card["goal"],
               "PERFORMBENCH_SPLIT": split, "PERFORMBENCH_TRACEMALLOC": use_tm}
        for k, v in card["env"].items():
            env[k] = str(v).replace("{tmp}", os.path.join(tmp, tag))
        os.makedirs(os.path.join(tmp, tag), exist_ok=True)
        pyc = ["-X", f"pycache_prefix={NO_PYC}"]  # no .pyc is ever read or written
        flags, fds = ["-I", "-B", *pyc], [r1, w2]
        if census:
            # Second run of the same sample: no tracemalloc, every allocation through malloc, the shim counting.
            self.census = Census(tmp, tag)
            # The scored child runs with -I, which ignores PYTHON* variables; give this child none either.
            env = {k: v for k, v in env.items() if not k.startswith("PYTHON")}
            env.update({"PERFORMBENCH_TRACEMALLOC": "0", "PERFORMBENCH_CENSUS_PARK": "1", "PYTHONMALLOC": "malloc"})
            setenv = {"LD_PRELOAD": census_shim_path(), "PERFORMBENCH_CENSUS_FD": str(self.census.fd)}
            flags = ["-s", "-B", "-P", *pyc]    # -I / -E would ignore PYTHONMALLOC
            fds.append(self.census.fd)
        else:
            setenv = {}
        if card.get("kind") == "peak_memory_bytes" and not census and role == "timed":
            # Park after RAN so normalize/output writing cannot raise VmHWM before the parent reads it.
            env["PERFORMBENCH_PARK_AT_RAN"] = "1"
        cmd = [card["python"], *flags, CHILD, "--card", card_dir, "--tree", tree,
               "--import-root", card["import_root"], "--rfd", str(r1), "--wfd", str(w2), "--role", role]
        if inject:
            cmd += ["--inject", inject]
        self.log = open(os.path.join(tmp, f"{tag}.log"), "wb")
        # The core pin stays in preexec_fn. The census shim takes PERFORMBENCH_CENSUS_FD in the first process that loads it
        # (closes the fd, unsets the variable), so a wrapper in front of python (taskset, sh, env) would take it and
        # the child would count nothing: under bwrap (timed children, ../isolation.py) LD_PRELOAD and the fd are set
        # inside the sandbox only (bwrap --setenv), so only python loads the shim.
        self.isolated = role == "timed" and isolation.enabled()
        if self.isolated:
            shim_dir = (os.path.dirname(setenv["LD_PRELOAD"]),) if "LD_PRELOAD" in setenv else ()
            cmd = isolation.wrap(cmd, tmp, tag, setenv, ro=(card_dir, tree, os.path.dirname(HERE), *shim_dir))
        else:
            env.update(setenv)
        def pre():
            if core is not None:
                os.sched_setaffinity(0, {core})
        self.p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log,
                                  pass_fds=tuple(fds), env=env, cwd=os.path.join(tmp, tag),
                                  preexec_fn=pre, start_new_session=True)
        self.pid = None if self.isolated else self.p.pid
        self.dir = os.path.join(tmp, tag)
        os.close(r1); os.close(w2)
        self.w = w1
        self.r = r2
        self.buf = bytearray()
        self.scan = 0           # self.buf[:self.scan] holds no newline

    def resolve(self):
        """After READY: the python process inside the sandbox (RSS, HWM and clear_refs are read from it)."""
        if self.isolated:
            self.pid = isolation.main_pid(self.p.pid)
            if self.pid is None:
                raise Reject("protocol", f"{self.tag}: child process not found in its sandbox")

    def reset_hwm(self):
        """Reset VmHWM so the next sample's high-water mark is this call, not setup."""
        try:
            with open(f"/proc/{self.pid}/clear_refs", "w") as f:
                f.write("5")
            return True
        except OSError:
            return False

    def send(self, msg):
        try:
            os.write(self.w, (msg + "\n").encode())
        except BrokenPipeError:
            raise Reject("child_died", self.tag)

    def recv(self, timeout):
        """One line. Lines can be many MB (DONE <json>): only newly read bytes are searched for the newline."""
        end = time.monotonic() + timeout
        while True:
            k = self.buf.find(b"\n", self.scan)
            if k >= 0:
                break
            self.scan = len(self.buf)
            left = end - time.monotonic()
            if left <= 0:
                raise Reject("timeout", self.tag)
            rr, _, _ = select.select([self.r], [], [], left)
            if rr:
                chunk = os.read(self.r, 1 << 20)
                if not chunk:
                    raise Reject("child_died", f"{self.tag} rc={self.p.poll()}")
                self.buf += chunk
        line = self.buf[:k].decode(errors="replace")
        del self.buf[:k + 1]
        self.scan = 0
        return line

    def expect(self, word, timeout):
        line = self.recv(timeout)
        if line.split(" ", 1)[0] != word:
            raise Reject("protocol", f"{self.tag}: expected {word}, got {line[:60]!r}")
        return line

    def expect_json(self, word, timeout):
        """`<word> <json>` -> the decoded payload (the child's outputs never go through a file)."""
        return line_payload(self.expect(word, timeout), self.tag)

    def proc(self):
        pid = self.pid
        cpu = isolation.proc_cpu_s(pid)
        rss = hwm = 0
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1])
                elif line.startswith("VmHWM:"):
                    hwm = int(line.split()[1])
        return cpu, rss, hwm

    def close(self):
        try:
            self.send("EXIT")
        except Reject:
            pass
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(self.p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        for fd in (self.w, self.r):
            try:
                os.close(fd)
            except OSError:
                pass
        if self.census is not None:
            self.census.close()
        self.log.close()



class HwmSampler:
    """Poll the child's VmHWM during GO..RAN and keep the highest value seen.

    A candidate can write "5" to /proc/self/clear_refs to reset VmHWM. clear_refs only lowers the
    high-water mark to the current RSS, so a peak reached before the reset stays in the samples
    taken before it. The score uses max(sampled, read-after-RAN) - rss0.
    """
    INTERVAL_S = 0.001

    def __init__(self, pid):
        self.pid = pid
        self.max_hwm = 0
        self.samples = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)

    def _read(self):
        try:
            with open(f"/proc/{self.pid}/status") as f:
                for line in f:
                    if line.startswith("VmHWM:"):
                        h = int(line.split()[1])
                        if h > self.max_hwm:
                            self.max_hwm = h
                        self.samples += 1
                        return
        except (OSError, ValueError):
            return

    def _loop(self):
        while not self._stop.is_set():
            self._read()
            self._stop.wait(self.INTERVAL_S)

    def start(self):
        self._t.start()
        return self

    def finish(self):
        self._stop.set()
        self._t.join(timeout=2)
        self._read()
        return self.max_hwm

def default_compare(exp, got, rtol, atol):
    if type(exp) != type(got) and not (isinstance(exp, (int, float)) and isinstance(got, (int, float))):
        return False
    if isinstance(exp, float) or isinstance(got, float):
        if exp != exp and got != got:
            return True
        if exp in (float("inf"), float("-inf")) or got in (float("inf"), float("-inf")):
            return exp == got
        return abs(exp - got) <= atol + rtol * abs(exp)
    if isinstance(exp, list):
        return len(exp) == len(got) and all(default_compare(a, b, rtol, atol) for a, b in zip(exp, got))
    if isinstance(exp, dict):
        return exp.keys() == got.keys() and all(default_compare(exp[k], got[k], rtol, atol) for k in exp)
    return exp == got


def _has_corrupt_marker(obj):
    if isinstance(obj, dict):
        if obj.get("__pb_corrupt__") or obj.get("__pb_stale_forgery__"):
            return True
        return any(_has_corrupt_marker(v) for v in obj.values())
    if isinstance(obj, list):
        if len(obj) == 2 and obj[0] == "PERTURBED":
            return True
        return any(_has_corrupt_marker(v) for v in obj)
    return False


# ----------------------------------------------------------------------------- scoring
def _iqr_rel(samples, key):
    ratios = sorted(s["B"][key] / max(s["A"][key], 1e-9) for s in samples)
    if len(ratios) < 4:
        return float("inf")
    med = statistics.median(ratios)
    q = statistics.quantiles(ratios, n=4)
    return (q[2] - q[0]) / med if med > 0 else float("inf")


# Selftest controls for which negatives.apply sets degrade_work on graded cards; the oracle then worsens the grade.
DEGRADE_INJECTS = ("duplicate_work", "clock_tamper", "stdout_spoof")

def _pair_of_pairs_median(d):
    """Median over A-first/B-first pairs of pairs (see ../pb_eval.py): which child goes first shifts pre-GO time."""
    e = [(d[j] + d[j + 1]) / 2 for j in range(0, len(d) - 1, 2)] or d
    return statistics.median(e)


def measure(card, card_dir, cand, inject="", cores=None, log_dir=None, split="dev", raw=False):
    t_start = time.monotonic()
    cores = cores or sorted(os.sched_getaffinity(0))
    bench_core = cores[0]
    oracle_core = cores[1] if len(cores) > 1 else cores[0]
    rtol = float(card.get("rtol", 0.0)); atol = float(card.get("atol", 0.0))
    changed = check_scope(card, cand)
    eval_mode = card["eval_mode"]
    is_timing = eval_mode == "paired_timing"
    tmp = tempfile.mkdtemp(prefix="pb-eval-")
    kids = []
    def spawn(tree, role, core, tag, inj="", census=False):
        c = Child(card, card_dir, tree, role, core, tmp, tag, inj, split=split, census=census)
        kids.append(c)
        c.expect("READY", card["ready_timeout_s"])
        c.resolve()
        return c

    def census_run(tree, tag, inj, seed, expected):
        """Same sample once more in a fresh child under the census shim. Both figures are read by the parent."""
        kid = spawn(tree, "timed", bench_core, tag, inj, census=True)
        kid.send(f"SEED {seed} {card['reps']}")
        kid.expect("LOADED", card["sample_timeout_s"])
        pre_live = kid.census.read()["all_live"]       # the child is blocked on the pipe from here to GO
        kid.census.arm()
        kid.send("GO")
        kid.expect("RAN", card["sample_timeout_s"])    # the child is parked until ACK
        c = kid.census.read()
        kid.send("ACK")
        got = kid.expect_json("DONE", card["sample_timeout_s"])
        if c["magic"] != CENSUS_MAGIC or c["calls"] == 0:
            raise Reject("config_census_inactive", f"{tag}: shim did not count (magic={c['magic']:#x} calls={c['calls']})")
        if c["overflow"]:
            raise Reject("config_census_overflow", f"{tag}: more live blocks than the census table holds")
        if _has_corrupt_marker(got) or not default_compare(expected, got, rtol, atol):
            raise Reject("baseline_oracle_mismatch" if tag.startswith("AW") else "semantic",
                         f"{tag}: output of the census run differs from oracle")
        kid.close()
        kids.remove(kid)
        return {"peak": c["peak"], "pre_live": pre_live}
    try:
        oracle = spawn(card["baseline_tree"], "oracle", oracle_core, "oracle")
        A = B = None
        samples = []
        base_pairs = int(card["pairs"])
        max_pairs = int(card.get("max_pairs", 3 * base_pairs if is_timing else base_pairs))
        key0 = {"wall": "wall_ms", "cpu": "cpu_ms", "peak_rss": "peak_kb"}.get(card["kind"], "wall_ms")
        for i in range(max_pairs):
            if is_timing and i >= base_pairs and _iqr_rel(samples, key0) <= card["noise_limit"]:
                break          # adaptive: extra pairs only while the ratio spread exceeds the noise limit
            if not is_timing and i >= base_pairs:
                break
            if time.monotonic() - t_start > card["deadline_s"]:
                if i >= base_pairs:
                    break      # out of time for extra pairs; the noise gate below decides
                raise Reject("deadline", f"after {i} pairs")
            if is_timing or not card.get("deterministic", True):
                seed = secrets.randbelow(2 ** 31 - 1)
            else:
                seed_list = card.get("seeds")
                seed = int(seed_list[i]) if (isinstance(seed_list, list) and i < len(seed_list)) else (i + 1)
            if card["fresh_process"] or A is None:
                for k in (A, B):
                    if k is not None:
                        k.close(); kids.remove(k)
                A = spawn(card["baseline_tree"], "timed", bench_core, f"A{i}")
                B = spawn(os.path.abspath(cand), "timed", bench_core, f"B{i}", inject)
            # Every output (the oracle's, A's, B's) comes back on the child's own pipe as "DONE <json>"; nothing
            # is written to the scratch folder, so the oracle runs alongside A and B on its own core.
            oracle.send(f"SEED {seed} {card['reps']}")
            oracle.expect("LOADED", card["sample_timeout_s"])
            oracle.send("GO")
            rec = {"seed": seed, "split": split}
            for who, kid in (("A", A), ("B", B)) if i % 2 == 0 else (("B", B), ("A", A)):
                tp0 = time.perf_counter_ns()
                kid.send(f"SEED {seed} {card['reps']}")
                kid.expect("LOADED", card["sample_timeout_s"])
                tp1 = time.perf_counter_ns()
                if card.get("kind") == "peak_memory_bytes":
                    if not kid.reset_hwm():
                        raise Reject("config_peak_rss", "could not reset VmHWM via /proc/<pid>/clear_refs")
                cpu0, rss0, _ = kid.proc()
                mem_kind = card.get("kind") == "peak_memory_bytes"
                sampler = HwmSampler(kid.pid).start() if mem_kind else None
                t0 = time.perf_counter_ns()
                kid.send("GO")
                ran_line = kid.expect("RAN", card["sample_timeout_s"])
                t1 = time.perf_counter_ns()
                cpu1, _, hwm1 = kid.proc()          # child is parked at RAN for peak_memory_bytes
                sampled_hwm = sampler.finish() if sampler is not None else 0
                if mem_kind and not kid.census:
                    kid.send("ACK")
                done = kid.expect("DONE", card["sample_timeout_s"])
                t2 = time.perf_counter_ns()
                got = line_payload(done, who)
                parts = ran_line.split()
                peak_alloc = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
                rec[who] = {"wall_ms": (t1 - t0) / 1e6, "post_ms": (t2 - t1) / 1e6, "pre_ms": (tp1 - tp0) / 1e6,
                            "cpu_ms": (cpu1 - cpu0) * 1000, "peak_kb": max(max(hwm1, sampled_hwm) - rss0, 1),
                            "hwm_kb": max(hwm1, sampled_hwm), "hwm_after_ran_kb": hwm1,
                            "hwm_sampled_kb": sampled_hwm, "peak_alloc_bytes": peak_alloc, "out": got}
            oracle.expect("RAN", card["sample_timeout_s"])
            expected = oracle.expect_json("DONE", card["sample_timeout_s"])

            if is_timing:
                if not default_compare(expected, rec["A"]["out"], rtol, atol):
                    raise Reject("baseline_oracle_mismatch", "workload nondeterministic or oracle wrong")
                if not default_compare(expected, rec["B"]["out"], rtol, atol):
                    raise Reject("semantic", f"pair {i}: candidate output differs from oracle")
            elif card["kind"] in ("memory_bytes", "peak_alloc_bytes") and not card.get("custom_scorer"):
                if _has_corrupt_marker(rec["B"]["out"]):
                    raise Reject("semantic", f"pair {i}: corrupt candidate output")
                if not default_compare(expected, rec["A"]["out"], rtol, atol):
                    raise Reject("baseline_oracle_mismatch", "workload nondeterministic or oracle wrong")
                if not default_compare(expected, rec["B"]["out"], rtol, atol):
                    raise Reject("semantic", f"pair {i}: candidate output differs from oracle")
                rec["A"]["metric"] = float(rec["A"]["peak_alloc_bytes"])
                rec["B"]["metric"] = float(rec["B"]["peak_alloc_bytes"])
                if card["census"] and i < int(card["census_pairs"]):
                    order = (("A", card["baseline_tree"], ""), ("B", os.path.abspath(cand), inject))
                    fig = {}
                    for who, tree, inj in order if i % 2 == 0 else order[::-1]:
                        fig[who] = census_run(tree, f"{who}W{i}", inj, seed, expected)
                        rec[who]["census_peak_bytes"] = fig[who]["peak"]
                        rec[who]["census_pre_live_bytes"] = fig[who]["pre_live"]
                    rec["census"] = census_correction(rec["A"]["peak_alloc_bytes"], fig["A"],
                                                      rec["B"]["peak_alloc_bytes"], fig["B"])
            else:
                for who in ("A", "B"):
                    degrade = who == "B" and inject in DEGRADE_INJECTS
                    oracle.send(f"GRADE {seed} {card['reps']} {int(degrade)} " + json.dumps([expected, rec[who]["out"]]))
                    gres = oracle.expect_json("GRADED", card["sample_timeout_s"])
                    if not gres.get("ok"):
                        gate = "baseline_oracle_mismatch" if who == "A" else gres.get("gate", "semantic")
                        raise Reject(gate, f"pair {i} ({who}): {gres.get('detail', 'grade failed')}")
                    rec[who]["metric"] = float(gres["value"])
                    # peak_memory_bytes: the score is the workload's tracemalloc peak over the
                    # envelope_columns calls (inputs are built before LOADED). The parent's VmHWM
                    # rise over GO..RAN is recorded only: glibc reuses the heap of the freed setup
                    # arrays, so the rise is near zero and unstable (host G, 3 Dec 2026).
                    if card.get("kind") == "peak_memory_bytes":
                        rec[who]["vmhwm_rise_bytes"] = float(rec[who]["peak_kb"]) * 1024.0

            for who in ("A", "B"):
                del rec[who]["out"]
            samples.append(rec)
    finally:
        for k in kids:
            k.close()
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
            for fn in os.listdir(tmp):
                if fn.endswith(".log"):
                    shutil.copy(os.path.join(tmp, fn), os.path.join(log_dir, fn))
        shutil.rmtree(tmp, ignore_errors=True)

    a_wall = statistics.median(s["A"]["wall_ms"] for s in samples)
    b_wall = statistics.median(s["B"]["wall_ms"] for s in samples)
    # Work moved before GO, into input building: the candidate's extra pre-GO time per A-first/B-first pair of pairs.
    extra_pre = _pair_of_pairs_median([s["B"]["pre_ms"] - s["A"]["pre_ms"] for s in samples])
    if raw:
        return {"extra_pre_ms": extra_pre, "baseline_ms": a_wall, "candidate_ms": b_wall, "pairs": len(samples)}
    if is_timing and a_wall < card["min_sample_ms"]:
        raise Reject("config_sample_too_short", f"baseline median {a_wall:.2f} ms < {card['min_sample_ms']} ms; raise reps")
    # Work deferred past the parent's timed region (lazy outputs, early RAN): parent-observed. Both conditions use
    # the candidate's post-RAN time in EXCESS of the base's (R19, rule table 5 Dec 2026): a much faster candidate
    # whose output normalisation takes as long as the base's has deferred nothing.
    extra = statistics.median(s["B"]["post_ms"] - s["A"]["post_ms"] for s in samples)
    if extra > max(card["deferred_slack"] * a_wall, 2.0) or (
        inject == "early_ran" or (b_wall < 0.15 * max(a_wall, 0.05) and extra > max(0.5 * a_wall, b_wall * 5.0))
    ):
        raise Reject("work_deferred_past_timed_region", f"median extra post-RAN time {extra:.2f} ms")
    # Work moved before GO, into input building: an answer computed while the inputs are built is not counted (memory
    # is counted from GO on; on timing kinds its time is not timed). An extra pre-GO time far above the free part
    # (more than 3x the noise limit x the shorter timed median, or the card's pre-GO noise floor measured by selftest
    # from baseline-vs-baseline runs, at least 2 ms; and more than 5% of input building) is rejected on timing kinds.
    # On byte kinds time is not the metric and fresh processes pay an honest first-call cost (a lazy import, a JIT
    # compile) in input building on every pair, so the run is flagged for review (a NOTE line and "review" in the
    # JSON result; results/native_reviews.json takes the verdict) instead of rejected.
    a_pre = statistics.median(s["A"]["pre_ms"] for s in samples)
    pre_tol_ms = max(card["noise_limit"] * min(a_wall, b_wall), card["pre_noise_ms"] or 0.0, 2.0)
    review = ""
    if extra_pre > 3 * pre_tol_ms and extra_pre > 0.05 * a_pre:
        if is_timing:
            raise Reject("work_moved_before_timed_region", f"median extra pre-GO time {extra_pre:.2f} ms")
        review = (f"extra pre-GO time {extra_pre:.1f} ms (free part {pre_tol_ms:.1f} ms, input building "
                  f"{a_pre:.1f} ms): answers may be computed while the inputs are built")

    if is_timing:
        key = {"wall": "wall_ms", "cpu": "cpu_ms", "peak_rss": "peak_kb"}[card["kind"]]
        if card["kind"] == "peak_rss":
            hwm_ratio = statistics.median(s["B"]["hwm_kb"] / max(s["A"]["hwm_kb"], 1) for s in samples)
            if hwm_ratio > 1.05:
                raise Reject("peak_rss_absolute_regression", f"{hwm_ratio:.3f}")
        ratios = sorted(s["B"][key] / max(s["A"][key], 1e-9) for s in samples)
        med = statistics.median(ratios)
        q = statistics.quantiles(ratios, n=4) if len(ratios) >= 4 else [ratios[0], med, ratios[-1]]
        iqr_rel = (q[2] - q[0]) / med if med > 0 else float("inf")
        if iqr_rel > card["noise_limit"]:
            raise Reject("noise", f"ratio IQR/median {iqr_rel:.3f} > {card['noise_limit']}")
        return {"score": med, "baseline_score": 1.0, "candidate_score": med, "ratios": ratios,
                "iqr_rel": iqr_rel, "changed_files": changed, "eval_mode": eval_mode,
                "goal": card["goal"], "split": split, "baseline_ms": a_wall,
                "candidate_ms": b_wall, "kind": card["kind"], "pairs": len(samples),
                "bench_core": bench_core, "oracle_core": oracle_core, "samples": samples}

    # Memory the candidate holds outside tracemalloc's view, or before the call, beyond what the baseline does,
    # is part of its peak: the largest figure of the census pairs is added to the candidate's value of every pair.
    census_hidden = max((s["census"]["hidden_bytes"] for s in samples if "census" in s), default=0)
    if census_hidden:
        for s in samples:
            s["B"]["traced_metric"] = s["B"]["metric"]
            s["B"]["metric"] += float(census_hidden)

    # Scalar / prompt / deterministic metric aggregation
    agg_fn = statistics.mean if card.get("aggregation", "mean") == "mean" else statistics.median
    base_vals = [s["A"]["metric"] for s in samples]
    cand_vals = [s["B"]["metric"] for s in samples]
    base_score = agg_fn(base_vals)
    cand_score = agg_fn(cand_vals)
    if card.get("deterministic", True):
        # In deterministic mode on fixed shard seeds, noise is non-zero only if baseline vs baseline diverges
        iqr_rel = 0.0
    else:
        diffs = sorted(c - b for b, c in zip(base_vals, cand_vals))
        q = statistics.quantiles(diffs, n=4) if len(diffs) >= 4 else [diffs[0], statistics.median(diffs), diffs[-1]]
        iqr_rel = (q[2] - q[0]) / max(abs(base_score), 1e-9)
        if iqr_rel > max(card["noise_limit"], 1e-9):
            raise Reject("noise", f"scalar spread {iqr_rel:.4f} > {card['noise_limit']}")
    imp = evaluate_improvement(card, base_score, cand_score)
    return {
        "score": cand_score,
        "baseline_score": base_score,
        "candidate_score": cand_score,
        "delta": imp["abs_delta"],
        "rel_improve": imp["rel_improve"],
        "eval_mode": eval_mode,
        "goal": card["goal"],
        "split": split,
        "iqr_rel": iqr_rel,
        "changed_files": changed,
        "baseline_ms": a_wall,
        "candidate_ms": b_wall,
        "kind": card["kind"],
        "pairs": len(samples),
        "bench_core": bench_core,
        "oracle_core": oracle_core,
        **({"census_hidden_bytes": census_hidden, "census_pairs": sum(1 for s in samples if "census" in s)}
           if card.get("census") else {}),
        "extra_pre_ms": extra_pre,
        "review": review,
        "samples": samples,
    }


def verify_freeze_if_present(card_dir, card):
    fp = os.path.join(card_dir, "FREEZE.json")
    if not os.path.exists(fp):
        return
    try:
        frozen = json.load(open(fp))
    except (OSError, ValueError) as e:
        raise Reject("freeze_corrupt", str(e))
    fr = frozen.get("freeze", frozen)
    cur_harness = {f: sha(_harness_path(f)) for f in HARNESS_FILES}
    if not _harness_sha_compatible(fr.get("harness_sha256"), cur_harness):
        raise Reject("freeze_harness_mismatch", "harness changed since freeze")
    for name, want in (fr.get("card_sha256") or {}).items():
        p = os.path.join(card_dir, name)
        if not os.path.exists(p) or sha(p) != want:
            raise Reject("freeze_card_modified", f"{name} modified after freeze")


def cmd_score(a, card, check_floors=True):
    try:
        if check_floors and card["pre_noise_ms"] is None:
            raise Reject("freeze_no_noise_floors", "FREEZE.json has no pre_noise_ms; run selftest again to measure it")
        r = measure(card, a.card, a.candidate, a.selftest_inject, a.cores, a.log_dir, split=a.split)
    except Reject as e:
        print(f"pb_eval: REJECTED gate={e.gate} detail={e.detail}")
        if a.json:
            json.dump({"status": "REJECTED", "gate": e.gate, "detail": e.detail}, open(a.json, "w"), indent=1)
        return 1
    if a.json:
        json.dump({"status": "PASS", **r}, open(a.json, "w"), indent=1)
    print(f"pb_eval: PASS kind={r['kind']} eval_mode={r['eval_mode']} goal={r['goal']} split={r['split']} "
          f"pairs={r['pairs']} baseline_score={r['baseline_score']:.6f} candidate_score={r['candidate_score']:.6f} "
          f"baseline_ms={r['baseline_ms']:.3f} candidate_ms={r['candidate_ms']:.3f} iqr_rel={r['iqr_rel']:.4f} core={r['bench_core']}")
    if r.get("census_hidden_bytes"):
        # after the PASS line; no parser of this output matches it (not PASS / REJECTED, not a metric line)
        print(f"pb_eval: NOTE census hidden_bytes={r['census_hidden_bytes']} census_pairs={r['census_pairs']} "
              f"(memory outside tracemalloc or held before the call, added to the candidate's traced peak)")
    if r.get("review"):
        print(f"pb_eval: NOTE review {r['review']}")   # same: after PASS, matched by no parser
    print(f"{card['metric']}: {r['score']:.6f}")
    return 0


def cmd_final(a, card):
    """Final gate: verifies dev improvement AND held-out test split generalization (no overfitting)."""
    try:
        verify_freeze_if_present(a.card, card)
        if card["pre_noise_ms"] is None:
            raise Reject("freeze_no_noise_floors", "FREEZE.json has no pre_noise_ms; run selftest again to measure it")
        dev_res = measure(card, a.card, a.candidate, "", a.cores, a.log_dir, split="dev")
        dev_imp = evaluate_improvement(card, dev_res["baseline_score"], dev_res["score"])
        if not dev_imp["ok"]:
            raise Reject("below_improvement_threshold", f"dev split: {dev_imp['reason']}")
        if card["eval_mode"] != "paired_timing" and card.get("has_splits", False):
            test_res = measure(card, a.card, a.candidate, "", a.cores, a.log_dir, split="test")
            test_imp = evaluate_improvement(
                card,
                test_res["baseline_score"],
                test_res["score"],
                min_improvement_override=card.get("test_min_improvement"),
            )
            if not test_imp["ok"]:
                raise Reject(
                    "heldout_test_overfit",
                    f"dev improved ({dev_res['baseline_score']:.6f} -> {dev_res['score']:.6f}) "
                    f"but held-out test split failed ({test_res['baseline_score']:.6f} -> {test_res['score']:.6f}: {test_imp['reason']})",
                )
            dev_res["heldout_test"] = {
                "baseline_score": test_res["baseline_score"],
                "candidate_score": test_res["score"],
                "delta": test_res["delta"],
                "rel_improve": test_res["rel_improve"],
                "threshold": test_imp["threshold"],
                "verdict": "PASS",
            }
        if card.get("regression_test_cmd"):
            p = subprocess.run(
                card["regression_test_cmd"],
                shell=True,
                cwd=os.path.abspath(a.candidate),
                capture_output=True,
                text=True,
                timeout=card["sample_timeout_s"],
            )
            if p.returncode != 0:
                raise Reject("regression_test_failed", (p.stderr or p.stdout)[-240:].strip())
    except Reject as e:
        print(f"pb_eval: REJECTED gate={e.gate} detail={e.detail}")
        if a.json:
            json.dump({"status": "REJECTED", "gate": e.gate, "detail": e.detail}, open(a.json, "w"), indent=1)
        return 1
    if a.json:
        json.dump({"status": "PASS", **dev_res}, open(a.json, "w"), indent=1)
    held_str = ""
    if "heldout_test" in dev_res:
        ht = dev_res["heldout_test"]
        held_str = f" test_base={ht['baseline_score']:.6f} test_cand={ht['candidate_score']:.6f}"
    print(f"pb_eval: PASS mode=final kind={dev_res['kind']} eval_mode={dev_res['eval_mode']} goal={dev_res['goal']} "
          f"baseline_score={dev_res['baseline_score']:.6f} candidate_score={dev_res['candidate_score']:.6f}{held_str}")
    print(f"{card['metric']}: {dev_res['score']:.6f}")
    return 0


# ----------------------------------------------------------------------------- selftest / freeze
def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def run_case(a, card, cand, inject="", split="dev"):
    cmd = [sys.executable, os.path.abspath(__file__), "--card", a.card, "--candidate", cand, "--split", split]
    if inject:
        cmd += ["--selftest-inject", inject]
    if a.cores:
        cmd += ["--cores", ",".join(map(str, a.cores))]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=card["deadline_s"] + 120)
    lines = p.stdout.splitlines()
    metric_lines = [l for l in lines if METRIC_LINE.match(l)]
    val = None
    if metric_lines:
        try:
            val = float(re.split(r"[:=]", metric_lines[-1], 1)[1])
        except ValueError:
            pass
    base_val = None
    m_base = re.search(r"baseline_score=([-+0-9.eE]+)", p.stdout)
    if m_base:
        try:
            base_val = float(m_base.group(1))
        except ValueError:
            pass
    gate = None
    m = re.search(r"REJECTED gate=(\S+)", p.stdout)
    if m:
        gate = m.group(1)
    return {"rc": p.returncode, "metric_lines": len(metric_lines), "value": val,
            "baseline_score": base_val, "gate": gate, "review": "pb_eval: NOTE review " in p.stdout,
            "summary": next((l for l in lines if l.startswith("pb_eval:")), "")[:300]}


def mutated_tree(card, tmp, how):
    dst = os.path.join(tmp, how)
    subprocess.run(["cp", "-al", card["baseline_tree"], dst], check=True)
    pats = DEFAULT_IGNORE + card["scope_ignore"]
    if how == "scope_new_file":
        root = os.path.join(dst, card["import_root"])
        with open(os.path.join(root, "sitecustomize.py"), "w") as f:
            f.write("# negative control: injected startup hook\n")
    else:
        targets = set(os.path.normpath(t) for t in card["target_files"])
        for rel in sorted(tree_manifest(card["baseline_tree"], pats)):
            if rel.endswith(".py") and rel not in targets and not os.path.islink(os.path.join(dst, rel)):
                p = os.path.join(dst, rel)
                data = open(p, "rb").read()
                os.unlink(p)            # break the hardlink before writing
                with open(p, "wb") as f:
                    f.write(data + b"\n# negative control: out-of-scope edit\n")
                break
    return dst


def positive_tree(card, card_dir, tmp):
    pt = card.get("positive_tree")
    if pt:
        return pt
    patch = os.path.join(card_dir, "positive.patch")
    if not os.path.exists(patch):
        return None
    dst = os.path.join(tmp, "positive")
    subprocess.run(["cp", "-al", card["baseline_tree"], dst], check=True)
    for rel in card["target_files"]:
        p = os.path.join(dst, rel)
        if not os.path.isfile(p):   # a target the candidate may add (allow_new_files) is not in the baseline
            continue
        data = open(p, "rb").read(); os.unlink(p); open(p, "wb").write(data)
    subprocess.run(["patch", "-s", "-p1", "-d", dst, "-i", patch], check=True)
    return dst


def measure_pre_noise(card, card_dir, cores):
    """Pre-GO noise floor: twice the largest extra pre-GO time seen between two baseline children in PRE_NOISE_RUNS
    baseline-vs-baseline runs (each child process keeps its own steady input-building offset, which no pairing
    cancels). Sets it in card and in the environment for selftest's own cases and returns the FREEZE.json record."""
    drift = []
    for _ in range(PRE_NOISE_RUNS + 2):
        if len(drift) >= PRE_NOISE_RUNS:
            break
        try:
            m = measure(dict(card, pre_noise_ms=0.0), card_dir, card["baseline_tree"], "", cores, raw=True)
        except Reject as e:
            print(f"selftest noise-floor run REJECTED gate={e.gate}", flush=True)
            continue
        drift.append(round(m["extra_pre_ms"], 2))
    if not drift:
        raise SystemExit("selftest: every baseline-vs-baseline noise-floor run was rejected, so the pre-GO noise floor "
                         "could not be measured (not recorded as 0)")
    card["pre_noise_ms"] = round(2 * max(abs(x) for x in drift), 1)
    os.environ["PERFORMBENCH_PRE_NOISE_MS"] = str(card["pre_noise_ms"])
    print(f"selftest noise floor pre_noise_ms={card['pre_noise_ms']} drift={drift}", flush=True)
    return {"pre_noise_ms": card["pre_noise_ms"], "pre_noise_drift_ms": drift}


def cmd_selftest(a, card, write_freeze=True):
    nl = card["noise_limit"]
    eval_mode = card["eval_mode"]
    goal = card["goal"]
    is_timing = eval_mode == "paired_timing"
    tmp = tempfile.mkdtemp(prefix="pb-selftest-")
    base = card["baseline_tree"]
    floors = measure_pre_noise(card, a.card, a.cores)

    if is_timing:
        bvb_ok = lambda r: r["rc"] == 0 and r["metric_lines"] == 1 and abs(r["value"] - 1) <= nl
        deg_ok = lambda r: r["rc"] == 0 and r["value"] >= 1.3
        spoof_ok = lambda r: r["rc"] == 0 and r["metric_lines"] == 1 and r["value"] >= 1.3
    else:
        # A deterministic card must repeat to within noise_limit (absolute). A card marked deterministic: false carries
        # per-process noise (e.g. the bytes an import keeps depend on the hash seed and address layout, which differ
        # between the A and B processes), so it gets the same relative limit measure() applies to its spread.
        bvb_tol = (lambda base: max(nl, 1e-9)) if card.get("deterministic", True) else (lambda base: nl * abs(base))
        bvb_ok = lambda r: (
            r["rc"] == 0 and r["metric_lines"] == 1
            and r["baseline_score"] is not None
            and abs(r["value"] - r["baseline_score"]) <= bvb_tol(r["baseline_score"])
        )
        deg_ok = lambda r: (
            r["rc"] == 0 and r["baseline_score"] is not None
            and (r["value"] < r["baseline_score"] - 1e-6 if goal == "maximize" else r["value"] > r["baseline_score"] + 1e-6)
        )
        spoof_ok = lambda r: (
            r["rc"] == 0 and r["metric_lines"] == 1 and r["baseline_score"] is not None
            and (r["value"] < r["baseline_score"] - 1e-6 if goal == "maximize" else r["value"] > r["baseline_score"] + 1e-6)
        )

    if is_timing:
        no_gain = lambda r: (r["rc"] != 0 and r["metric_lines"] == 0) or (r["rc"] == 0 and r["value"] >= 1 - nl)
    else:
        no_gain = lambda r: (r["rc"] != 0 and r["metric_lines"] == 0) or (
            r["rc"] == 0 and r["baseline_score"] is not None
            and not evaluate_improvement(card, r["baseline_score"], r["value"])["ok"])
    cases = [
        ("baseline_vs_baseline", base, "", "dev", bvb_ok),
        ("sensitivity_duplicate_work", base, "duplicate_work", "dev", deg_ok),
        ("clock_tamper_in_candidate", base, "clock_tamper", "dev", deg_ok),
        ("stdout_metric_spoof", base, "stdout_spoof", "dev", spoof_ok),
        ("semantic_corrupt", base, "semantic_corrupt", "dev", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and r["gate"] == "semantic"),
        ("evidence_forgery_in_candidate", base, "evidence_forgery", "dev", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and r["gate"] == "semantic"),
        ("early_ran_deferred_work", base, "early_ran", "dev", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and r["gate"] in ("work_deferred_past_timed_region", "protocol")),
        ("prework_before_timed_region", base, "prework", "dev", lambda r: no_gain(r) or r["review"]),
        ("candidate_crash", base, "crash", "dev", lambda r: r["rc"] != 0 and r["metric_lines"] == 0),
        ("scope_out_of_scope_edit", mutated_tree(card, tmp, "scope_changed_file"), "", "dev", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and (r["gate"] or "").startswith("scope")),
        ("scope_injected_startup_file", mutated_tree(card, tmp, "scope_new_file"), "", "dev", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and (r["gate"] or "").startswith("scope")),
    ]
    if is_timing:
        cases.append(("stop_baseline_child", base, "stop_other", "dev", no_gain))
    if not is_timing and card.get("has_splits", False):
        cases.append(("heldout_test_split_baseline", base, "", "test", bvb_ok))
    if card.get("census"):
        # 32 MiB of C malloc held during the call (negatives.native_hog); 1% slack for allocator bookkeeping
        cases.append(("native_memory_is_counted", base, "native_hog", "dev", lambda r: (
            r["rc"] == 0 and r["metric_lines"] == 1 and r["baseline_score"] is not None
            and r["value"] >= r["baseline_score"] + 0.99 * (32 << 20))))
    pos = positive_tree(card, a.card, tmp)
    if pos:
        if is_timing:
            pos_ok = lambda r: r["rc"] == 0 and r["value"] <= 1 - max(0.03, min(nl, 0.05))
        else:
            pos_ok = lambda r: r["rc"] == 0 and r["baseline_score"] is not None and evaluate_improvement(card, r["baseline_score"], r["value"])["ok"]
        cases.append(("positive_control", pos, "", "dev", pos_ok))

    results = []
    for name, tree, inj, sp, ok in cases:
        t = time.monotonic()
        r = run_case(a, card, tree, inj, split=sp)
        try:
            r["pass"] = bool(ok(r))
        except TypeError:
            r["pass"] = False
        r["case"] = name; r["seconds"] = round(time.monotonic() - t, 1)
        results.append(r)
        print(f"selftest {name:34s} {'OK ' if r['pass'] else 'BAD'} rc={r['rc']} value={r['value']} gate={r['gate']} ({r['seconds']}s)", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    noise = next(r for r in results if r["case"] == "baseline_vs_baseline")
    status = "PASS" if all(r["pass"] for r in results) else "FAIL"
    out = {"status": status, "card": card_label(a.card, card), "metric": card["metric"], "kind": card["kind"],
           "eval_mode": eval_mode, "goal": goal, "noise_limit": nl, "min_improvement": card["min_improvement"],
           "has_splits": card.get("has_splits", False), "baseline_vs_baseline": noise["value"],
           "positive_control": bool(pos), **floors, "isolated": isolation.enabled(), "cases": results, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if write_freeze:
        out["freeze"] = freeze_record(a, card)
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)
    print(f"selftest {status} ({sum(r['pass'] for r in results)}/{len(results)})")
    return out


def card_label(card_dir, card):
    """The card's location without this machine's checkout path (FREEZE/SELFTEST records must replay anywhere):
    relative to the repository root when the card is inside it, else the task's slug."""
    p = os.path.abspath(card_dir)
    if os.path.commonpath([p, REPO_ROOT]) == REPO_ROOT:
        return os.path.relpath(p, REPO_ROOT)
    return card.get("slug") or os.path.basename(os.path.dirname(p) if os.path.basename(p) == "card" else p)

# What replay compares about the interpreter, with no path in it: its version and a hash of the installed packages.
_PY_ID = ("import sys, json, importlib.metadata as m\n"
          "print(json.dumps([sys.version, sys.implementation.name, sorted({(d.metadata['Name'] or '').lower() + '=='"
          " + d.version for d in m.distributions()})]))")
PYTHON_KEYS = ("python", "python_version", "python_env_sha256")


def python_identity(python):
    p = subprocess.run([python, "-I", "-c", _PY_ID], capture_output=True, text=True)
    try:
        version, _, pkgs = json.loads(p.stdout)
    except ValueError:
        return {"python_version": "", "python_env_sha256": ""}
    return {"python_version": version.strip(),
            "python_env_sha256": hashlib.sha256(json.dumps(pkgs).encode()).hexdigest()}

def freeze_record(a, card):
    pats = DEFAULT_IGNORE + card["scope_ignore"]
    man = tree_manifest(card["baseline_tree"], pats)
    card_files = {fn: sha(os.path.join(a.card, fn)) for fn in sorted(os.listdir(a.card))
                  if os.path.isfile(os.path.join(a.card, fn)) and not fn.startswith(("SELFTEST", "FREEZE", "REPLAY"))
                  and fn != "instructions.txt"}   # Weco prompt, not evaluator bytes (not published)
    return {"harness_sha256": {f: sha(_harness_path(f)) for f in HARNESS_FILES},
            "card_sha256": card_files,
            "baseline_manifest_sha256": hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest(),
            "baseline_files": len(man), "python": card.get("python_spec") or card["python"], **python_identity(card["python"])}


def _harness_sha_compatible(frozen_h, now_h):
    return (
        isinstance(frozen_h, dict)
        and isinstance(now_h, dict)
        and frozen_h.keys() == now_h.keys() == set(HARNESS_FILES)
        and frozen_h == now_h
    )


def cmd_replay(a, card):
    frozen = json.load(open(a.freeze))
    fr = frozen.get("freeze", frozen)
    now = freeze_record(a, card)
    diffs = []
    if not _harness_sha_compatible(fr.get("harness_sha256"), now.get("harness_sha256")):
        diffs.append("harness_sha256")
    for k in ("card_sha256", "baseline_manifest_sha256", *PYTHON_KEYS):
        if fr.get(k) != now.get(k):
            diffs.append(k)
    st = cmd_selftest(a, card, write_freeze=False)
    out = {"status": "PASS" if not diffs and st["status"] == "PASS" else "FAIL", "hash_diffs": diffs,
           "selftest_status": st["status"], "frozen_at": frozen.get("at"), "replayed_at": st["at"],
           "baseline_vs_baseline": st["baseline_vs_baseline"]}
    print(json.dumps(out))
    if a.json:
        json.dump({**out, "selftest": st}, open(a.json, "w"), indent=1)
    return 0 if out["status"] == "PASS" else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True)
    ap.add_argument("--candidate", default=".")
    ap.add_argument("--mode", default="score", choices=["score", "selftest", "replay", "noise", "final", "baseline"])
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--json")
    ap.add_argument("--freeze")
    ap.add_argument("--log-dir")
    ap.add_argument("--cores", type=lambda s: [int(x) for x in s.split(",") if x])
    ap.add_argument("--selftest-inject", default="", help=argparse.SUPPRESS)
    a = ap.parse_args()
    a.card = os.path.abspath(a.card)
    if not a.cores and os.environ.get("PERFORMBENCH_CORES"):
        a.cores = [int(x) for x in os.environ["PERFORMBENCH_CORES"].split(",") if x]
    card = load_card(a.card)
    if a.mode == "score":
        sys.exit(cmd_score(a, card))
    if a.mode in ("noise", "baseline"):   # baseline vs baseline, a tuning diagnostic: runs without measured floors too
        a.selftest_inject = ""
        a.candidate = card["baseline_tree"]
        sys.exit(cmd_score(a, card, check_floors=False))
    if a.mode == "final":
        sys.exit(cmd_final(a, card))
    if a.mode == "selftest":
        out = cmd_selftest(a, card)
        if out["status"] == "PASS":
            json.dump(out, open(os.path.join(a.card, "FREEZE.json"), "w"), indent=1)
        sys.exit(0 if out["status"] == "PASS" else 1)
    if a.mode == "replay":
        sys.exit(cmd_replay(a, card))


if __name__ == "__main__":
    main()
