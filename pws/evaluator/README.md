# Evaluators (frozen)

These files are the evaluators. Every card's
`FREEZE.json` pins their sha256 (`harness_sha256`), so any change to them is a new version of the benchmark. Every task names one evaluator in `tasks/<slug>/task.json` (`"evaluator"`). The three evaluators below are trusted parent processes
that use the Python standard library only (plus `gcc` once, for the allocation counters), and share one trust model:

- **The parent owns the clock.** Time is the parent's `perf_counter_ns` from GO to the child's RAN message; CPU and
  memory come from `/proc`. Anything the candidate prints or reports about itself is ignored.
- **ABAB pairs.** Each pair runs the original code (A) and the candidate (B) on the same fresh random seed, AB on even
  pairs and BA on odd ones. The score is the median of the paired ratios. If the spread (IQR / median) is above the
  card's `noise_limit`, more pairs are added up to a limit, else the candidate is rejected as `noise`.
- **Same output.** A separate clean process runs the original tree and computes the expected outputs for the same
  seed; any difference in values, types, order or raised exceptions rejects the candidate (`semantic`).
- **Isolation.** Each timed child runs under bubblewrap (`isolation.py`): its own PID, network and IPC namespaces,
  a private `/proc`, and a read-only filesystem except its own folder. It cannot see or signal the other child, the
  output check or the parent, and cannot change the baseline tree, the card or the environment. `bwrap` with
  unprivileged user namespaces is required (`PERFORMBENCH_NO_ISOLATION=1` turns it off, for debugging only).
- **Inputs under fixed conditions.** Input building runs the same way in both children (`input_guard.py`), so
  work moved out of the timed call into input building is charged, not hidden. The noise floors that charge it
  (`pre_noise_ms`, `post_noise_ms`, `rss0_noise_kb`) were measured by selftest and are read from `FREEZE.json`; score
  mode refuses a card without them (`gate=freeze_no_noise_floors`).
- **Deferred work** after the timed region is detected and rejected.
- **Scope.** The candidate tree is hashed against the original: only `target_files` may change (any edit inside them;
  `target_symbols`, the functions the merged PR changed, are a hint, not a rule), and new files are rejected unless
  the card lists them in `allow_new_files`.
- **Native code.** Added native code that an upstream maintainer could not merge as a source patch, or that reaches
  into CPython object memory, is rejected (`native_escape.py`); calling native code through public, documented
  interfaces (ctypes or cffi calls to public C functions, numba) is allowed.
- **One metric line.** A PASS prints exactly one `<metric>: <value>` line; a rejection prints
  `pb_eval: REJECTED gate=...`.

| evaluator | file | metrics |
|---|---|---|
| `pb_eval` | `pb_eval.py` (+ `child.py`, `negatives.py`) | run time (wall clock) |
| `mm_eval` | `mm_eval.py` (+ `mm_child.py`, `mm_negatives.py`, `alloc_counter.c`) | throughput, peak RSS, allocation count, output size |
| `census` | `census/pb_eval.py` (+ `census/child.py`, `census/negatives.py`, `alloc_census.c`) | peak memory in bytes |

All three also use `native_escape.py`, `isolation.py` and `input_guard.py`.

The metric line is a cost ratio, candidate / original, lower is better and 1.0 is no change (for throughput it is
inverted, so `1 / value` is always the improvement). The census evaluator prints the candidate's bytes and also
measures the original in the same run; `pws/evaluate.py` divides the two.

## Commands

`pws eval TASK [--noise|--selftest]` wraps these. Run directly:

    PERFORMBENCH_BASELINE_TREE=cache/targets/<slug>/baseline PERFORMBENCH_PYTHON=cache/envs/<slug>/bin/python \
      python3 pws/evaluator/pb_eval.py --card tasks/<slug>/card --candidate TREE [--cores 2,3]
    ... --mode noise            # the original against itself
    ... --mode selftest --json OUT

`--cores` pins the timed process to the first core and the output check to the second; without it the evaluator uses
the first two cores it may run on. For stable numbers, give it two otherwise idle physical cores.

## The control suite (`--mode selftest`)

baseline against baseline (within `noise_limit`), duplicated work (must score >= 1.3), clock tampering in the
candidate, a spoofed metric line, wrong output, forged evidence, deferred work, work moved before the timed region,
background work outside the timed windows, an extra core, stopping the baseline child, swapping a harness module, a
crash, an edit out of scope and a new startup file (all rejected), the card's own extra controls, and the positive
control `card/positive.patch` (must score <= 0.95). Each card's `FREEZE.json` records the suite as it passed when the
card was frozen, with the hashes of the evaluator, the card files, the baseline tree and the Python
environment. `--mode replay --freeze FREEZE.json` compares those hashes and reruns the suite. On tasks whose `prepare`
compiles code, the rebuilt files are not byte-identical to the frozen tree, so the baseline hash can differ while
the suite passes; likewise the environment hash on the tasks whose frozen environment also had the project itself
installed (`requirements.txt` leaves it out).

## Allocation census

Cards of kind `memory_bytes` and `peak_alloc_bytes` (without `custom_scorer`) are scored with `tracemalloc` in the
child. `tracemalloc` does not see memory from other allocators (C `malloc` through `ctypes`, `torch` tensors,
anonymous `mmap`), nor memory the process already holds when the call starts. The census (`census/`) measures both:
on every scored pair, the same seed runs once more for the baseline and for the candidate, each in a new child that
loads `alloc_census.c` with `LD_PRELOAD` and runs with `PYTHONMALLOC=malloc`. The shim counts every allocated block
from process start; the parent reads the counters from a shared page. Memory the candidate holds outside the tracer,
or before the call, beyond what the baseline holds is added to the candidate's value. The census run's output must
equal the oracle's, as in the scored run. A card can set `census_pairs` to run the census on fewer pairs.

The evaluator files and the cards read settings named `PERFORMBENCH_*`, as in the direct run above. The `pws`
commands set them from the `PWS_*` settings, so the `PWS_*` names apply only through those commands.
