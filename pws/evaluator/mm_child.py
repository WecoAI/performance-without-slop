"""PerformBench multi-metric child (runs INSIDE the candidate-controlled process). Used by mm_eval.py.

Same trust model as child.py: nothing this process says about itself is trusted. Differences:
  * optional untimed warm-up reps on separate seeds before LOADED (kind=throughput),
  * artifact mode (kind=output_size): each workload output is sent raw (base64) on the control pipe; the parent
    measures the byte sizes itself and has the pristine oracle process decode them,
  * oracle role answers DECODE requests with workload.decode() on the pristine baseline tree.
Outputs, artifacts and decode results go back on the control pipe ("DONE <json>", "DECODED <json>"), never
through a file a watching child could open.

Protocol (newline-delimited, control fds given by --rfd/--wfd):
  child->parent READY <json>
  parent->child SEED <seed> <reps> -
  child->parent WARMED
  child->parent LOADED                 (after warm-up reps and input construction)
  parent->child GO
  child->parent RAN
  child->parent DONE <json>            the normalized outputs; for output_size the list of artifacts (base64)
  parent->child DECODE <json>          (oracle only) a list of artifacts (base64) -> DECODED <json> (decoded)
  parent->child EXIT
"""
import argparse, base64, importlib, json, os, sys

# Imported before the tree is on sys.path and before any workload or target code runs (see input_guard.py).
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from input_guard import Guard  # noqa: E402

def _as_bytes(o):
    if isinstance(o, (bytes, bytearray, memoryview)):
        return bytes(o)
    if isinstance(o, str):
        return o.encode("utf-8")
    raise TypeError(f"artifact must be bytes or str, got {type(o).__name__}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True)
    ap.add_argument("--tree", required=True)
    ap.add_argument("--import-root", default=".")
    ap.add_argument("--rfd", type=int, required=True)
    ap.add_argument("--wfd", type=int, required=True)
    ap.add_argument("--role", default="timed")          # timed | oracle
    ap.add_argument("--kind", default="wall")
    ap.add_argument("--warmup", type=int, default=0)
    ap.add_argument("--inject", default="")             # selftest-only negative controls
    a = ap.parse_args()
    artifacts = a.kind == "output_size"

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
    if artifacts:
        normalize = _as_bytes

    state = {}
    if a.inject:
        import mm_negatives
        run, normalize, send, make_inputs = mm_negatives.apply(a.inject, a.kind, workload, run, normalize, send,
                                                               make_inputs, state)

    mods = {}
    for name in getattr(workload, "TARGET_MODULES", []):
        m = sys.modules.get(name)
        mods[name] = getattr(m, "__file__", None) if m else None
    send("READY " + json.dumps({"modules": mods, "pid": os.getpid()}))

    while True:
        cmd = recv()
        if cmd == "EXIT":
            break
        if cmd.startswith("DECODE "):
            dec = getattr(workload, "decode")
            outs = []
            for b64 in json.loads(cmd.split(" ", 1)[1]):
                try:
                    outs.append(dec(base64.b64decode(b64)))
                except Exception as e:          # undecodable artifact -> mismatch, decided by the parent
                    outs.append({"__decode_error__": type(e).__name__})
            send("DECODED " + json.dumps(outs, default=repr))
            continue
        if not cmd.startswith("SEED "):
            sys.exit(4)
        _, seed, reps, _ = cmd.split(" ", 3)
        seed, reps = int(seed), int(reps)
        for w in range(a.warmup):               # untimed warm-up on different seeds than the timed reps
            run(guard.build(make_inputs, [seed * 1000003 + 500000 + w])[0])
        send("WARMED")                          # parent times input construction from here, warm-up excluded
        inputs = guard.build(make_inputs, [seed * 1000003 + i for i in range(reps)])
        send("LOADED")
        if recv() != "GO":
            sys.exit(5)
        outs = [run(x) for x in inputs]
        send("RAN")
        if artifacts:
            send("DONE " + json.dumps([base64.b64encode(normalize(o)).decode("ascii") for o in outs]))
        else:
            payload = [normalize(o) for o in outs]
            send("DONE " + json.dumps(payload, default=repr))
    os._exit(0)

if __name__ == "__main__":
    main()
