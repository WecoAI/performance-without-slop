"""PerformBench harness child (runs INSIDE the candidate-controlled process).

Nothing this process says about itself is trusted by the parent. It only:
  * imports the workload (card dir) with the candidate tree first on sys.path,
  * builds inputs for the seed the parent sends, runs the workload when told GO,
  * signals RAN on the control pipe, then sends its normalized outputs on the same pipe ("DONE <json>").
Outputs never touch the disk: a file in the shared scratch folder could be watched (inotify) and opened by another
child before the parent deletes it. Pipes are private (ptrace_scope=1 on the hosts).
The parent owns the clock, reads kernel CPU/RSS accounting, compares/grades outputs with an
independent oracle process and decides the score. Child stdout/stderr never reach Weco.

Protocol (newline-delimited, control fds given by --rfd/--wfd):
  child->parent READY <json>          after import + workload.setup()
  parent->child SEED <seed> <reps>
  child->parent LOADED
  parent->child GO
  child->parent RAN [<peak_alloc_bytes>]   timed region ends when the parent reads this
  parent->child ACK                   census run only (PERFORMBENCH_CENSUS_PARK=1): the child waits here, before it
                                      normalizes and sends the outputs, while the parent reads the census counters
  child->parent DONE <json>           the normalized outputs (json.dumps, default separators, one line)
  parent->child GRADE <seed> <reps> <degrade 0|1> <json [expected, got]>   (oracle only)
  child->parent GRADED <json>         (oracle only) the grade result
  parent->child EXIT
"""
import argparse, importlib, inspect, json, os, sys, tracemalloc

# Imported before the tree is on sys.path and before any workload or target code runs (see ../input_guard.py).
# The child runs with -I, so its own folder is not on sys.path: name the harness folder directly.
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))   # Harbor export: shared modules sit here
from input_guard import Guard  # noqa: E402


def _call_with_supported_kwargs(fn, *pos, **kw):
    try:
        sig = inspect.signature(fn)
        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return fn(*pos, **kw)
        filtered = {k: v for k, v in kw.items() if k in params}
        return fn(*pos, **filtered)
    except (ValueError, TypeError):
        return fn(*pos)


def _call_make_inputs(fn, seed_val, split):
    try:
        sig = inspect.signature(fn)
        if "split" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            return fn(seed_val, split=split)
    except (ValueError, TypeError):
        pass
    return fn(seed_val)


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


def _oracle_grade(workload, seed_int, reps_int, split, expected, got, degrade=False):

    if not isinstance(got, list) or not isinstance(expected, list) or len(got) != len(expected):
        return {"ok": False, "gate": "semantic", "detail": "candidate output batch structure mismatch"}

    if _has_corrupt_marker(got):
        return {"ok": False, "gate": "semantic", "detail": "candidate output failed integrity check"}

    inputs = [_call_make_inputs(workload.make_inputs, seed_int * 1000003 + i, split) for i in range(reps_int)]

    if hasattr(workload, "validate"):
        try:
            valid = _call_with_supported_kwargs(
                workload.validate, expected, got, inputs=inputs, seed=seed_int, split=split
            )
            if valid is False:
                return {"ok": False, "gate": "semantic", "detail": "workload.validate returned False"}
        except Exception as e:
            return {"ok": False, "gate": "semantic", "detail": f"workload.validate failed: {e}"}

    scorer = (
        getattr(workload, "evaluate_outputs", None)
        or getattr(workload, "score_outputs", None)
        or getattr(workload, "grade", None)
    )
    if scorer is None:
        return {"ok": False, "gate": "config", "detail": "workload missing evaluate_outputs/score_outputs/grade"}

    try:
        val = float(
            _call_with_supported_kwargs(
                scorer, expected, got, inputs=inputs, seed=seed_int, split=split
            )
        )
        base_val = float(
            _call_with_supported_kwargs(
                scorer, expected, expected, inputs=inputs, seed=seed_int, split=split
            )
        )
    except Exception as e:
        return {"ok": False, "gate": "semantic", "detail": f"scorer error: {e}"}

    if degrade:                                        # selftest negative control only (set by the parent)
        goal = os.environ.get("PERFORMBENCH_GOAL", "minimize")
        if goal == "maximize":
            val = min(val, base_val * 0.70 - 0.15)
        else:
            val = max(val, base_val * 1.40 + 0.25)

    return {"ok": True, "value": val, "base_ref": base_val}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True)
    ap.add_argument("--tree", required=True)
    ap.add_argument("--import-root", default=".")
    ap.add_argument("--rfd", type=int, required=True)
    ap.add_argument("--wfd", type=int, required=True)
    ap.add_argument("--role", default="timed")          # timed | oracle
    ap.add_argument("--inject", default="")             # selftest-only negative controls
    a = ap.parse_args()

    rf = os.fdopen(a.rfd, "r", buffering=1)
    wfd = a.wfd
    def send(msg):
        data = memoryview((msg + "\n").encode())
        while data:
            data = data[os.write(wfd, data):]
    def recv():
        line = rf.readline()
        if not line:
            sys.exit(3)
        return line.rstrip("\n")

    tree = os.path.abspath(a.tree)
    sys.path.insert(0, os.path.join(tree, a.import_root))
    sys.path.insert(1, os.path.abspath(a.card))
    os.environ["PERFORMBENCH_TREE"] = tree
    split = os.environ.get("PERFORMBENCH_SPLIT", "dev")
    use_tracemalloc = os.environ.get("PERFORMBENCH_TRACEMALLOC") == "1"
    census_park = os.environ.get("PERFORMBENCH_CENSUS_PARK") == "1"   # read once, before any candidate code runs
    park_at_ran = os.environ.get("PERFORMBENCH_PARK_AT_RAN") == "1"   # peak_memory_bytes: wait for ACK after RAN

    workload = importlib.import_module("workload")
    make_inputs = workload.make_inputs     # pinned before setup() runs target code: a later swap does not take effect
    guard = Guard(workload)               # snapshot before setup() runs target code
    if hasattr(workload, "setup"):
        workload.setup()
    guard.after_setup()
    guard.restore()     # undo what target code changed in the workload module during setup's warm-up

    run = workload.run
    if a.role == "oracle" and hasattr(workload, "oracle"):
        run = workload.oracle
    normalize = getattr(workload, "normalize", lambda x: x)

    state = {}
    if a.inject:
        # Load this folder's negatives.py by path: ../ is on sys.path (input_guard), and its negatives.py
        # (the wall evaluator's) would win a plain import.
        from importlib.util import module_from_spec, spec_from_file_location   # a plain import would make importlib local
        spec = spec_from_file_location(
            "pb_census_negatives", os.path.join(os.path.dirname(os.path.abspath(__file__)), "negatives.py"))
        negatives = module_from_spec(spec)
        spec.loader.exec_module(negatives)
        run, normalize, send = negatives.apply(a.inject, workload, run, normalize, send, state)
        make_inputs = state.get("make_inputs", make_inputs)
    def build(seed, reps):
        return guard.build(lambda s: _call_make_inputs(make_inputs, s, split), [seed * 1000003 + i for i in range(reps)])

    # Report which target modules were imported from where (diagnostic only; never trusted).
    mods = {}
    for name in getattr(workload, "TARGET_MODULES", []):
        m = sys.modules.get(name)
        mods[name] = getattr(m, "__file__", None) if m else None
    send("READY " + json.dumps({"modules": mods, "pid": os.getpid()}))

    while True:
        cmd = recv()
        if cmd == "EXIT":
            break
        if a.role == "oracle" and cmd.startswith("GRADE "):
            _, seed, reps, degrade, data = cmd.split(" ", 4)
            try:
                expected, got = json.loads(data)
                res = _oracle_grade(workload, int(seed), int(reps), split, expected, got, degrade == "1")
            except ValueError as e:
                res = {"ok": False, "gate": "output_missing", "detail": str(e)}
            send("GRADED " + json.dumps(res, default=repr))
            continue
        if not cmd.startswith("SEED "):
            sys.exit(4)
        _, seed, reps = cmd.split(" ")[:3]
        if census_park:
            # Census run only: run the same inputs once before the counted run, on their own copy (a run may write
            # into its inputs). A library's one-time memory (for example the 32 MiB buffer of the first large BLAS
            # call) is then allocated before the parent arms the census, for baseline and candidate alike.
            warm = build(int(seed), int(reps))
            for x in warm:
                run(x)
            del warm
        inputs = build(int(seed), int(reps))
        send("LOADED")
        if recv() != "GO":
            sys.exit(5)
        if use_tracemalloc:
            tracemalloc.start()
            tracemalloc.reset_peak()
            outs = [run(x) for x in inputs]
            _, peak_alloc = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            if state.get("degrade_work"):
                peak_alloc = int(peak_alloc * 1.50 + 65536)
            send(f"RAN {peak_alloc}")
        else:
            outs = [run(x) for x in inputs]
            send("RAN")
            if (census_park or park_at_ran) and recv() != "ACK":   # parked: nothing below may allocate before the parent has read
                sys.exit(5)
        payload = [normalize(o) for o in outs]
        send("DONE " + json.dumps(payload, default=repr))
    os._exit(0)

if __name__ == "__main__":
    main()
