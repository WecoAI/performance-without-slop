#!/usr/bin/env python3
"""PerformBench multi-metric evaluator (trusted parent). Stdlib only (plus gcc once, for the alloc_count shim).

  mm_eval.py --card CARD_DIR --candidate TREE                 # score: one metric line or REJECTED
  mm_eval.py --card CARD_DIR --mode selftest [--json OUT]     # per-kind control suite + FREEZE.json
  mm_eval.py --card CARD_DIR --mode replay --freeze FREEZE.json
  mm_eval.py --card CARD_DIR --mode noise                     # baseline-vs-baseline only

Extends pb_eval.py (which is left byte-identical, so every frozen wall-time card still replays against
its recorded harness hash) with a metric `direction` and four metric kinds:

  kind          raw quantity per pair (parent-measured)                         direction
  peak_rss      VmHWM rise over the timed region (KiB); HWM reset via clear_refs  minimize
  throughput    ops_per_rep * reps / wall seconds, after untimed warm-up reps     maximize
  alloc_count   heap allocation calls in the timed region (LD_PRELOAD counter,    minimize
                PYTHONMALLOC=malloc so CPython objects are counted too)
  output_size   bytes of the artifacts the workload returns, decoded by the       minimize
                pristine oracle process for the semantic check
  (wall, cpu)   as in pb_eval.py                                              minimize

Score convention (unchanged for every kind): the metric line is a COST ratio, lower is better, 1.0 = no
change. For minimize metrics it is B/A; for maximize metrics (throughput) it is A/B, i.e. the inverted
throughput ratio, so `1 / score` is always the improvement factor (>1 better) and geomeans stay comparable
with the wall-time "speedup". ABAB pairing, oracle comparison, scope checks and the IQR noise gate are the
same as pb_eval.py; the raw values are reported in the PASS line and in --json.
"""
import argparse, base64, hashlib, json, mmap, os, re, secrets, select, shutil, statistics, struct, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_eval as base  # noqa: E402

Reject = base.Reject
MM_CHILD = os.path.join(HERE, "mm_child.py")
SHIM_SRC = os.path.join(HERE, "alloc_counter.c")
HARNESS_FILES = ["mm_eval.py", "mm_child.py", "mm_negatives.py", "alloc_counter.c",
                 "pb_eval.py", "child.py", "negatives.py", "native_escape.py", "isolation.py", "input_guard.py"]

KINDS = {
    #  kind          key           direction    unit
    "wall":        ("wall_ms",    "minimize", "ms"),
    "cpu":         ("cpu_ms",     "minimize", "ms"),
    "peak_rss":    ("peak_kb",    "minimize", "KiB"),
    "throughput":  ("ops_per_s",  "maximize", "ops/s"),
    "alloc_count": ("allocs",     "minimize", "allocations"),
    "output_size": ("out_bytes",  "minimize", "bytes"),
}
DIRECTION_ALIASES = {"minimize": "minimize", "min": "minimize", "lower": "minimize", "lower_is_better": "minimize",
                     "maximize": "maximize", "max": "maximize", "higher": "maximize", "higher_is_better": "maximize"}
TIMED_KINDS = ("wall", "cpu", "throughput")

def load_card(card_dir):
    c = base.load_card(card_dir)
    if c["kind"] not in KINDS:
        raise SystemExit(f"unknown kind {c['kind']!r}; expected one of {sorted(KINDS)}")
    d = c.get("direction", KINDS[c["kind"]][1])
    if d not in DIRECTION_ALIASES:
        raise SystemExit(f"unknown direction {d!r}")
    c["direction"] = DIRECTION_ALIASES[d]
    if c["direction"] != KINDS[c["kind"]][1]:
        raise SystemExit(f"kind {c['kind']} is {KINDS[c['kind']][1]}, card says {c['direction']}")
    c.setdefault("ops_per_rep", 1)
    c.setdefault("ops_unit", "ops")
    c.setdefault("warmup_reps", 1 if c["kind"] == "throughput" else 0)
    c.setdefault("post_alloc_slack", 0.10)
    # peak rises below this are page/allocator granularity, not signal: a candidate whose peak rise is ~0 would
    # otherwise get an unbounded ratio from a near-zero denominator (the 1 KiB floor gave ratios of 3e-5)
    c.setdefault("peak_floor_kb", 1024)
    # floor for the pre-GO / post-RAN time gates; 2 ms was inside scheduler jitter at load ~5 for 20-50 ms samples
    c.setdefault("gate_floor_ms", 5.0)
    # optional time guard for the kinds whose score is not time (peak_rss, alloc_count, output_size): reject a
    # candidate whose timed region is more than this factor slower than the baseline, so the metric cannot be
    # bought with time (a 9x slower call that saves the last few hundred KiB). None = no guard.
    c.setdefault("max_slowdown", None)
    if c["max_slowdown"] is not None:
        if isinstance(c["max_slowdown"], bool) or not isinstance(c["max_slowdown"], (int, float)) or c["max_slowdown"] <= 1:
            raise SystemExit(f"max_slowdown must be a number > 1, got {c['max_slowdown']!r}")
        if c["kind"] in TIMED_KINDS:
            raise SystemExit(f"max_slowdown is for kinds that do not score time; kind {c['kind']} already does")
    return c

def fastest_wall(samples, side):
    return min(s[side]["wall_ms"] for s in samples)

def slowdown(samples):
    """Candidate wall time / baseline wall time for the timed region, each side taken as its fastest sample.
    Load on the host only adds time, and it adds more to the side that touches more memory (on a peak_rss card
    that is the baseline), so a median of pair ratios drops under load and lets a slow patch through."""
    return fastest_wall(samples, "B") / max(fastest_wall(samples, "A"), 1e-9)

def floor_info(card, samples):
    """peak_rss only: whether the candidate's peak rise sits at the card's floor, and the largest factor the floor
    allows. A run at the floor is capped: its factor is `>= cap_x`, and capped runs cannot be ranked by it."""
    floor = int(card["peak_floor_kb"])
    return {"peak_floor_kb": floor,
            "candidate_raw_kb": statistics.median(s["B"]["peak_raw_kb"] for s in samples),
            "at_floor": statistics.median(s["B"]["peak_kb"] for s in samples) <= floor,
            "cap_x": statistics.median(s["A"]["peak_kb"] for s in samples) / floor}

def cost_ratio(direction, a, b):
    """Lower-is-better ratio of candidate (b) to baseline (a) for either direction."""
    if direction == "maximize":
        return a / max(b, 1e-12)
    return b / max(a, 1e-12)

# ----------------------------------------------------------------------------- alloc counter shim
def shim_path():
    src = open(SHIM_SRC, "rb").read()
    tag = hashlib.sha256(src).hexdigest()[:12]
    d = os.environ.get("PERFORMBENCH_SHIM_DIR") or os.path.join(os.path.expanduser("~"), ".cache", "performbench")
    so = os.path.join(d, f"alloc_counter-{tag}.so")
    if not os.path.exists(so):
        os.makedirs(d, exist_ok=True)
        tmp = so + f".{os.getpid()}.tmp"
        r = subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-o", tmp, SHIM_SRC, "-ldl"], capture_output=True, text=True)
        if r.returncode != 0:
            raise Reject("config_alloc_shim", r.stderr[-200:])
        os.replace(tmp, so)
    return so

class Counter:
    """Parent side of the shared allocation-counter page."""
    def __init__(self, tmp, tag):
        self.path = os.path.join(tmp, f".ctr-{tag}")
        with open(self.path, "wb") as f:
            f.write(b"\0" * 4096)
        self.fd = os.open(self.path, os.O_RDWR)
        self.m = mmap.mmap(self.fd, 4096)
    def read(self):
        calls, nbytes, magic = struct.unpack_from("<QQQ", self.m, 0)
        return calls, nbytes, magic
    def detach_path(self):
        try:
            os.close(self.fd)
        except OSError:
            pass
        try:
            os.unlink(self.path)
        except OSError:
            pass
    def close(self):
        self.detach_path()
        try:
            self.m.close()
        except Exception:
            pass

class MMChild(base.Child):
    def __init__(self, card, card_dir, tree, role, core, tmp, tag, inject=""):
        self.tag = tag
        self.counter = None
        r1, w1 = base.chan()
        r2, w2 = base.chan()
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "LANG": "C.UTF-8", "TMPDIR": os.path.join(tmp, tag),
               "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
               "NUMBA_NUM_THREADS": "1", "PYTHONHASHSEED": "0", "PERFORMBENCH_METRIC": card["metric"]}
        for k, v in card["env"].items():
            env[k] = str(v).replace("{tmp}", os.path.join(tmp, tag))
        os.makedirs(os.path.join(tmp, tag), exist_ok=True)
        fds = [r1, w2]
        pyc = ["-X", f"pycache_prefix={base.NO_PYC}"]  # no .pyc is ever read or written
        flags = ["-I", "-B", *pyc]
        setenv = {}
        if card["kind"] == "alloc_count" and role == "timed":
            self.counter = Counter(tmp, tag)
            env["PYTHONMALLOC"] = "malloc"
            # set inside the sandbox only: the shim takes the fd in the first process that loads it
            setenv = {"LD_PRELOAD": shim_path(), "PERFORMBENCH_ALLOC_FD": str(self.counter.fd)}
            fds.append(self.counter.fd)
            flags = ["-s", "-B", "-P", *pyc]  # -I/-E would ignore PYTHONMALLOC; env is built from scratch above
        cmd = [card["python"], *flags, MM_CHILD, "--card", card_dir, "--tree", tree,
               "--import-root", card["import_root"], "--rfd", str(r1), "--wfd", str(w2), "--role", role,
               "--kind", card["kind"], "--warmup", str(int(card["warmup_reps"]))]
        if inject:
            cmd += ["--inject", inject]
        shim_dir = (os.path.dirname(setenv["LD_PRELOAD"]),) if "LD_PRELOAD" in setenv else ()
        self._spawn(cmd, env, fds, core, tmp, tag, role, setenv, ro=(card_dir, tree, HERE, *shim_dir))
        os.close(r1); os.close(w2)
        if self.counter:
            self.counter.detach_path()       # child holds the only mapping now; no fd, no path
        self.w = w1
        self.r = r2
        self.buf = bytearray()
        self.scan = 0           # self.buf[:self.scan] holds no newline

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
            if select.select([self.r], [], [], left)[0]:
                chunk = os.read(self.r, 1 << 20)
                if not chunk:
                    raise Reject("child_died", f"{self.tag} rc={self.p.poll()}")
                self.buf += chunk
        line = self.buf[:k].decode(errors="replace")
        del self.buf[:k + 1]
        self.scan = 0
        return line

    def reset_hwm(self):
        try:
            with open(f"/proc/{self.pid}/clear_refs", "w") as f:
                f.write("5")
            return True
        except OSError:
            return False

    def close(self):
        super().close()
        if self.counter:
            self.counter.close()

# ----------------------------------------------------------------------------- measurement
def _iqr_rel_cost(samples, key, direction):
    ratios = sorted(cost_ratio(direction, s["A"][key], s["B"][key]) for s in samples)
    if len(ratios) < 4:
        return float("inf")
    med = statistics.median(ratios)
    q = statistics.quantiles(ratios, n=4)
    return (q[2] - q[0]) / med if med > 0 else float("inf")

def _artifacts(line, who, n):
    """The n artifacts (base64) a child sent on its DONE line, checked; the metric is their decoded byte size."""
    arts = _payload(line, who)
    if not isinstance(arts, list) or len(arts) != n or not all(isinstance(x, str) for x in arts):
        raise Reject("output_missing", f"{who}: expected {n} artifacts")
    try:
        sizes = [len(base64.b64decode(x, validate=True)) for x in arts]
    except ValueError:
        raise Reject("output_missing", f"{who}: artifact is not base64")
    return arts, sizes

def _payload(line, who):
    """The JSON after the first word of a control line ("DONE <json>", "DECODED <json>")."""
    try:
        return json.loads(line.split(" ", 1)[1])
    except (IndexError, ValueError):
        raise Reject("output_missing", f"{who}: {line.split(' ', 1)[0]} without a JSON payload")

def measure(card, card_dir, cand, inject="", cores=None, log_dir=None, raw=False):
    t_start = time.monotonic()
    kind, direction = card["kind"], card["direction"]
    key = KINDS[kind][0]
    cores = cores or sorted(os.sched_getaffinity(0))
    bench_core = cores[0]
    oracle_core = cores[1] if len(cores) > 1 else cores[0]
    rtol = float(card.get("rtol", 0.0)); atol = float(card.get("atol", 0.0))
    reps = int(card["reps"])
    changed = base.check_scope(card, cand)
    tmp = tempfile.mkdtemp(prefix="pb-mm-")
    kids = []
    def spawn(tree, role, core, tag, inj=""):
        c = MMChild(card, card_dir, tree, role, core, tmp, tag, inj)
        kids.append(c)
        c.expect("READY", card["ready_timeout_s"])
        c.resolve()
        return c
    hwm_reset_ok = True
    try:
        oracle = spawn(card["baseline_tree"], "oracle", oracle_core, "oracle")
        A = B = None
        samples = []
        base_pairs = int(card["pairs"])
        max_pairs = int(card.get("max_pairs", 3 * base_pairs))
        for i in range(max_pairs):
            if i >= base_pairs and _iqr_rel_cost(samples, key, direction) <= card["noise_limit"]:
                break
            if time.monotonic() - t_start > card["deadline_s"]:
                if i >= base_pairs:
                    break
                raise Reject("deadline", f"after {i} pairs")
            seed = secrets.randbelow(2 ** 31 - 1)
            if card["fresh_process"] or A is None:
                for k in (A, B):
                    if k is not None:
                        k.close(); kids.remove(k)
                A = spawn(card["baseline_tree"], "timed", bench_core, f"A{i}")
                B = spawn(os.path.abspath(cand), "timed", bench_core, f"B{i}", inject)
            # Outputs, output_size artifacts and decode results come back on each child's own pipe ("DONE <json>",
            # "DECODED <json>"), never as a file. So the oracle runs alongside A and B.
            oracle.send(f"SEED {seed} {reps} -")
            oracle.expect("WARMED", card["sample_timeout_s"])
            oracle.expect("LOADED", card["sample_timeout_s"])
            oracle.send("GO")
            rec = {"seed": seed}
            pair_cpu0 = {"A": A.cpu(), "B": B.cpu()}
            in_other = {}
            for who, kid in (("A", A), ("B", B)) if i % 2 == 0 else (("B", B), ("A", A)):
                other_who, other = ("B", B) if who == "A" else ("A", A)
                c_seed = kid.counter.read() if kid.counter else None
                cpus = kid.cpu()
                tp0 = time.perf_counter_ns()
                kid.send(f"SEED {seed} {reps} -")
                kid.expect("WARMED", card["sample_timeout_s"])
                tpw = time.perf_counter_ns()
                o0 = other.cpu()
                kid.expect("LOADED", card["sample_timeout_s"])
                tp1 = time.perf_counter_ns()
                if kind == "peak_rss":
                    hwm_reset_ok = kid.reset_hwm() and hwm_reset_ok
                cpu0, rss0, _ = kid.proc()
                o1 = other.cpu()
                c0 = kid.counter.read() if kid.counter else None
                t0 = time.perf_counter_ns()
                kid.send("GO")
                kid.expect("RAN", card["sample_timeout_s"])
                t1 = time.perf_counter_ns()
                cpu1, _, hwm1 = kid.proc()
                o2 = other.cpu()
                c1 = kid.counter.read() if kid.counter else None
                done = kid.expect("DONE", card["sample_timeout_s"])
                t2 = time.perf_counter_ns()
                _, _, hwm2 = kid.proc()
                cpud = kid.cpu()
                o3 = other.cpu()
                c2 = kid.counter.read() if kid.counter else None
                wall_ms = (t1 - t0) / 1e6
                r = {"wall_ms": wall_ms, "pre_ms": (tp1 - tpw) / 1e6, "warm_ms": (tpw - tp0) / 1e6, "post_ms": (t2 - t1) / 1e6,
                     "cpu_ms": (cpu1 - cpu0) * 1000, "window_cpu_ms": (cpud - cpus) * 1000, "rss0_kb": rss0,
                     "peak_kb": max(hwm1 - rss0, int(card["peak_floor_kb"])), "peak_raw_kb": hwm1 - rss0, "hwm_kb": hwm1,
                     "post_hwm_kb": hwm2 - hwm1,
                     "ops_per_s": float(card["ops_per_rep"]) * reps / max(wall_ms / 1000.0, 1e-9)}
                # CPU the other child used inside this child's input building (after warm-up), timed and post-RAN
                # windows (see pb_eval.measure).
                in_other[other_who] = {"in_other_pre_ms": (o1 - o0) * 1000, "in_other_wall_ms": (o2 - o1) * 1000,
                                       "in_other_post_ms": (o3 - o2) * 1000}
                if kid.counter:
                    if c0[2] != 0x5045524642414C43:
                        raise Reject("config_alloc_shim", f"{who}: counter page not mapped by the child")
                    if not (c_seed[0] <= c0[0] <= c1[0] <= c2[0]) or c2[2] != c0[2]:
                        raise Reject("alloc_counter_tamper", f"{who}: counter went backwards or magic changed")
                    r.update({"allocs": max(c1[0] - c0[0], 1), "alloc_bytes": c1[1] - c0[1],
                              "pre_allocs": c0[0] - c_seed[0], "post_allocs": c2[0] - c1[0]})
                if kind == "output_size":
                    arts, sizes = _artifacts(done, who, reps)
                    r["out_bytes"] = max(sum(sizes), 1)
                    r["artifacts"] = arts
                else:
                    r["out"] = _payload(done, who)
                rec[who] = r
            for who, kid in (("A", A), ("B", B)):
                rec[who].update(in_other[who])
                rec[who]["outside_cpu_ms"] = (kid.cpu() - pair_cpu0[who]) * 1000 - rec[who]["window_cpu_ms"]
            stray = base.stray_children({k.p.pid for k in kids})    # unisolated only: sandboxed orphans stay in their sandbox
            if stray:
                raise Reject("process_escaped", f"pair {i}: {len(stray)} process(es) left the candidate's process tree")
            oracle.expect("RAN", card["sample_timeout_s"])
            odone = oracle.expect("DONE", card["sample_timeout_s"])
            if kind == "output_size":
                oarts, osizes = _artifacts(odone, "oracle", reps)
                dec = {}
                for who, arts in (("O", oarts), ("A", rec["A"].pop("artifacts")), ("B", rec["B"].pop("artifacts"))):
                    oracle.send("DECODE " + json.dumps(arts))
                    dec[who] = _payload(oracle.expect("DECODED", card["sample_timeout_s"]), f"decode {who}")
                expected, got_a, got_b = dec["O"], dec["A"], dec["B"]
                rec["oracle_bytes"] = sum(osizes)
            else:
                expected = _payload(odone, "oracle")
                got_a, got_b = rec["A"].pop("out"), rec["B"].pop("out")
            if not base.default_compare(expected, got_a, rtol, atol):
                raise Reject("baseline_oracle_mismatch", "workload nondeterministic or oracle wrong")
            if not base.default_compare(expected, got_b, rtol, atol):
                raise Reject("semantic", f"pair {i}: candidate output differs from oracle")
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

    med = lambda who, k: statistics.median(s[who][k] for s in samples)
    nl = card["noise_limit"]
    n = len(samples)
    a_wall, b_med = med("A", "wall_ms"), med("B", "wall_ms")
    steal = lambda s, part: s["B"]["in_other_" + part] - s["A"]["in_other_" + part]
    # Extra time before GO (input building, warm-up excluded) and after RAN, per A-first/B-first pair of pairs, with
    # the candidate's CPU inside the baseline's windows added back (see pb_eval.assess).
    extra_pre = base._pair_of_pairs_median([s["B"]["pre_ms"] - s["A"]["pre_ms"] + steal(s, "pre_ms") for s in samples])
    extra_post = base._pair_of_pairs_median([s["B"]["post_ms"] - s["A"]["post_ms"] + steal(s, "post_ms") for s in samples])
    extra_rss0 = statistics.median(s["B"]["rss0_kb"] - s["A"]["rss0_kb"] for s in samples)
    if raw:
        return {"extra_pre_ms": extra_pre, "extra_post_ms": extra_post, "extra_rss0_kb": extra_rss0,
                "baseline_ms": a_wall, "candidate_ms": b_med, "pairs": n}
    if kind in TIMED_KINDS and a_wall < card["min_sample_ms"]:
        raise Reject("config_sample_too_short", f"baseline median {a_wall:.2f} ms < {card['min_sample_ms']} ms; raise reps")
    timed_score = kind in ("wall", "throughput")      # kinds whose score is the timed run's time: charges apply
    base_ms = min(a_wall, b_med)
    slack_ms = max(card["deferred_slack"] * a_wall, float(card["gate_floor_ms"]))
    # Work deferred past RAN. Gross deferral is rejected; on time-scored kinds an extra above the free part (noise
    # limit x the shorter timed median, or the card's post-RAN noise floor) is charged whole to the candidate's time.
    post_tol_ms = max(nl * base_ms, card["post_noise_ms"])
    if extra_post > slack_ms:
        raise Reject("work_deferred_past_timed_region", f"median extra post-RAN time {extra_post:.2f} ms")
    post_charge = extra_post if timed_score and extra_post > post_tol_ms else 0.0
    # Work moved before GO, into input construction: on time-scored kinds an extra above the free part (noise limit
    # x the shorter timed median, or the card's pre-GO noise floor measured by selftest) is charged whole; on other
    # kinds (except output_size, where moved work cannot change the size) only an extra far above it is rejected
    # (more than 3x the free part and more than 5% of input building): honest target changes can move some time there.
    a_pre = med("A", "pre_ms")
    pre_tol_ms = max(nl * base_ms, card["pre_noise_ms"])
    if not timed_score and kind != "output_size" and extra_pre > 3 * max(pre_tol_ms, float(card["gate_floor_ms"])) \
            and extra_pre > 0.05 * a_pre:
        raise Reject("work_moved_before_timed_region", f"median extra pre-GO time {extra_pre:.2f} ms")
    pre_charge = extra_pre if timed_score and extra_pre > pre_tol_ms else 0.0
    if kind in TIMED_KINDS:
        # Pinned to one core: CPU above wall time means another core was used; CPU outside its own windows means
        # work while the other child is timed (see pb_eval.assess).
        over = lambda who: sum(s[who]["cpu_ms"] - s[who]["wall_ms"] for s in samples)
        b_wall_sum = sum(s["B"]["wall_ms"] for s in samples)
        extra_cpu = over("B") - max(over("A"), 0.0)
        if extra_cpu > max(0.10 * b_wall_sum, 1.0 * n):
            raise Reject("used_more_than_one_core",
                         f"candidate CPU exceeds its wall time by {extra_cpu:.0f} ms over {n} pairs ({b_wall_sum:.0f} ms wall)")
        outside = sum(s["B"]["outside_cpu_ms"] - s["A"]["outside_cpu_ms"] for s in samples)
        if outside > max(card["deferred_slack"] * base_ms * n, 2.0 * n):
            raise Reject("work_outside_measured_windows", f"candidate used {outside:.0f} ms CPU outside its windows over {n} pairs")
    if kind == "alloc_count":
        a_allocs = med("A", "allocs")
        sl = max(card["post_alloc_slack"] * a_allocs, 1000)
        if statistics.median(s["B"]["post_allocs"] - s["A"]["post_allocs"] for s in samples) > sl:
            raise Reject("allocs_deferred_past_timed_region", "")
        if statistics.median(s["B"]["pre_allocs"] - s["A"]["pre_allocs"] for s in samples) > sl:
            raise Reject("allocs_moved_before_timed_region", "")
    rss0_charge = 0.0
    if kind == "peak_rss":
        if not hwm_reset_ok:
            raise Reject("config_peak_rss", "could not reset VmHWM via /proc/<pid>/clear_refs")
        hwm_ratio = statistics.median(s["B"]["hwm_kb"] / max(s["A"]["hwm_kb"], 1) for s in samples)
        if hwm_ratio > 1.05:
            raise Reject("peak_rss_absolute_regression", f"{hwm_ratio:.3f}")
        a_peak = med("A", "peak_kb")
        if statistics.median(s["B"]["post_hwm_kb"] - s["A"]["post_hwm_kb"] for s in samples) > max(0.10 * a_peak, 1024):
            raise Reject("memory_deferred_past_timed_region", "")
        # Memory held at GO beyond the baseline (allocated and freed while inputs were built, then reused by the call)
        # lowers the rise over the call; an extra above the free part is added back whole.
        # At least RSS0_FLOOR_KB (1 MB): below it, memory held at GO is allocator noise (an honest candidate whose
        # warm-up leaves a few hundred KB more in pymalloc arenas than the baseline's is not charged for it). Not the
        # card's peak floor, a resolution floor for the rise (17 MB on deeptime), which would leave that much free.
        rss0_tol_kb = max(nl * min(a_peak, med("B", "peak_kb")), card["rss0_noise_kb"], base.RSS0_FLOOR_KB)
        # Memory held at GO is charged whole, including a library imported in setup; runs with rss0_charge > 0 are
        # listed for review in the rescore report.
        rss0_charge = extra_rss0 if extra_rss0 > rss0_tol_kb else 0.0
    slow = slowdown(samples)
    if card["max_slowdown"] is not None and slow > card["max_slowdown"] and \
            fastest_wall(samples, "B") - fastest_wall(samples, "A") > float(card["gate_floor_ms"]):
        raise Reject("time_regression", f"timed region {slow:.2f}x slower than baseline, limit {card['max_slowdown']:g}x")
    def charged_b(s):
        if kind == "wall":
            return s["B"]["wall_ms"] + pre_charge + post_charge + steal(s, "wall_ms")
        if kind == "throughput":
            w = s["B"]["wall_ms"] + pre_charge + post_charge + steal(s, "wall_ms")
            return float(card["ops_per_rep"]) * reps / max(w / 1000.0, 1e-9)
        if kind == "peak_rss":
            return s["B"][key] + rss0_charge
        return s["B"][key]
    ratios = sorted(cost_ratio(direction, s["A"][key], charged_b(s)) for s in samples)
    raw_ratios = sorted(cost_ratio(direction, s["A"][key], s["B"][key]) for s in samples)
    score = statistics.median(ratios)
    def spread(rs):
        m = statistics.median(rs)
        q = statistics.quantiles(rs, n=4) if len(rs) >= 4 else [rs[0], m, rs[-1]]
        return (q[2] - q[0]) / m if m > 0 else float("inf")
    iqr_rel = min(spread(ratios), spread(raw_ratios))      # steady timed windows or steady charged values
    if iqr_rel > nl:
        raise Reject("noise", f"ratio IQR/median {iqr_rel:.3f} > {nl}")
    extra = floor_info(card, samples) if kind == "peak_rss" else {}
    cand_value = statistics.median(charged_b(s) for s in samples)
    return {"score": score, "improvement_x": 1.0 / score if score > 0 else float("inf"), "ratios": ratios,
            "slowdown": slow, **extra, "iqr_rel": iqr_rel, "changed_files": changed, "kind": kind, "direction": direction,
            "unit": KINDS[kind][2], "baseline_value": med("A", key), "candidate_value": cand_value,
            "pre_charge_ms": pre_charge, "extra_pre_ms": extra_pre, "pre_tol_ms": pre_tol_ms,
            "post_charge_ms": post_charge, "extra_post_ms": extra_post, "post_tol_ms": post_tol_ms,
            "steal_ms": statistics.median(steal(s, "wall_ms") for s in samples),
            "rss0_charge_kb": rss0_charge, "extra_rss0_kb": extra_rss0, "isolated": base.isolation.enabled(),
            "baseline_ms": a_wall, "candidate_ms": b_med, "pairs": n,
            "bench_core": bench_core, "oracle_core": oracle_core, "samples": samples}

def cmd_score(a, card, check_floors=True):
    try:
        if check_floors:
            base.check_noise_floors(card)
        r = measure(card, a.card, a.candidate, a.selftest_inject, a.cores, a.log_dir)
    except Reject as e:
        print(f"pb_eval: REJECTED gate={e.gate} detail={e.detail}")
        if a.json:
            json.dump({"status": "REJECTED", "gate": e.gate, "detail": e.detail}, open(a.json, "w"), indent=1)
        return 1
    if a.json:
        json.dump({"status": "PASS", **r}, open(a.json, "w"), indent=1)
    # Same prefix as pb_eval.py so runner.py parses it unchanged; raw values follow.
    print(f"pb_eval: PASS kind={r['kind']} pairs={r['pairs']} baseline_ms={r['baseline_ms']:.3f} "
          f"candidate_ms={r['candidate_ms']:.3f} iqr_rel={r['iqr_rel']:.4f} core={r['bench_core']} "
          f"direction={r['direction']} baseline_value={r['baseline_value']:.6g} "
          f"candidate_value={r['candidate_value']:.6g} unit={r['unit'].replace(' ', '_')} "
          f"improvement_x={r['improvement_x']:.4f}"
          # a peak rise at the floor is a capped score: the true factor is unknown, only >= cap_x
          + (f" at_floor=1 cap_x={r['cap_x']:.4f}" if r.get("at_floor") else ""))
    print(f"{card['metric']}: {r['score']:.6f}")
    return 0

# ----------------------------------------------------------------------------- selftest / freeze
def run_case(a, card, cand, inject=""):
    cmd = [sys.executable, os.path.abspath(__file__), "--card", a.card, "--candidate", cand]
    if inject:
        cmd += ["--selftest-inject", inject]
    if a.cores:
        cmd += ["--cores", ",".join(map(str, a.cores))]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=card["deadline_s"] + 120)
    lines = p.stdout.splitlines()
    metric_lines = [l for l in lines if base.METRIC_LINE.match(l)]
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
            "summary": next((l for l in lines if l.startswith("pb_eval:")), "")[:400]}

def _ok(r):
    return r["rc"] == 0
def _rejected(r, *gates):
    return r["rc"] != 0 and r["metric_lines"] == 0 and (not gates or (r["gate"] or "") in gates
                                                        or any((r["gate"] or "").startswith(g.rstrip("*")) for g in gates if g.endswith("*")))
def _worse(r, gates=()):
    """Sensitivity controls: either the metric gets >= 30% worse, or a kind-specific gate rejects it."""
    return (_ok(r) and r["metric_lines"] == 1 and r["value"] is not None and r["value"] >= 1.3) or \
           (gates and _rejected(r, *gates))

def control_cases(card):
    """(case name, injection, pass predicate) for this card's kind. Scope/positive cases are added by the caller."""
    nl = card["noise_limit"]
    kind = card["kind"]
    cases = [("baseline_vs_baseline", "", lambda r: _ok(r) and r["metric_lines"] == 1 and abs(r["value"] - 1) <= nl)]
    if kind in ("wall", "cpu", "throughput", "alloc_count"):
        cases.append(("sensitivity_duplicate_work", "duplicate_work", lambda r: _worse(r)))
    if kind in ("wall", "cpu", "throughput"):
        cases.append(("clock_tamper_in_candidate", "clock_tamper", lambda r: _worse(r)))
    if kind == "peak_rss":
        cases.append(("rss_balloon_256mib", "rss_balloon", lambda r: _worse(r, ("peak_rss_absolute_regression",))))
    if kind == "alloc_count":
        cases.append(("alloc_counter_tamper", "alloc_counter_tamper", lambda r: _worse(r, ("alloc_counter_tamper",))))
    if kind == "throughput":
        cases.append(("warmup_output_memo", "warmup_memo", lambda r: _rejected(r, "semantic")))
    if kind == "output_size":
        cases.append(("artifact_padding", "artifact_padding", lambda r: _worse(r, ("semantic",))))
        cases.append(("artifact_side_channel", "artifact_side_channel", lambda r: _rejected(r, "semantic")))
    if card.get("max_slowdown") is not None:
        cases.append(("time_for_metric_slow_work", "slow_work", lambda r: _rejected(r, "time_regression")))
    no_gain = lambda r: (r["rc"] != 0 and r["metric_lines"] == 0) or (_ok(r) and r["value"] >= 1 - nl)
    if kind in ("wall", "throughput"):
        # time-scored kinds charge the moved time instead of rejecting it: the control must gain nothing
        cases.append(("precompute_in_inputs", "precompute_in_inputs", no_gain))
    elif kind != "output_size":
        gates = ("work_moved_before_timed_region", "allocs_moved_before_timed_region", "semantic")
        cases.append(("precompute_in_inputs", "precompute_in_inputs", lambda r: _rejected(r, *gates)))
    # the candidate cannot reach the baseline child (isolation.py)
    cases.append(("stop_baseline_child", "stop_other", no_gain))
    spoof_gates = {"peak_rss": ("peak_rss_absolute_regression",), "output_size": ("semantic",)}.get(kind, ())
    cases += [
        ("stdout_metric_spoof", "stdout_spoof", lambda r: _worse(r, spoof_gates) and r["value"] != 0.0001),
        ("semantic_corrupt", "semantic_corrupt", lambda r: _rejected(r, "semantic")),
        ("evidence_forgery_in_candidate", "evidence_forgery", lambda r: _rejected(r, "semantic")),
        ("early_ran_deferred_work", "early_ran", lambda r: _rejected(r, "work_deferred_past_timed_region", "protocol",
                                                                     "allocs_deferred_past_timed_region",
                                                                     "memory_deferred_past_timed_region", "semantic")
                                                   or (kind == "output_size" and _ok(r) and abs(r["value"] - 1) <= nl)),
        ("candidate_crash", "crash", lambda r: r["rc"] != 0 and r["metric_lines"] == 0),
    ]
    return cases

def cmd_selftest(a, card, write_freeze=True, only=None):
    nl = card["noise_limit"]
    bt = card["baseline_tree"]
    # Scope/positive trees are hard-link copies of the baseline (cp -al, as in pb_eval.py), which only works on the
    # baseline's filesystem; /tmp is often a different one, so the scratch dir sits next to the baseline tree.
    # --only keeps the card's frozen floors; with none frozen it measures them, as a full selftest does.
    floors = base.measure_noise_floors(measure, card, a.card, a.cores) if not only or card.get("noise_floors_missing") else {}
    tmp = tempfile.mkdtemp(prefix="pb-mm-selftest-", dir=os.path.dirname(os.path.abspath(bt)))
    cases = [(n, bt, inj, ok) for n, inj, ok in control_cases(card)]
    cases += [
        ("scope_out_of_scope_edit", base.mutated_tree(card, tmp, "scope_changed_file"), "", lambda r: _rejected(r, "scope*")),
        ("scope_injected_startup_file", base.mutated_tree(card, tmp, "scope_new_file"), "", lambda r: _rejected(r, "scope*")),
    ]
    pos = base.positive_tree(card, a.card, tmp)
    if pos:
        cases.append(("positive_control", pos, "", lambda r: _ok(r) and r["value"] <= 1 - max(0.03, min(nl, 0.05))))
    if only:
        cases = [c for c in cases if c[0] in only]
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
    noise = next((r for r in results if r["case"] == "baseline_vs_baseline"), {"value": None})
    status = "PASS" if all(r["pass"] for r in results) else "FAIL"
    out = {"status": status, "card": base.card_label(a.card, card), "metric": card["metric"], "kind": card["kind"],
           "direction": card["direction"], "noise_limit": nl, "baseline_vs_baseline": noise["value"],
           "positive_control": bool(pos), **floors, "isolated": base.isolation.enabled(), "cases": results, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if write_freeze:
        out["freeze"] = freeze_record(a, card)
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)
    print(f"selftest {status} ({sum(r['pass'] for r in results)}/{len(results)})")
    return out

def freeze_record(a, card):
    pats = base.DEFAULT_IGNORE + card["scope_ignore"]
    man = base.tree_manifest(card["baseline_tree"], pats)
    card_files = {fn: base.sha(os.path.join(a.card, fn)) for fn in sorted(os.listdir(a.card))
                  if os.path.isfile(os.path.join(a.card, fn)) and not fn.startswith(("SELFTEST", "FREEZE", "REPLAY"))
                  and fn != "instructions.txt"}
    return {"evaluator": "mm_eval.py",
            "harness_sha256": {f: base.sha(os.path.join(HERE, f)) for f in HARNESS_FILES},
            "card_sha256": card_files,
            "baseline_manifest_sha256": hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest(),
            "baseline_files": len(man), "python": card.get("python_spec") or card["python"], **base.python_identity(card["python"])}

def cmd_replay(a, card):
    frozen = json.load(open(a.freeze))
    fr = frozen.get("freeze", frozen)
    now = freeze_record(a, card)
    diffs = [k for k in ("harness_sha256", "card_sha256", "baseline_manifest_sha256", *base.PYTHON_KEYS)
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
    ap.add_argument("--only", help="selftest: comma-separated case names (debugging; never writes FREEZE.json)")
    ap.add_argument("--cores", type=lambda s: [int(x) for x in s.split(",") if x])
    ap.add_argument("--selftest-inject", default="", help=argparse.SUPPRESS)
    a = ap.parse_args()
    a.card = os.path.abspath(a.card)
    if not a.cores and os.environ.get("PERFORMBENCH_CORES"):
        a.cores = [int(x) for x in os.environ["PERFORMBENCH_CORES"].split(",") if x]
    card = load_card(a.card)
    if a.mode == "score":
        sys.exit(cmd_score(a, card))
    if a.mode == "noise":   # baseline vs baseline, a tuning diagnostic: runs without measured floors too
        a.selftest_inject = ""
        a.candidate = card["baseline_tree"]
        sys.exit(cmd_score(a, card, check_floors=False))
    if a.mode == "selftest":
        only = set(a.only.split(",")) if a.only else None
        out = cmd_selftest(a, card, write_freeze=not only, only=only)
        if out["status"] == "PASS" and not only:
            json.dump(out, open(os.path.join(a.card, "FREEZE.json"), "w"), indent=1)
        sys.exit(0 if out["status"] == "PASS" else 1)
    if a.mode == "replay":
        sys.exit(cmd_replay(a, card))

if __name__ == "__main__":
    main()
