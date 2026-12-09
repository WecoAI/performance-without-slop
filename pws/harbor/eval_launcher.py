#!/usr/bin/env python3
"""Start the frozen evaluator as a non-dumpable process (copied into each Harbor task as tests/eval_launcher.py).

grade.py runs this as the unprivileged evaluator user. The evaluator's children (which import the agent's code) run
as the same user; a non-dumpable parent's /proc/<pid>/fd and memory cannot be opened by them, so they cannot write to
the evaluator's stdout, which is where the score comes from. The flag is set here, in the process that then runs the
evaluator in place (runpy, no exec, because exec would reset it).

    python3 -I eval_launcher.py /tests/evaluator/pb_eval.py --card ... --candidate ... --json ...
"""
import ctypes
import runpy
import sys

PR_SET_DUMPABLE = 4

if sys.platform.startswith("linux"):
    if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        sys.exit("eval_launcher: prctl(PR_SET_DUMPABLE, 0) failed")
script, sys.argv = sys.argv[1], sys.argv[1:]
runpy.run_path(script, run_name="__main__")
