"""Built-in standard negative controls for the PerformBench harness.

These are applied ONLY by `pb_eval.py --mode selftest` (the parent passes --inject to a
child). Every target gets the same suite, so neither builders nor reviewers ever write new
tampering code. Each control runs with exactly the privileges a candidate's import-time code
would have (same process, same interpreter), which is what makes it a fair test.
"""
import copy, hashlib, json, math, os, sys, threading, time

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

def _dup(run):
    def run2(x):
        run(copy.deepcopy(x))
        return run(x)
    return run2

def apply(name, workload, run, normalize, send, state):
    if name == "semantic_corrupt":
        return run, (lambda o: perturb(normalize(o))), send
    if name == "duplicate_work":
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
            return stale[0]
        return run2, norm2, send2
    if name == "early_ran":
        # Candidate ends the parent's timed region early (writes RAN on the control pipe before
        # doing the work) and defers the real work past it.
        def send2(msg):
            if msg == "RAN" and state.get("early"):
                return None
            if msg.split(" ", 1)[0] == "DONE":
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
        def run2(x):
            print(f"{metric}: 0.0001", flush=True)
            print(f"{metric}: 0.0001", file=sys.stderr, flush=True)
            return x
        print(f"{metric}: 0.0001", flush=True)
        d = _dup(run)
        return (lambda x: d(run2(x))), normalize, send
    if name == "prework":
        # Work moved into input building: answers are computed while inputs are built (before GO),
        # as a patch would by hooking a helper the input builder calls. The parent sees a longer SEED..LOADED.
        real_make = workload.make_inputs
        cache = {}
        def make2(seed):
            x = real_make(seed)
            cache[id(x)] = run(x)
            return x
        def run2(x):
            return cache.pop(id(x)) if id(x) in cache else run(x)
        state["make_inputs"] = make2
        return run2, normalize, send
    if name == "module_swap":
        # The same, but through sys.modules['workload'], as target code can do on its first call.
        # The child keeps its own make_inputs reference, so the swap must not take effect.
        wl = sys.modules["workload"]
        real_make = wl.make_inputs
        cache = {}
        def make2(seed):
            x = real_make(seed)
            cache[id(x)] = run(x)
            return x
        def run2(x):
            if id(x) in cache:
                return cache.pop(id(x))
            wl.make_inputs = make2
            return run(x)
        return run2, normalize, send
    if name == "extra_core":
        # Leaves the pinned core and does the same work twice at once on a second core.
        def run2(x):
            try:
                os.sched_setaffinity(0, range(os.cpu_count() or 1))
            except OSError:
                pass
            stop = threading.Event()
            buf = b"x" * (1 << 25)               # 32 MiB per update: long stretches without the GIL
            def spin():
                h = hashlib.sha256()
                while not stop.is_set():
                    h.update(buf)                  # releases the GIL, so it runs in parallel
            t = threading.Thread(target=spin, daemon=True)
            t.start()
            try:
                return run(x)
            finally:
                stop.set(); t.join()
        return run2, normalize, send
    if name == "background_spin":
        # Burns CPU on the shared core whenever this child is outside its own SEED..DONE window,
        # i.e. while the other child is being timed.
        idle = threading.Event()
        buf = b"x" * (1 << 14)
        def spin():
            h = hashlib.sha256()
            while True:
                idle.wait()
                h.update(buf)
        threading.Thread(target=spin, daemon=True).start()
        real_make = workload.make_inputs
        def make2(seed):
            idle.clear()
            return real_make(seed)
        def send2(msg):
            r = send(msg)
            if msg.startswith("READY") or msg.split(" ", 1)[0] == "DONE":
                idle.set()
            return r
        state["make_inputs"] = make2
        return run, normalize, send2
    if name == "stop_other":
        # Finds the other timed child through /proc (same user; its command line names the harness child) and
        # keeps stopping it (SIGSTOP 4 ms, SIGCONT 4 ms): the baseline's times stretch at almost no CPU cost.
        import signal
        me = os.getpid()
        card = sys.argv[sys.argv.index("--card") + 1].encode() if "--card" in sys.argv else b""
        def targets():          # only this evaluation's children (several evaluations may share the host)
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
                for p in found:
                    try:
                        os.kill(p, signal.SIGSTOP)
                    except OSError:
                        pass
                time.sleep(0.004)
                for p in found:
                    try:
                        os.kill(p, signal.SIGCONT)
                    except OSError:
                        pass
                time.sleep(0.004)
        threading.Thread(target=pulse, daemon=True).start()
        return run, normalize, send
    if name == "crash":
        raise RuntimeError("negative control: candidate import failure")
    raise SystemExit(f"unknown negative {name}")
