#!/usr/bin/python3 -I
"""measure, submit and watch for the agent of a Harbor trial (standard library only).

The exporter installs this file in the agent's container as the commands `measure`, `submit` and `watch` (one file
under three names). Each sends one request to the task's measuring service (sidecar.py) over the Unix socket the two
containers share, and prints the answer. measure sends the content of the task's target files as they are in /app;
the service does the rest. The evaluator and the workload are not in this container.

    measure            judge the target files as they are now; prints a snapshot number and the result
    submit N           make snapshot N the answer
    watch              time used and left

The same file is the service's own `finish` command, which Harbor runs there when the agent has finished.
"""
import http.client
import json
import os
import socket
import sys

SOCKET = "/run/pws/tools.sock"
TREE = "/app"
TOOLS = ("measure", "submit", "watch", "finish")


class Connection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(SOCKET)


def ask(path, body=None):
    conn = Connection("localhost")     # no timeout: one measurement can take many minutes
    conn.request("POST", path, json.dumps(body or {}), {"content-type": "application/json"})
    return conn.getresponse().read().decode()


def read_target(rel):
    """A target file's content, None when there is no such file, or False when the path is a symlink, goes through
    one or is not a regular file (the service then refuses the snapshot, as the default harness does)."""
    path = os.path.join(TREE, rel)
    if not os.path.lexists(path):
        return None
    if os.path.realpath(path) != path or not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def main():
    tool = os.path.basename(sys.argv[0])
    if tool not in TOOLS or len(sys.argv) != (2 if tool == "submit" else 1):
        sys.exit("usage: measure | submit SNAPSHOT_NUMBER | watch")
    body = {}
    if tool == "measure":
        body = {"files": {rel: read_target(rel) for rel in json.loads(ask("/targets"))}}
    elif tool == "submit":
        body = {"snapshot": sys.argv[1]}
    print(ask("/" + tool, body))


if __name__ == "__main__":
    try:
        main()
    except OSError as e:
        sys.exit(f"tool error: the measuring service did not answer ({e})")
