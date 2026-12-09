"""PerformBench harness child (runs INSIDE the candidate-controlled process).

Nothing this process says about itself is trusted by the parent. It only:
  * imports the workload (card dir) with the candidate tree first on sys.path,
  * builds inputs for the seed the parent sends, runs the workload when told GO,
  * signals RAN on the control pipe, then sends DONE with the outputs on the same pipe.
The parent owns the clock, reads kernel CPU/RSS accounting, compares outputs with an
independent oracle process and decides the score. Child stdout/stderr never reach Weco.

Protocol (newline-delimited, control fds given by --rfd/--wfd):
  child->parent READY <json>          after import + workload.setup()
  parent->child SEED <seed> <reps> <out_path>   (out_path is unused: outputs go over the pipe)
  child->parent LOADED
  parent->child GO
  child->parent RAN                   timed region ends when the parent reads this
  child->parent DONE <json>           normalized outputs, one line. Never a file: a thread in another child
                                      could watch the scratch folder and read an answer as it is written.
  parent->child EXIT
"""
import argparse, importlib, json, os, sys

# Imported before the tree is on sys.path and before any workload or target code runs (see input_guard.py).
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from input_guard import Guard  # noqa: E402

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
        while data:                          # a DONE line can exceed the pipe buffer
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
    # Keep our own reference before anything runs target code (setup may warm it up): target code that later
    # rewrites sys.modules['workload'] cannot swap it.
    make_inputs = workload.make_inputs
    guard = Guard(workload)     # snapshot before setup() runs target code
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
        import negatives
        run, normalize, send = negatives.apply(a.inject, workload, run, normalize, send, state)
        make_inputs = state.get("make_inputs", make_inputs)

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
        if not cmd.startswith("SEED "):
            sys.exit(4)
        _, seed, reps, out_path = cmd.split(" ", 3)
        inputs = guard.build(make_inputs, [int(seed) * 1000003 + i for i in range(int(reps))])
        send("LOADED")
        if recv() != "GO":
            sys.exit(5)
        outs = [run(x) for x in inputs]
        send("RAN")
        payload = [normalize(o) for o in outs]
        send("DONE " + json.dumps(payload, default=repr))   # json escapes newlines, so this stays one line
    os._exit(0)

if __name__ == "__main__":
    main()
