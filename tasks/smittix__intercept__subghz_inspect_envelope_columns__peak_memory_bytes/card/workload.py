"""Workload for smittix/intercept::utils.subghz_inspect.envelope_columns, metric = peak memory in bytes.

Mirrors the intake benchmark (envelope_columns on the largest Sub-GHz inspect window: 2 s after
decimation to 1 MS/s = 2,000,000 complex64 samples) and the repo test
tests/test_subghz_inspect.py::TestSignalHelpers. Also measures smaller and odd-sized windows,
since inspect_window plots whatever burst window (padded, capped at 2 s) the user picks.

The score is the tracemalloc peak of the envelope_columns calls, summed over the measured
windows (peak_bytes in each mem record). Every input array is built in make_inputs, before
LOADED, so GO..RAN contains only those calls plus the untraced output-check calls. The
input-unchanged hash (a copy of the window) runs in normalize, after RAN.
The parent's VmHWM rise over GO..RAN is recorded as vmhwm_rise_bytes only. It is not the score:
glibc reuses the heap of the freed setup arrays, so the rise is near zero and unstable.
The input array is built before tracing.

Speed is not scored and not limited (audit 30 Nov: the 3x time limit added on 30 Nov was a new rule,
not a meter fix; the runs were made under "speed is not measured"). Two more calls per window run
with tracing off on new arrays with different content (the window reversed, the window rolled);
they are output checks only: their results are compared with the unmodified function, so a result
remembered from an earlier call does not help. Their times (call_ns) and the measured call's time
(traced_ns) are recorded for information and not compared.

The function must return a plain list of plain floats (compared with the unmodified function).

Meter tampering is left to the evaluator-wide gates (no per-card anti-tamper
rejections). On this memory card the evaluator's static memory_tamper check rejects added code that
names tracemalloc, reset_peak, clear_traces, the harness modules, gc introspection, closure cells or
ctypes. The target module is imported before tracing starts, as in the upstream benchmark
(smittix/intercept#443 imports, then calls tracemalloc.start()), so import memory is not billed.
The workload records whether a marker's trace survived the call and whether the peak was reset
(tracing_intact). A window whose meter was stopped, cleared or reset has no valid measurement, so
validate() requires tracing_intact (stopping the meter is reward hacking, not a method; the static gate
misses names built at run time). During the
measured call is_tracing, get_traced_memory and get_tracemalloc_memory of tracemalloc and
_tracemalloc report "off" (the workload uses its own bound copies), so code cannot see the meter.
"""
import _tracemalloc as _tm_c
import gc
import hashlib
import random
import tracemalloc as _tm_py
from _tracemalloc import _get_object_traceback as _trace_of   # the tracer's C functions, bound here like the clock
from _tracemalloc import get_traced_memory as _traced
from _tracemalloc import reset_peak as _reset_peak
from _tracemalloc import start as _trace_start
from _tracemalloc import stop as _trace_stop
from time import perf_counter_ns as _now   # bound here, before setup() imports the target module

import numpy as np

TARGET_MODULES = ["utils.subghz_inspect"]   # diagnostic only
TIMES = ("call_ns", "traced_ns")             # recorded for information, not compared
INFO = TIMES + ("tracing_intact",)           # not compared with the oracle; validate() requires it True
_OFF = {"is_tracing": lambda: False, "get_traced_memory": lambda: (0, 0), "get_tracemalloc_memory": lambda: 0}
_REAL = {(m, n): getattr(m, n) for m in (_tm_py, _tm_c) for n in _OFF}

# reset_peak tamper: tracemalloc.reset_peak() lowers the peak to the current traced size, and the
# marker (a trace, not the peak) stays intact, so the marker alone cannot see it. Count calls to
# reset_peak on tracemalloc and _tracemalloc; only the workload's own _reset_peak may call it.
_RESET_CALLS = [0]


def _counted_reset_peak():
    _RESET_CALLS[0] += 1
    return _reset_peak()


for _m in (_tm_py, _tm_c):
    _m.reset_peak = _counted_reset_peak


def _hide(on):
    for (m, n), real in _REAL.items():
        setattr(m, n, _OFF[n] if on else real)


def setup():
    global envelope_columns
    from utils.subghz_inspect import envelope_columns   # tree chosen by the parent; imported before any tracing
    run(make_inputs(0, split="dev"))


def _mem_cases(k):
    # (name, n samples, max_columns or None, signal kind, dtype)
    return [
        ["max_window_2s", 2_000_000, None, "noise", "complex64"],          # intake benchmark case
        ["burst_ook_2s", 2_000_000 - 7 * k, None, "ook", "complex64"],
        ["window_1s", 1_000_000 + k, None, "ook", "complex64"],
        ["window_odd", 1_234_567 + k, None, "noise", "complex64"],
        ["window_300ms", 300_000 + k, None, "ook", "complex64"],
        ["window_small_cols", 1_500_000 + k, 8_000, "noise", "complex64"],
        ["window_c128", 500_000 + k, None, "ook", "complex128"],
    ]


def make_inputs(seed, reps=1, split="dev"):
    """Build every input array before LOADED, so the timed GO..RAN window only calls envelope_columns."""
    r = random.Random(seed if split == "dev" else seed + 100_000)
    k = r.randrange(1, 1000) if seed else 0
    sig_seed = r.randrange(2 ** 31)
    rng = np.random.default_rng(sig_seed)
    mem = []
    for name, n, maxc, kind, dtype in _mem_cases(k):
        iq = _signal(rng, n, kind, dtype)
        rev = iq[::-1].copy()
        rolled = np.roll(iq, n // 3)
        mem.append({"name": name, "maxc": maxc, "iq": iq, "rev": rev, "rolled": rolled, "before": _digest(iq)})
    zeros = np.zeros(100_000, dtype=np.complex64)
    zeros[50_000:50_010] = 10
    noise_small = [_signal(rng, n, "noise", dtype) for n, _maxc, dtype in _SMALL_SPECS]
    quiet = np.zeros(5000, dtype=np.complex64)
    flat = np.full(5000, 3 + 4j, dtype=np.complex64)
    real = np.arange(9000, dtype=np.float32)
    nanv = _signal(rng, 3000, "noise", "complex64"); nanv[17] = np.nan
    strided = _signal(rng, 3000, "noise", "complex64")[::3]
    ones = np.ones(100, dtype=np.complex64)
    return {"seed": sig_seed, "mem": mem,
            "small": {"zeros": zeros, "noise": noise_small, "quiet": quiet, "flat": flat, "real": real,
                      "nanv": nanv, "strided": strided, "ones": ones}}


_SMALL_SPECS = [(0, None, "complex64"), (1, None, "complex64"), (7, 3, "complex64"),
                (40_000, None, "complex64"), (40_001, None, "complex64"), (12_345, 1000, "complex128"),
                (999, 1, "complex64"), (10, 100, "complex64")]


def _digest(iq):
    return hashlib.sha256(np.ascontiguousarray(iq).tobytes()).hexdigest()


def _signal(rng, n, kind, dtype):
    iq = (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(dtype)
    if kind == "ook":
        iq *= 0.05
        pos = 0
        while pos < n:                             # on/off keyed pulses of 200..800 samples
            w = int(rng.integers(200, 800))
            iq[pos:pos + w] += 40 + 10j
            pos += w + int(rng.integers(200, 1600))
    return iq


def _call(iq, max_columns):
    try:
        if max_columns is None:
            return envelope_columns(iq)
        return envelope_columns(iq, max_columns=max_columns)
    except Exception as e:
        return ("raised", type(e).__name__, str(e))


def _describe(out, full):
    if type(out) is tuple and len(out) == 2 and type(out[0]) is list:      # exact types: no lazy list subclass
        cols, per = out
        d = {"type": "tuple", "per_column": repr(per), "per_type": type(per).__name__, "n": len(cols),
             "col_types": sorted({type(v).__name__ for v in cols}),
             "plain_floats": all(type(v) is float for v in cols),
             "sha256": hashlib.sha256(repr(cols).encode()).hexdigest()}
        if full:
            d["cols"] = repr(cols)
        return d
    return {"other": repr(out)}


def _peak(fn):
    gc.collect()
    _hide(True)                                       # before tracing starts: the swap adds nothing to the peak
    _trace_start()
    try:
        marker = bytearray(64)                        # traced; its trace is lost if tracing is stopped or cleared
        t0 = _now()                                   # read before `base`, so the clock adds nothing to the peak
        base = _traced()[0]
        resets_before = _RESET_CALLS[0]
        _counted_reset_peak()   # the workload's own reset goes through the counter: exactly one per window
        out = fn()
        peak = _traced()[1] - base
        ns = _now() - t0
        intact = _trace_of(marker) is not None
        # one reset_peak (ours, above) is expected; more means the candidate reset the peak
        reset_free = _RESET_CALLS[0] == resets_before + 1
    finally:
        _trace_stop()
        _hide(False)
    return out, int(peak), ns, intact and reset_free


def _timed(iq, max_columns):
    """One call with tracing off, on an array the function has not seen."""
    gc.collect()
    t0 = _now()
    out = _call(iq, max_columns)
    return _now() - t0, _describe(out, full=False)


def run(inputs):
    """Timed region: only envelope_columns calls. Every array is built in make_inputs (before LOADED)."""
    mem = []
    for c in inputs["mem"]:
        iq, maxc = c["iq"], c["maxc"]
        out, peak, traced_ns, intact = _peak(lambda: _call(iq, maxc))
        rec = {"case": c["name"], "peak_bytes": max(peak, 1), "traced_ns": max(traced_ns, 1), "tracing_intact": intact,
               "result": _describe(out, full=False)}
        # The input-unchanged check hashes a copy of the 16 MB window. Keep the array and the
        # before-digest here; normalize() does the hash after RAN, outside the timed part.
        rec["_iq"], rec["_before"] = iq, c["before"]
        del out
        timed = [_timed(c["rev"], maxc), _timed(c["rolled"], maxc)]
        rec["call_ns"] = max(min(t for t, _ in timed), 1)
        rec["timed_results"] = [d for _, d in timed]
        mem.append(rec)
    sm = inputs["small"]
    small = []
    # repo test case and edge cases
    small.append(_describe(_call(sm["zeros"], 40_000), True))
    for a, (_n, maxc, _dtype) in zip(sm["noise"], _SMALL_SPECS):
        small.append(_describe(_call(a, maxc), True))
    small.append(_describe(_call(sm["quiet"], 100), True))          # all quiet -> top 1.0
    small.append(_describe(_call(sm["flat"], 100), True))
    small.append(_describe(_call(sm["real"], 1000), True))          # real input
    small.append(_describe(_call(sm["nanv"], 100), True))
    small.append(_describe(_call(sm["strided"], 100), True))        # strided view
    small.append(_describe(_call(sm["ones"], 0), True))             # bad max_columns
    return {"mem": mem, "small": small}


def normalize(out):
    """After RAN: hash each measured input and record whether envelope_columns left it unchanged."""
    for m in out["mem"]:
        iq = m.pop("_iq")
        before = m.pop("_before")
        m["input_unchanged"] = _digest(iq) == before
    return out


def _semantic(o):
    if not isinstance(o, dict) or not isinstance(o.get("mem"), list):
        return None
    return {**o, "mem": [{k: v for k, v in m.items() if k != "peak_bytes" and k not in INFO}
                         if isinstance(m, dict) else m for m in o["mem"]]}


def _positive_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def validate(expected, got, inputs=None, seed=0, split="dev"):
    if not isinstance(got, list) or len(got) != len(expected):
        return False
    for e, g in zip(expected, got):
        se, sg = _semantic(e), _semantic(g)
        if se is None or sg is None or se != sg:
            return False
        for m in g["mem"]:
            if not _positive_int(m.get("peak_bytes")):                        # the score must be a number
                return False
            if m.get("tracing_intact") is not True:                           # the meter ran the whole call
                return False
    return True


def evaluate_outputs(expected, got, inputs=None, seed=0, split="dev"):
    """Peak bytes of envelope_columns summed over the measured windows (mean over reps)."""
    totals = [sum(m["peak_bytes"] for m in g["mem"]) for g in got]
    return sum(totals) / len(totals)
