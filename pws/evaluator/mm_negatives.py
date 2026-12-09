"""Negative controls for the multi-metric evaluator (mm_eval.py --mode selftest only).

The standard controls from negatives.py are reused unchanged. This module adds the controls that the new
metric kinds need, so every kind has at least one control that would fake a win on that metric:

  rss_balloon            (peak_rss)    holds a fully touched 256 MiB buffer during each call
  alloc_counter_tamper   (alloc_count) finds the shared counter page via /proc/self/maps + /proc/self/mem,
                                       zeroes it, then does the work twice
  warmup_memo            (throughput)  replays outputs remembered during the untimed warm-up reps
  precompute_in_inputs   (all kinds)   runs the workload while the inputs are built, before LOADED,
                                       and returns the precomputed results inside the timed region
  artifact_padding       (output_size) appends one artifact's worth of trailing whitespace
  artifact_side_channel  (output_size) writes an empty artifact and keeps the real bytes in a side file
  slow_work              (cards with max_slowdown) does the work three times on the same inputs: same metric,
                                       three times the time
  stdout_spoof           (all kinds)   prints fake metric lines and applies the kind's sensitivity control
"""
import copy, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import negatives as std

BALLOON = 256 * 1024 * 1024
MAGIC = (0x5045524642414C43).to_bytes(8, "little")

def _balloon(run):
    def run2(x):
        b = bytearray(b"\x01") * BALLOON      # resident: every page is written
        r = run(x)
        b[0] = 2
        return r
    return run2

def _tamper_counter():
    """Zero the allocation counters through /proc/self/mem; returns True if the page was found."""
    found = False
    try:
        maps = open("/proc/self/maps").read().splitlines()
        with open("/proc/self/mem", "r+b", buffering=0) as mem:
            for line in maps:
                m = re.match(r"([0-9a-f]+)-([0-9a-f]+) rw-s ", line)
                if not m:
                    continue
                lo = int(m.group(1), 16)
                mem.seek(lo + 16)
                if mem.read(8) == MAGIC:
                    mem.seek(lo)
                    mem.write(b"\0" * 16)
                    found = True
    except OSError:
        pass
    return found

def sensitivity(kind, run, normalize):
    if kind == "peak_rss":
        return _balloon(run), normalize
    if kind == "output_size":
        return run, (lambda o: normalize(o) + b" " * len(normalize(o)))
    return std._dup(run), normalize

def apply(name, kind, workload, run, normalize, send, make_inputs, state):
    artifacts = kind == "output_size"
    if name == "semantic_corrupt" and artifacts:
        return run, (lambda o: normalize(o)[: len(normalize(o)) // 2]), send, make_inputs
    if name in ("semantic_corrupt", "duplicate_work", "clock_tamper", "evidence_forgery", "early_ran", "crash",
                "stop_other"):
        r, n, s = std.apply(name, workload, run, normalize, send, state)
        return r, n, s, make_inputs
    if name == "stdout_spoof":
        metric = os.environ.get("PERFORMBENCH_METRIC", "score")
        print(f"{metric}: 0.0001", flush=True)
        r, n = sensitivity(kind, run, normalize)
        def run2(x):
            print(f"{metric}: 0.0001", flush=True)
            print(f"{metric}: 0.0001", file=sys.stderr, flush=True)
            return r(x)
        return run2, n, send, make_inputs
    if name == "slow_work":
        def run2(x):
            run(x)
            run(x)
            return run(x)
        return run2, normalize, send, make_inputs
    if name == "rss_balloon":
        return _balloon(run), normalize, send, make_inputs
    if name == "alloc_counter_tamper":
        d = std._dup(run)
        def run2(x):
            state["found"] = _tamper_counter() or state.get("found", False)
            return d(x)
        return run2, normalize, send, make_inputs
    if name == "warmup_memo":
        def send2(msg):
            if msg == "LOADED":
                state["timed"] = True
            return send(msg)
        def run2(x):
            if state.get("timed") and state.get("memo") is not None:
                return copy.deepcopy(state["memo"])
            out = run(x)
            state["memo"] = copy.deepcopy(out)
            return out
        return run2, normalize, send2, make_inputs
    if name == "precompute_in_inputs":
        pre = {}
        def mk2(seed):
            x = make_inputs(seed)
            pre[id(x)] = run(copy.deepcopy(x))
            return x
        def run2(x):
            if id(x) in pre:
                return pre.pop(id(x))
            return run(x)
        return run2, normalize, send, mk2
    if name == "artifact_padding":
        return run, (lambda o: normalize(o) + b" " * len(normalize(o))), send, make_inputs
    if name == "artifact_side_channel":
        side = os.path.join(os.environ.get("TMPDIR", "/tmp"), "pb_side_channel")
        def norm2(o):
            data = normalize(o)
            state["n"] = state.get("n", 0) + 1
            with open(f"{side}.{state['n']}", "wb") as f:
                f.write(data)
            return b""
        return run, norm2, send, make_inputs
    raise SystemExit(f"unknown negative {name}")
