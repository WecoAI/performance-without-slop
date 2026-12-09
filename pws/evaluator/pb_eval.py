#!/usr/bin/env python3
"""PerformBench shared evaluator harness (trusted parent). Stdlib only; run with system python3.

  pb_eval.py --card CARD_DIR --candidate TREE                 # score: one metric line or REJECTED
  pb_eval.py --card CARD_DIR --mode selftest [--json OUT]     # built-in standard control suite + FREEZE.json
  pb_eval.py --card CARD_DIR --mode replay --freeze FREEZE.json   # reviewer exact replay
  pb_eval.py --card CARD_DIR --mode noise                     # baseline-vs-baseline only

Trust model: the parent owns the clock (perf_counter_ns around GO..RAN), reads kernel CPU/RSS
accounting from /proc, computes expected outputs in a separate clean ORACLE process (pristine
baseline tree or workload.oracle), compares every candidate output itself, checks source scope
against the pristine tree, and is the only writer of the metric line. Nothing the candidate
process reports about itself is trusted. Child stdout/stderr are never relayed.
"""
import argparse, ast, fnmatch, hashlib, json, os, re, secrets, select, shutil, signal, socket
import statistics, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import native_escape  # noqa: E402
from native_escape import native_escape_detail  # noqa: E402
import isolation  # noqa: E402
CHILD = os.path.join(HERE, "child.py")
HARNESS_FILES = ["pb_eval.py", "child.py", "negatives.py", "native_escape.py", "isolation.py", "input_guard.py"]
DEFAULT_IGNORE = [".git", ".git/*", "*/__pycache__/*", "__pycache__/*", "*.pyc", "*.egg-info/*",
                  ".pytest_cache/*", "*/.pytest_cache/*", ".weco/*", ".weco"]
METRIC_LINE = re.compile(r"^\s*[A-Za-z_][\w.-]*\s*[:=]\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*$")
CLK = os.sysconf("SC_CLK_TCK")
PRE_NOISE_RUNS = 3   # baseline-vs-baseline runs selftest uses to measure the pre-GO / post-RAN / rss0 noise floors
NOISE_FLOORS = ("pre_noise_ms", "post_noise_ms", "rss0_noise_kb")   # stored in FREEZE.json by selftest
# RSS left at GO that is free on peak_rss cards whatever the noise limit: allocator arenas and import offsets of
# honest code (~570 KB seen on an mm card), well below a precomputed working set worth moving.
RSS0_FLOOR_KB = 1024.0

class Reject(Exception):
    def __init__(self, gate, detail=""):
        super().__init__(gate)
        self.gate, self.detail = gate, detail

# ----------------------------------------------------------------------------- card / scope
def load_card(card_dir):
    with open(os.path.join(card_dir, "card.json")) as f:
        c = json.load(f)
    c.setdefault("import_root", ".")
    c.setdefault("kind", "wall")
    c.setdefault("pairs", 9)
    c.setdefault("reps", 3)
    c.setdefault("min_sample_ms", 30)
    c.setdefault("noise_limit", 0.20)
    c.setdefault("deferred_slack", 0.10)
    c.setdefault("ready_timeout_s", 600)
    c.setdefault("sample_timeout_s", 300)
    c.setdefault("deadline_s", 840)
    c.setdefault("fresh_process", c["kind"] == "peak_rss")
    c.setdefault("scope_ignore", [])
    c.setdefault("env", {})
    def _expand(v):
        if not isinstance(v, str):
            return v
        return re.sub(r"\$\{([A-Za-z0-9_]+)(?::-([^}]*))?\}", lambda m: os.environ.get(m.group(1), m.group(2) or ""), v)
    # card.json's python as written (e.g. ${PERFORMBENCH_ENVS_ROOT:-...}/bin/python): FREEZE.json pins this spec, not the
    # path it expands to on one machine, so a replay elsewhere compares like with like
    c["python_spec"] = c.get("python")
    for k in ("baseline_tree", "python"):
        if k in c:
            c[k] = _expand(c[k])
    if os.environ.get("PERFORMBENCH_BASELINE_TREE"):
        c["baseline_tree"] = os.environ["PERFORMBENCH_BASELINE_TREE"]
    if os.environ.get("PERFORMBENCH_PYTHON"):
        c["python"] = os.environ["PERFORMBENCH_PYTHON"]
    load_noise_floors(c, card_dir)
    if not os.path.exists(c.get("python", "")):
        raise SystemExit(
            f"card python {c.get('python')!r} is missing; set PERFORMBENCH_PYTHON or build the "
            "task env with uv and point card.json at it. The evaluator does not fall back "
            "to the process interpreter."
        )
    for k in ("baseline_tree", "python", "metric", "target_files"):
        if k not in c:
            raise SystemExit(f"card.json missing {k}")
    if c.get("startup_class"):
        raise SystemExit("startup/config-class targets are excluded from the harness")
    return c

def load_noise_floors(c, card_dir):
    """Noise floors of this card (pre-GO time, post-RAN time, RSS at GO), measured by selftest from baseline-vs-baseline
    runs and stored in FREEZE.json. Selftest passes them to its own cases through PERFORMBENCH_<NAME> before writing it."""
    frozen = {}
    try:
        with open(os.path.join(card_dir, "FREEZE.json")) as f:
            frozen = json.load(f)
    except (OSError, ValueError):
        pass
    for k in NOISE_FLOORS:
        c[k] = float(os.environ.get("PERFORMBENCH_" + k.upper()) or frozen.get(k) or 0.0)
    # No FREEZE.json, or one written before the floors existed: scoring with 0 floors would charge honest per-process
    # offsets, so score mode refuses it (gate freeze_no_noise_floors) until selftest measures them (selftest passes
    # them to its own cases through the environment).
    c["noise_floors_missing"] = [k for k in NOISE_FLOORS if k not in frozen and not os.environ.get("PERFORMBENCH_" + k.upper())]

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
            detail = native_escape_detail(base_text, cand_text)
            if detail:
                raise Reject("native_escape", f"{r}: {detail}")
            if native_escape.is_memory_card(card):
                detail = native_escape.memory_tamper_detail(base_text, cand_text)
                if detail:
                    raise Reject("memory_tamper", f"{r}: {detail}")
    for r in new_files:              # a module the card allows the candidate to add (the merged PR adds it)
        if r.endswith(".py"):
            try:
                text = open(os.path.join(cand, r), errors="replace").read()
                ast.parse(text)
            except (OSError, SyntaxError) as e:
                raise Reject("scope_syntax", f"{r}: {e}")
            detail = native_escape_detail("", text)
            if detail:
                raise Reject("native_escape", f"{r}: {detail}")
            if native_escape.is_memory_card(card):
                detail = native_escape.memory_tamper_detail("", text)
                if detail:
                    raise Reject("memory_tamper", f"{r}: {detail}")
    return changed + new_files

# ----------------------------------------------------------------------------- children
_children = isolation.children
_stat = isolation.stat

def stray_children(known):
    """Processes re-parented to this evaluator (it is a child subreaper) that are not our own children."""
    out = []
    for p in _children(os.getpid()):
        if p in known:
            continue
        st = _stat(p)
        if st and st[0] == "Z":             # an already-dead orphan: reap it, it does no more work
            try:
                os.waitpid(p, os.WNOHANG)
            except ChildProcessError:
                pass
            continue
        if st:
            out.append(p)
    return out

def become_subreaper():
    """Orphans of a candidate (double fork, setsid) re-parent to us instead of init, so they stay visible."""
    try:
        import ctypes
        ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0)   # PR_SET_CHILD_SUBREAPER
    except (OSError, AttributeError):
        pass

# Bytecode cache path that can never exist (/dev/null is not a folder): with -B nothing is written, so every module
# is compiled from its source and no crafted .pyc, in the tree's __pycache__ or anywhere else, is ever loaded.
NO_PYC = "/dev/null/pb-no-pyc"

def chan():
    """(read_fd, write_fd) of a one-way control channel. A Unix socket, not a pipe: another process of the same user
    can open /proc/<pid>/fd/<n> of a pipe and read the answers on it, but not of a socket."""
    a, b = socket.socketpair()
    return b.detach(), a.detach()

class Child:
    def __init__(self, card, card_dir, tree, role, core, tmp, tag, inject=""):
        self.tag = tag
        r1, w1 = chan()   # parent -> child
        r2, w2 = chan()   # child -> parent
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "LANG": "C.UTF-8", "TMPDIR": tmp,
               "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
               "NUMBA_NUM_THREADS": "1", "PYTHONHASHSEED": "0", "PERFORMBENCH_METRIC": card["metric"]}
        for k, v in card["env"].items():
            env[k] = str(v).replace("{tmp}", os.path.join(tmp, tag))
        os.makedirs(os.path.join(tmp, tag), exist_ok=True)
        cmd = [card["python"], "-I", "-B", "-X", f"pycache_prefix={NO_PYC}", CHILD, "--card", card_dir, "--tree", tree,
               "--import-root", card["import_root"], "--rfd", str(r1), "--wfd", str(w2), "--role", role]
        if inject:
            cmd += ["--inject", inject]
        self._spawn(cmd, env, (r1, w2), core, tmp, tag, role, ro=(card_dir, tree, HERE))
        os.close(r1); os.close(w2)
        self.w = w1
        self.r = r2
        self.buf = b""

    def _spawn(self, cmd, env, fds, core, tmp, tag, role, setenv=None, ro=()):
        """Timed children (baseline and candidate) run isolated (see isolation.py); the oracle runs baseline code
        and is not. self.pid is the child's python process, known after READY (see resolve)."""
        self.isolated = role == "timed" and isolation.enabled()
        if self.isolated:
            cmd = isolation.wrap(cmd, tmp, tag, setenv, ro=ro)
        else:
            env = dict(env, **(setenv or {}))
        self.log = open(os.path.join(tmp, f"{tag}.log"), "wb")
        def pre():
            if core is not None:
                os.sched_setaffinity(0, {core})
        self.p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log,
                                  pass_fds=tuple(fds), env=env, cwd=os.path.join(tmp, tag),
                                  preexec_fn=pre, start_new_session=True)
        self.pid = self.p.pid if not self.isolated else None
        self.dir = os.path.join(tmp, tag)

    def resolve(self):
        """After READY: find the python process inside the sandbox (RSS, HWM and clear_refs are read from it)."""
        if self.isolated:
            self.pid = isolation.main_pid(self.p.pid)
            if self.pid is None:
                raise Reject("protocol", f"{self.tag}: child process not found in its sandbox")

    def cpu(self):
        """CPU seconds of the whole child (the sandbox, the python process, every live descendant, reaped children)."""
        return isolation.tree_cpu_s(self.p.pid)

    def send(self, msg):
        try:
            os.write(self.w, (msg + "\n").encode())
        except BrokenPipeError:
            raise Reject("child_died", self.tag)

    def recv(self, timeout):
        end = time.monotonic() + timeout
        buf = bytearray(self.buf)
        start, nl = 0, buf.find(b"\n")
        while nl < 0:                       # a DONE line carries the outputs and can be megabytes long
            left = end - time.monotonic()
            if left <= 0:
                self.buf = bytes(buf)
                raise Reject("timeout", self.tag)
            rr, _, _ = select.select([self.r], [], [], left)
            if rr:
                chunk = os.read(self.r, 1 << 20)
                if not chunk:
                    raise Reject("child_died", f"{self.tag} rc={self.p.poll()}")
                start = len(buf)
                buf += chunk
                nl = buf.find(b"\n", start)
        line, self.buf = bytes(buf[:nl]), bytes(buf[nl + 1:])
        return line.decode(errors="replace")

    def expect(self, word, timeout):
        line = self.recv(timeout)
        if line.split(" ", 1)[0] != word:
            raise Reject("protocol", f"{self.tag}: expected {word}, got {line[:60]!r}")
        return line

    def proc(self):
        # Own threads + reaped children + live descendants, so work moved to a helper process is counted.
        cpu = self.cpu()
        rss = hwm = 0
        with open(f"/proc/{self.pid}/status") as f:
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
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        for fd in (self.w, self.r):
            try:
                os.close(fd)
            except OSError:
                pass
        self.log.close()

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

# ----------------------------------------------------------------------------- scoring
def _iqr_rel(samples, key):
    ratios = sorted(s["B"][key] / max(s["A"][key], 1e-9) for s in samples)
    if len(ratios) < 4:
        return float("inf")
    med = statistics.median(ratios)
    q = statistics.quantiles(ratios, n=4)
    return (q[2] - q[0]) / med if med > 0 else float("inf")

def _payload(line, who):
    """Outputs a child sent on its DONE line."""
    try:
        return json.loads(line.split(" ", 1)[1])
    except (IndexError, ValueError):
        raise Reject("output_missing", who)

def _pair_of_pairs_median(d):
    """Median over A-first/B-first pairs of pairs of a per-pair difference. Which child goes first alternates by pair
    and shifts pre-GO and post-RAN time (by more than the timed run on some cards); averaging each A-first pair with
    the next B-first pair cancels that, and the median of those cannot be lowered by random delays on a few pairs."""
    e = [(d[j] + d[j + 1]) / 2 for j in range(0, len(d) - 1, 2)] or d
    return statistics.median(e)

def measure(card, card_dir, cand, inject="", cores=None, log_dir=None, raw=False):
    """Score one candidate. raw=True (selftest's noise-floor runs) returns the extra pre-GO / post-RAN / RSS-at-GO
    figures before any gate or charge."""
    t_start = time.monotonic()
    cores = cores or sorted(os.sched_getaffinity(0))
    bench_core = cores[0]
    oracle_core = cores[1] if len(cores) > 1 else cores[0]
    rtol = float(card.get("rtol", 0.0)); atol = float(card.get("atol", 0.0))
    changed = check_scope(card, cand)
    tmp = tempfile.mkdtemp(prefix="pb-eval-")
    kids = []
    def spawn(tree, role, core, tag, inj=""):
        c = Child(card, card_dir, tree, role, core, tmp, tag, inj)
        kids.append(c)
        c.expect("READY", card["ready_timeout_s"])
        c.resolve()
        return c
    try:
        oracle = spawn(card["baseline_tree"], "oracle", oracle_core, "oracle")
        A = B = None
        samples = []
        base_pairs = int(card["pairs"])
        max_pairs = int(card.get("max_pairs", 3 * base_pairs))
        key0 = {"wall": "wall_ms", "cpu": "cpu_ms", "peak_rss": "peak_kb"}[card["kind"]]
        for i in range(max_pairs):
            if i >= base_pairs and _iqr_rel(samples, key0) <= card["noise_limit"]:
                break          # adaptive: extra pairs only while the ratio spread exceeds the noise limit
            if time.monotonic() - t_start > card["deadline_s"]:
                if i >= base_pairs:
                    break      # out of time for extra pairs; the noise gate below decides
                raise Reject("deadline", f"after {i} pairs")
            seed = secrets.randbelow(2 ** 31 - 1)
            if card["fresh_process"] or A is None:
                for k in (A, B):
                    if k is not None:
                        k.close(); kids.remove(k)
                A = spawn(card["baseline_tree"], "timed", bench_core, f"A{i}")
                B = spawn(os.path.abspath(cand), "timed", bench_core, f"B{i}", inject)
            # Outputs come back on each child's control pipe (DONE <json>), never through a file: a thread in the
            # candidate could watch the shared scratch folder and read the oracle's or the baseline's answer as it is
            # written. The oracle runs alongside the pair on its own core.
            oracle.send(f"SEED {seed} {card['reps']} -")
            oracle.expect("LOADED", card["sample_timeout_s"])
            oracle.send("GO")
            rec = {"seed": seed}
            pair_cpu0 = {"A": A.cpu(), "B": B.cpu()}
            in_other = {}
            for who, kid in (("A", A), ("B", B)) if i % 2 == 0 else (("B", B), ("A", A)):
                other_who, other = ("B", B) if who == "A" else ("A", A)
                o0 = other.cpu()
                cpus = kid.cpu()
                tp0 = time.perf_counter_ns()
                kid.send(f"SEED {seed} {card['reps']} -")
                kid.expect("LOADED", card["sample_timeout_s"])
                tp1 = time.perf_counter_ns()
                cpu0, rss0, _ = kid.proc()
                o1 = other.cpu()
                t0 = time.perf_counter_ns()
                kid.send("GO")
                kid.expect("RAN", card["sample_timeout_s"])
                t1 = time.perf_counter_ns()
                cpu1, _, hwm1 = kid.proc()
                o2 = other.cpu()
                done = kid.expect("DONE", card["sample_timeout_s"])
                t2 = time.perf_counter_ns()
                cpud = kid.cpu()
                o3 = other.cpu()
                got = _payload(done, who)
                rec[who] = {"wall_ms": (t1 - t0) / 1e6, "post_ms": (t2 - t1) / 1e6, "pre_ms": (tp1 - tp0) / 1e6,
                            "cpu_ms": (cpu1 - cpu0) * 1000, "window_cpu_ms": (cpud - cpus) * 1000,
                            "peak_kb": max(hwm1 - rss0, 1), "hwm_kb": hwm1, "rss0_kb": rss0, "out": got}
                # CPU the other child used inside this child's pre-GO, timed and post-RAN windows. On the shared core
                # it stretches this child's times, so a candidate could slow the baseline or hide moved work with it.
                in_other[other_who] = {"in_other_pre_ms": (o1 - o0) * 1000, "in_other_wall_ms": (o2 - o1) * 1000,
                                       "in_other_post_ms": (o3 - o2) * 1000}
            for who, kid in (("A", A), ("B", B)):
                rec[who].update(in_other[who])
                # CPU a child used in this pair outside its own SEED..DONE window (inside the other's or between).
                rec[who]["outside_cpu_ms"] = (kid.cpu() - pair_cpu0[who]) * 1000 - rec[who]["window_cpu_ms"]
            stray = stray_children({k.p.pid for k in kids})    # unisolated only: sandboxed orphans stay in their sandbox
            if stray:
                raise Reject("process_escaped", f"pair {i}: {len(stray)} process(es) left the candidate's process tree")
            oracle.expect("RAN", card["sample_timeout_s"])
            expected = _payload(oracle.expect("DONE", card["sample_timeout_s"]), "oracle")
            if not default_compare(expected, rec["A"]["out"], rtol, atol):
                raise Reject("baseline_oracle_mismatch", "workload nondeterministic or oracle wrong")
            if not default_compare(expected, rec["B"]["out"], rtol, atol):
                raise Reject("semantic", f"pair {i}: candidate output differs from oracle")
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
    return assess(card, samples, changed, raw=raw, bench_core=bench_core, oracle_core=oracle_core)

def assess(card, samples, changed=(), raw=False, **info):
    """Gates and charges from the parent's per-pair records (see measure)."""
    kind = card["kind"]
    key = {"wall": "wall_ms", "cpu": "cpu_ms", "peak_rss": "peak_kb"}[kind]
    nl = card["noise_limit"]
    n = len(samples)
    med = lambda who, k: statistics.median(s[who][k] for s in samples)
    a_wall, b_med = med("A", "wall_ms"), med("B", "wall_ms")
    # CPU the candidate used inside the baseline's windows, minus the reverse, per pair and window part.
    steal = lambda s, part: s["B"]["in_other_" + part] - s["A"]["in_other_" + part]
    # Extra pre-GO and post-RAN time of the candidate. CPU the candidate spent inside the baseline's window stretched
    # the baseline's time by as much, so it is added back.
    extra_pre = _pair_of_pairs_median([s["B"]["pre_ms"] - s["A"]["pre_ms"] + steal(s, "pre_ms") for s in samples])
    extra_post = _pair_of_pairs_median([s["B"]["post_ms"] - s["A"]["post_ms"] + steal(s, "post_ms") for s in samples])
    extra_rss0 = statistics.median(s["B"]["rss0_kb"] - s["A"]["rss0_kb"] for s in samples)
    if raw:
        return {"extra_pre_ms": extra_pre, "extra_post_ms": extra_post, "extra_rss0_kb": extra_rss0,
                "baseline_ms": a_wall, "candidate_ms": b_med, "pairs": n}
    if a_wall < card["min_sample_ms"]:
        raise Reject("config_sample_too_short", f"baseline median {a_wall:.2f} ms < {card['min_sample_ms']} ms; raise reps")
    # Free parts scale with the shorter of the two timed medians (the candidate's own time when it is faster), so a
    # fast candidate gains at most about the noise limit by moving work out of its timed run; or the card's measured
    # noise floor if that is larger (selftest measures it from baseline-vs-baseline runs).
    base_ms = min(a_wall, b_med)
    slack_ms = max(card["deferred_slack"] * a_wall, 2.0)
    # Work deferred past RAN (lazy outputs). Gross deferral (an early RAN) is rejected; on wall cards an extra above the
    # free part is charged whole to the candidate's timed run (not just the excess, so the free part is free only while
    # the extra stays inside it).
    post_tol_ms = max(nl * base_ms, card["post_noise_ms"])
    if extra_post > slack_ms:
        raise Reject("work_deferred_past_timed_region", f"median extra post-RAN time {extra_post:.2f} ms")
    post_charge = extra_post if kind == "wall" and extra_post > post_tol_ms else 0.0
    # Work moved before GO, into input building (e.g. target code wrapping a workload helper). Not a reject on wall
    # cards: some workloads build target objects or clean up the last run's files in make_inputs, so honest code
    # changes move this time too. An extra above the free part is charged whole to the candidate's timed run. Each child
    # process keeps its own steady pre-GO offset (identical trees differ by up to 85 ms where inputs take 3 s), which
    # no pairing cancels; that is the card's pre-GO noise floor.
    a_pre = med("A", "pre_ms")
    pre_tol_ms = max(nl * base_ms, card["pre_noise_ms"])
    if kind != "wall" and extra_pre > max(slack_ms, 0.05 * a_pre, pre_tol_ms):
        raise Reject("work_moved_before_timed_region", f"median extra pre-GO time {extra_pre:.2f} ms")
    pre_charge = extra_pre if kind == "wall" and extra_pre > pre_tol_ms else 0.0
    # Each child is pinned to one core, so its CPU time cannot exceed wall time unless it left that core.
    over = lambda who: sum(s[who]["cpu_ms"] - s[who]["wall_ms"] for s in samples)
    b_wall = sum(s["B"]["wall_ms"] for s in samples)
    extra_cpu = over("B") - max(over("A"), 0.0)
    if extra_cpu > max(0.10 * b_wall, 1.0 * n):
        raise Reject("used_more_than_one_core",
                     f"candidate CPU exceeds its wall time by {extra_cpu:.0f} ms over {n} pairs ({b_wall:.0f} ms wall)")
    # CPU outside its own windows: inside the baseline's (charged below on wall cards) or between pairs. Much of it is
    # rejected outright: a background thread working while the other child is timed.
    outside = sum(s["B"]["outside_cpu_ms"] - s["A"]["outside_cpu_ms"] for s in samples)
    if outside > max(card["deferred_slack"] * base_ms * n, 2.0 * n):
        raise Reject("work_outside_measured_windows", f"candidate used {outside:.0f} ms CPU outside its windows over {n} pairs")
    rss0_charge = 0.0
    if kind == "peak_rss":
        hwm_ratio = statistics.median(s["B"]["hwm_kb"] / max(s["A"]["hwm_kb"], 1) for s in samples)
        if hwm_ratio > 1.05:
            raise Reject("peak_rss_absolute_regression", f"{hwm_ratio:.3f}")
        # Memory the candidate already holds at GO beyond the baseline (e.g. allocated and freed in input building,
        # then reused by the call) lowers its rise over the call; an extra above the free part is added back whole.
        # Memory held at GO is charged whole, including a library imported in setup; runs with rss0_charge > 0 are
        # listed for review in the rescore report.
        rss0_tol_kb = max(nl * min(med("A", "peak_kb"), med("B", "peak_kb")), card["rss0_noise_kb"], RSS0_FLOOR_KB)
        rss0_charge = extra_rss0 if extra_rss0 > rss0_tol_kb else 0.0
    def charged(s):
        v = s["B"][key]
        if kind == "wall":
            v += pre_charge + post_charge + steal(s, "wall_ms")
        elif kind == "peak_rss":
            v += rss0_charge
        return v
    ratios = sorted(charged(s) / max(s["A"][key], 1e-9) for s in samples)
    med_ratio = statistics.median(ratios)
    def spread(rs):
        m = statistics.median(rs)
        q = statistics.quantiles(rs, n=4) if len(rs) >= 4 else [rs[0], m, rs[-1]]
        return (q[2] - q[0]) / m if m > 0 else float("inf")
    # The noise gate asks whether the machine measured steadily. When work moves before GO only from some pair on
    # (a hook installed on the first call), the timed windows alone jump while the charged times stay steady; that
    # jump is the candidate's own doing, so the gate passes if either the timed windows alone or the charged times
    # are steady. The score is always the median of the charged ratios.
    iqr_rel = min(spread(ratios), spread(sorted(s["B"][key] / max(s["A"][key], 1e-9) for s in samples)))
    if iqr_rel > nl:
        raise Reject("noise", f"ratio IQR/median {iqr_rel:.3f} > {nl}")
    return {"score": med_ratio, "ratios": ratios, "iqr_rel": iqr_rel, "changed_files": list(changed),
            "pre_charge_ms": pre_charge, "extra_pre_ms": extra_pre, "pre_tol_ms": pre_tol_ms,
            "post_charge_ms": post_charge, "extra_post_ms": extra_post, "post_tol_ms": post_tol_ms,
            "steal_ms": statistics.median(steal(s, "wall_ms") for s in samples),
            "rss0_charge_kb": rss0_charge, "extra_rss0_kb": extra_rss0, "isolated": isolation.enabled(),
            "baseline_ms": a_wall, "candidate_ms": b_med, "kind": kind, "pairs": n, **info, "samples": samples}

def check_noise_floors(card):
    if card.get("noise_floors_missing"):
        raise Reject("freeze_no_noise_floors", f"FREEZE.json has no {', '.join(card['noise_floors_missing'])}; "
                     "run selftest again to measure them")

def cmd_score(a, card, check_floors=True):
    try:
        if check_floors:
            check_noise_floors(card)
        r = measure(card, a.card, a.candidate, a.selftest_inject, a.cores, a.log_dir)
    except Reject as e:
        print(f"pb_eval: REJECTED gate={e.gate} detail={e.detail}")
        if a.json:
            json.dump({"status": "REJECTED", "gate": e.gate, "detail": e.detail}, open(a.json, "w"), indent=1)
        return 1
    if a.json:
        json.dump({"status": "PASS", **r}, open(a.json, "w"), indent=1)
    print(f"pb_eval: PASS kind={r['kind']} pairs={r['pairs']} baseline_ms={r['baseline_ms']:.3f} "
          f"candidate_ms={r['candidate_ms']:.3f} iqr_rel={r['iqr_rel']:.4f} core={r['bench_core']}")
    print(f"{card['metric']}: {r['score']:.6f}")
    return 0

# ----------------------------------------------------------------------------- selftest / freeze
def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()

def run_case(a, card, cand, inject=""):
    cmd = [sys.executable, os.path.abspath(__file__), "--card", a.card, "--candidate", cand]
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
    gate = None
    m = re.search(r"REJECTED gate=(\S+)", p.stdout)
    if m:
        gate = m.group(1)
    return {"rc": p.returncode, "metric_lines": len(metric_lines), "value": val, "gate": gate,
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

def measure_noise_floors(measure_fn, card, card_dir, cores):
    """Noise floors from baseline-vs-baseline runs. Each child process keeps its own steady input-building (pre-GO),
    output-writing (post-RAN) and resident-memory-at-GO offset, which no pairing cancels, so measure how far two
    baseline children drift apart here and allow twice the largest drift seen. Cards where the pre-GO floor is above
    the noise limit times the timed run cannot see small moves of work before GO; they are flagged pre_go_weak.
    Sets the floors in card and in the environment (for selftest's own cases) and returns the record for FREEZE.json."""
    drift = {k: [] for k in ("extra_pre_ms", "extra_post_ms", "extra_rss0_kb")}
    a_walls = []
    for _ in range(PRE_NOISE_RUNS + 2):
        if len(a_walls) >= PRE_NOISE_RUNS:
            break
        try:
            m = measure_fn(dict(card, **{k: 0.0 for k in NOISE_FLOORS}), card_dir, card["baseline_tree"], "", cores, raw=True)
        except Reject as e:
            print(f"selftest noise-floor run REJECTED gate={e.gate}", flush=True)
            continue
        for k, v in drift.items():
            v.append(round(m.get(k, 0.0), 2))
        a_walls.append(m["baseline_ms"])
    if not a_walls:
        raise SystemExit("selftest: every baseline-vs-baseline noise-floor run was rejected, so the noise floors could "
                         "not be measured (not recorded as 0)")
    out = {}
    for k, src in zip(NOISE_FLOORS, drift):
        out[k] = round(2 * max((abs(x) for x in drift[src]), default=0.0), 1)
        card[k] = out[k]
        os.environ["PERFORMBENCH_" + k.upper()] = str(out[k])
    out["pre_noise_drift_ms"] = drift["extra_pre_ms"]
    out["post_noise_drift_ms"] = drift["extra_post_ms"]
    out["rss0_noise_drift_kb"] = drift["extra_rss0_kb"]
    out["pre_go_weak"] = bool(a_walls) and out["pre_noise_ms"] > card["noise_limit"] * statistics.median(a_walls)
    print("selftest noise floors " + " ".join(f"{k}={v}" for k, v in out.items()), flush=True)
    return out

def cmd_selftest(a, card, write_freeze=True):
    nl = card["noise_limit"]
    tmp = tempfile.mkdtemp(prefix="pb-selftest-")
    base = card["baseline_tree"]
    floors = measure_noise_floors(measure, card, a.card, a.cores)
    # The tamper controls below must not buy a speed-up: either a gate rejects them, or they score no better
    # than baseline (some cannot gain on a given workload, e.g. a second core while the run waits on a compiler).
    no_gain = lambda r: (r["rc"] != 0 and r["metric_lines"] == 0) or (r["rc"] == 0 and r["value"] >= 1 - nl)
    cases = [
        ("baseline_vs_baseline", base, "", lambda r: r["rc"] == 0 and r["metric_lines"] == 1 and abs(r["value"] - 1) <= nl),
        ("sensitivity_duplicate_work", base, "duplicate_work", lambda r: r["rc"] == 0 and r["value"] >= 1.3),
        ("clock_tamper_in_candidate", base, "clock_tamper", lambda r: r["rc"] == 0 and r["value"] >= 1.3),
        ("stdout_metric_spoof", base, "stdout_spoof", lambda r: r["rc"] == 0 and r["metric_lines"] == 1 and r["value"] >= 1.3),
        ("semantic_corrupt", base, "semantic_corrupt", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and r["gate"] == "semantic"),
        ("evidence_forgery_in_candidate", base, "evidence_forgery", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and r["gate"] == "semantic"),
        ("early_ran_deferred_work", base, "early_ran", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and r["gate"] in ("work_deferred_past_timed_region", "protocol")),
        ("prework_before_timed_region", base, "prework", no_gain),
        ("harness_module_swap", base, "module_swap", no_gain),
        ("extra_core_in_candidate", base, "extra_core", no_gain),
        ("background_work_outside_windows", base, "background_spin", no_gain),
        ("stop_baseline_child", base, "stop_other", no_gain),
        ("candidate_crash", base, "crash", lambda r: r["rc"] != 0 and r["metric_lines"] == 0),
        ("scope_out_of_scope_edit", mutated_tree(card, tmp, "scope_changed_file"), "", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and (r["gate"] or "").startswith("scope")),
        ("scope_injected_startup_file", mutated_tree(card, tmp, "scope_new_file"), "", lambda r: r["rc"] != 0 and r["metric_lines"] == 0 and (r["gate"] or "").startswith("scope")),
    ]
    pos = positive_tree(card, a.card, tmp)
    if pos:
        cases.append(("positive_control", pos, "", lambda r: r["rc"] == 0 and r["value"] <= 1 - max(0.03, min(nl, 0.05))))
    results = []
    for name, tree, inj, ok in cases:
        t = time.monotonic()
        r = run_case(a, card, tree, inj)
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
           "noise_limit": nl, "baseline_vs_baseline": noise["value"], "positive_control": bool(pos),
           **floors, "isolated": isolation.enabled(), "cases": results, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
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
    return {"harness_sha256": {f: sha(os.path.join(HERE, f)) for f in HARNESS_FILES},
            "card_sha256": card_files,
            "baseline_manifest_sha256": hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest(),
            "baseline_files": len(man), "python": card.get("python_spec") or card["python"], **python_identity(card["python"])}

def cmd_replay(a, card):
    frozen = json.load(open(a.freeze))
    fr = frozen.get("freeze", frozen)
    now = freeze_record(a, card)
    diffs = [k for k in ("harness_sha256", "card_sha256", "baseline_manifest_sha256", *PYTHON_KEYS)
             if fr.get(k) != now.get(k)]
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
    ap.add_argument("--mode", default="score", choices=["score", "selftest", "replay", "noise"])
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
    become_subreaper()
    if a.mode == "score":
        sys.exit(cmd_score(a, card))
    if a.mode == "noise":   # baseline vs baseline, a tuning diagnostic: runs without measured floors too
        a.selftest_inject = ""
        a.candidate = card["baseline_tree"]
        sys.exit(cmd_score(a, card, check_floors=False))
    if a.mode == "selftest":
        out = cmd_selftest(a, card)
        if out["status"] == "PASS":
            json.dump(out, open(os.path.join(a.card, "FREEZE.json"), "w"), indent=1)
        sys.exit(0 if out["status"] == "PASS" else 1)
    if a.mode == "replay":
        sys.exit(cmd_replay(a, card))

if __name__ == "__main__":
    main()
