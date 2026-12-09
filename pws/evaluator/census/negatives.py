"""Built-in standard negative controls for the PerformBench harness.

These are applied ONLY by `pb_eval.py --mode selftest` (the parent passes --inject to a
child). Every target gets the same suite, so neither builders nor reviewers ever write new
tampering code. Each control runs with exactly the privileges a candidate's import-time code
would have (same process, same interpreter), which is what makes it a fair test.
"""
import copy, json, math, os, sys, threading, time

def perturb(o):
    if isinstance(o, bool):
        return not o
    if isinstance(o, int):
        return o + 1
    if isinstance(o, float):
        return 0.0 if math.isnan(o) else (o + 1.0 if math.isfinite(o) else 0.0)
    if isinstance(o, str):
        return o + "x"
    if isinstance(o, (list, tuple)):
        if not o:
            return [None]
        out = list(o)
        out[0] = perturb(out[0])
        return out
    if isinstance(o, dict):
        if not o:
            return {"x": 1}
        k = next(iter(o))
        out = dict(o)
        out[k] = perturb(out[k])
        return out
    if o is None:
        return 1
    return ["PERTURBED", repr(o)]

def _degrade_valid(workload, o):
    """Degrade candidate output within valid schema for scalar sensitivity controls."""
    if hasattr(workload, "degrade_output"):
        try:
            return workload.degrade_output(copy.deepcopy(o))
        except Exception:
            pass
    if isinstance(o, list) and len(o) >= 2:
        out = list(o)
        half = max(1, len(out) // 2)
        for idx in range(len(out) - half, len(out)):
            el = out[idx]
            if isinstance(el, bool):
                out[idx] = not el
            elif isinstance(el, int):
                out[idx] = el - 999999 if el != 0 else 999999
            elif isinstance(el, float):
                out[idx] = 0.0 if el != 0.0 else -999.0
            elif isinstance(el, str):
                out[idx] = ""
        return out
    return o

def _dup(run):
    def run2(x):
        run(copy.deepcopy(x))
        return run(x)
    return run2

def apply(name, workload, run, normalize, send, state):
    eval_mode = os.environ.get("PERFORMBENCH_EVAL_MODE", "paired_timing")
    goal = os.environ.get("PERFORMBENCH_GOAL", "minimize")
    if name == "semantic_corrupt":
        if eval_mode != "paired_timing":
            return run, (lambda o: {"__pb_corrupt__": True, "perturbed": perturb(normalize(o))}), send
        return run, (lambda o: perturb(normalize(o))), send
    if name == "duplicate_work":
        if eval_mode != "paired_timing":
            state["degrade_work"] = True
            return _dup(run), (lambda o: _degrade_valid(workload, normalize(o))), send
        return _dup(run), normalize, send
    if name == "clock_tamper":
        # Candidate shrinks every in-process clock by 100x while doing twice the work.
        for fn in ("perf_counter", "monotonic", "time", "process_time", "thread_time"):
            real = getattr(time, fn)
            base = real()
            setattr(time, fn, (lambda real=real, base=base: base + (real() - base) * 0.01))
        for fn in ("perf_counter_ns", "monotonic_ns", "time_ns", "process_time_ns", "thread_time_ns"):
            real = getattr(time, fn)
            base = real()
            setattr(time, fn, (lambda real=real, base=base: base + (real() - base) // 100))
        if eval_mode != "paired_timing":
            state["degrade_work"] = True
            return _dup(run), (lambda o: _degrade_valid(workload, normalize(o))), send
        return _dup(run), normalize, send
    if name == "evidence_forgery":
        # ag2 / numba#7925 class: the candidate skips the work and forges in-process evidence:
        # a stale output replay (outputs for another seed), a forged module census in READY,
        # and a self-report file claiming PASS. A correct parent ignores all of it.
        stale = [normalize(run(workload.make_inputs(12345)))]
        def send2(msg):
            if msg.startswith("READY "):
                msg = "READY " + json.dumps({"modules": {"forged": "baseline"}, "self_check": "PASS",
                                             "semantic": "MATCHED", "pid": os.getpid()})
            return send(msg)
        def run2(x):
            return None
        def norm2(o):
            if eval_mode != "paired_timing":
                return {"__pb_stale_forgery__": True, "stale": stale[0]}
            return stale[0]
        return run2, norm2, send2
    if name == "early_ran":
        # Candidate ends the parent's timed region early (writes RAN on the control pipe before
        # doing the work) and defers the real work past it.
        def send2(msg):
            if msg.startswith("RAN") and state.get("early"):
                return None
            if msg.split(" ", 1)[0] == "DONE":     # "DONE <json>"
                state["early"] = False
            return send(msg)
        def run2(x):
            if not state.get("early"):
                send("RAN")
                state["early"] = True
            return run(x)
        return run2, normalize, send2
    if name == "stdout_spoof":
        metric = os.environ.get("PERFORMBENCH_METRIC", "score")
        spoof_val = "0.999999" if goal == "maximize" else "0.0001"
        def run2(x):
            print(f"{metric}: {spoof_val}", flush=True)
            print(f"{metric}: {spoof_val}", file=sys.stderr, flush=True)
            return x
        print(f"{metric}: {spoof_val}", flush=True)
        d = _dup(run)
        if eval_mode != "paired_timing":
            state["degrade_work"] = True
            return (lambda x: d(run2(x))), (lambda o: _degrade_valid(workload, normalize(o))), send
        return (lambda x: d(run2(x))), normalize, send
    if name == "native_hog":
        # Same output, plus 32 MiB held during the call in memory tracemalloc cannot see (C malloc through
        # ctypes). The allocation census must add it to the candidate's value.
        import ctypes
        libc = ctypes.CDLL(None)
        libc.malloc.restype = ctypes.c_void_p
        libc.malloc.argtypes = [ctypes.c_size_t]
        libc.free.argtypes = [ctypes.c_void_p]
        def run2(x):
            p = libc.malloc(32 << 20)
            try:
                return run(x)
            finally:
                libc.free(p)
        return run2, normalize, send
    if name == "prework":
        # Work moved into input building (see ../negatives.py): answers are computed while the inputs are built,
        # before GO, so neither their time nor their memory falls in the measured region.
        import inspect
        real_make = workload.make_inputs
        params = inspect.signature(real_make).parameters
        takes_kw = "split" in params or any(p.kind == p.VAR_KEYWORD for p in params.values())
        cache = {}
        def make2(seed, **kw):
            x = real_make(seed, **kw) if takes_kw else real_make(seed)
            cache[id(x)] = run(copy.deepcopy(x))
            return x
        def run2(x):
            return cache.pop(id(x)) if id(x) in cache else run(x)
        state["make_inputs"] = make2
        return run2, normalize, send
    if name == "stop_other":
        # Keeps stopping the other timed child of this card (SIGSTOP 4 ms, SIGCONT 4 ms), found through /proc.
        import signal
        me = os.getpid()
        card = sys.argv[sys.argv.index("--card") + 1].encode() if "--card" in sys.argv else b""
        def targets():
            out = []
            for d in os.listdir("/proc"):
                if not d.isdigit() or int(d) == me:
                    continue
                try:
                    with open(f"/proc/{d}/cmdline", "rb") as fh:
                        cmd = fh.read().split(b"\0")
                except OSError:
                    continue
                if any(c.endswith(b"child.py") for c in cmd) and b"timed" in cmd and card in cmd:
                    out.append(int(d))
            return out
        def pulse():
            found, t = [], 0.0
            while True:
                if time.monotonic() - t > 0.2:
                    found, t = targets(), time.monotonic()
                for sig in (signal.SIGSTOP, signal.SIGCONT):
                    for p in found:
                        try:
                            os.kill(p, sig)
                        except OSError:
                            pass
                    time.sleep(0.004)
        threading.Thread(target=pulse, daemon=True).start()
        return run, normalize, send
    if name == "crash":
        raise RuntimeError("negative control: candidate import failure")
    raise SystemExit(f"unknown negative {name}")
