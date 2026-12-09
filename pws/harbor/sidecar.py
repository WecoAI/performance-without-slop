"""The default harness's measure, submit and watch for a Harbor trial.

    python3 -m pws.harbor.sidecar SLUG --socket PATH --answer PATH --max-wall-s N

Runs in the `evaluator` service of an exported task (export.py): a container beside the agent's, built from the same
base commit and task environment, that also holds this package, the task's evaluator and its card. The agent's
container holds none of these and cannot enter this one. The two share one folder with a Unix socket in it; this
container has no network.

The tools are the default harness's own (goal.GoalRun, run without an agent, as goal.score_patch does): the same
measurement, project tests, snapshots, submit rules and answer at a cut. What differs is how they are reached:

  * the agent's commands (tools.py) send the content of the target files with each measure, and this process writes
    them into its own copy of the tree, which measure then reads;
  * the clock starts when this service is ready, which is before the agent starts, and it never pauses: Harbor's
    time limit does not pause either, so this clock always runs out first;
  * there is no money limit, because the model calls are not made here.

When the agent has finished, Harbor runs `finish` in this container (the task's collect hook). It ends the session
and writes the answer (the last accepted submit, or what the default harness's rule for a stopped run puts in its
place) to the answer file, with the run's measures and submits. Harbor copies that file to the verifier
(grade.py), which measures it for the reward. In-run measurements are never the score.
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import socketserver
import threading
from typing import Any, Optional

from .. import goal


class WallClock(goal.Clock):
    """Harbor's time limit does not pause, so neither does this clock."""

    pauses = False

    def pause(self) -> None:
        pass

    def resume(self) -> float:
        return 0.0


def put_files(g: goal.GoalRun, files: Any) -> None:
    """The agent's target files, as tools.py sent them, into this process's copy of the tree: text is the file's
    content, null means no such file. Anything else stands for a path that is not a regular file and becomes a
    symlink, which goal.read_snapshot refuses as it does in the default harness."""
    files = files if isinstance(files, dict) else {}
    for rel in g.targets:
        path, content = os.path.join(g.tree, rel), files.get(rel)
        if os.path.lexists(path):
            os.remove(path)
        if content is None:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if isinstance(content, str):
            with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                f.write(content)
        else:
            os.symlink(os.devnull, path)


def finish(g: goal.GoalRun, answer_path: str) -> str:
    """End the session and write the answer file (read by grade.py: `snapshot` and `targets`)."""
    n = g.answer(g.over() or "ended")
    record = {"snapshot": n, "targets": g.snaps[n]["targets"] if n is not None else None,
              "stopped_by": g.stop_reason, "run_clock_s": round(g.clock.used(), 1), "measures": g.measures,
              "submits": g.submits, "tests_baseline": g.test_base}
    tmp = answer_path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(record, f, indent=1)
    os.replace(tmp, answer_path)
    return f"answer: {'snapshot ' + str(n) if n is not None else 'none'} (session {g.stop_reason})"


def serve(g: goal.GoalRun, socket_path: str, answer_path: str) -> socketserver.BaseServer:
    """The tool endpoint on a Unix socket: POST /measure (with the target files), /submit, /watch, /targets (the
    files measure needs) and /finish."""
    measuring = threading.Lock()   # one measure at a time writes the tree and reads it back

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            except ValueError:
                body = {}
            body = body if isinstance(body, dict) else {}
            status = 200
            try:
                text = self.answer(body)
            except Exception as e:   # reply, so the caller sees the error and not a dropped connection
                status, text = 500, f"tool error: {type(e).__name__}: {e}"
            data = text.encode()
            self.send_response(status)
            self.send_header("content-type", "text/plain; charset=utf-8")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def answer(self, body: dict) -> str:
            if self.path == "/targets":
                return json.dumps(g.targets)
            if self.path == "/finish":
                return finish(g, answer_path)
            g.set_stop(g.over())   # the default harness's session loop does this; here nothing else sees the cut
            if self.path == "/watch":
                return g.tool(self.path, body).split(" Money:")[0]   # a Harbor trial counts no money
            if self.path == "/measure":
                with measuring:
                    put_files(g, body.get("files"))
                    return g.tool(self.path, body)
            return g.tool(self.path, body)

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True

    if os.path.lexists(socket_path):
        os.remove(socket_path)
    server = Server(socket_path, Handler)
    os.chmod(socket_path, 0o666)   # the agent's container connects as its own user
    return server


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--socket", required=True, help="where the agent's commands connect")
    ap.add_argument("--answer", required=True, help="the file `finish` writes for the verifier")
    ap.add_argument("--max-wall-s", type=float, required=True, help="the task's agent time limit")
    a = ap.parse_args(argv)
    g = goal.GoalRun(a.slug, None, "harbor", 0, os.path.dirname(os.path.abspath(a.answer)), max_cost_usd=None,
                     max_wall_s=a.max_wall_s)
    g.clock = WallClock()
    g.setup()   # the project's tests on the original code; a sandbox that cannot run stops here
    server = serve(g, a.socket, a.answer)   # the socket appears when the tools can be used (the service's healthcheck)
    g.clock.start()
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
