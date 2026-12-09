"""The goal-mode agent sandbox: Pi and every command it runs see only what the agent needs.

bubblewrap (bwrap) puts `pi --mode rpc` in its own mount, PID, IPC and UTS namespaces, with no capabilities
(`--cap-drop ALL`, which matters when the harness runs as root: bwrap otherwise keeps all of root's capabilities, and
the agent could remount the read-only paths). As root, the agent also runs as a non-zero uid inside a user namespace
where one can be created:

  * read-only: the system directories (/usr, /bin, /sbin, /lib*, /etc), the Pi runtime (node and the Pi package),
    the task's Python environment with the interpreter it runs on, and the tools extension;
  * read-write: the agent's own working tree, its Pi configuration directory, its Pi session directory, and a
    private HOME, /tmp, /var/tmp and /run;
  * nothing else of the host: no home directories, no other run's files, no evaluator, task card or evaluation
    tree, no results; /proc shows only the sandbox's own processes.

The network namespace is shared, because the agent needs the model endpoint and the harness's tool endpoint on
127.0.0.1 (which refuses requests without the run's token). The environment is an allow-list and is passed as the
process environment, never on the command line. The agent can read its own run's API key (Pi needs it): use a key
scoped to the benchmark.

The project's tests (a card's `test_cmd`) run candidate code too, outside the agent's sandbox, so they get a
smaller one of their own (`tests`): no network, an environment of five variables, and only the system directories,
the task's Python environment and the evaluation tree they run in.

PWS_BWRAP names the bwrap binary; PWS_SANDBOX_RO adds read-only paths (separated by `:`) for a Pi
installation this module does not recognise. `--sandbox none` runs Pi and the tests without any of this (tests and
debugging).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

INNER_PI_DIR = "/run/goal/pi"
INNER_SESSION = "/run/goal/session"
INNER_HOME = "/home/agent"
SYSTEM_RO = ["/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc"]
# what Pi needs to reach the model endpoint (a proxy, a private certificate authority) is kept
KEEP_ENV = re.compile(r"^(LANG|LC_\w+|TERM|TZ|NODE_OPTIONS|NODE_EXTRA_CA_CERTS|SSL_CERT_FILE|SSL_CERT_DIR|"
                      r"(?i:https?_proxy|all_proxy|no_proxy)|PYTHONDONTWRITEBYTECODE|PYTHONPATH|"
                      r"PWS_GOAL_PORT|PWS_GOAL_TOKEN|PWS_PI_API_KEY)$")
CERT_ENV = ("NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR")


def bwrap_bin() -> Optional[str]:
    return os.environ.get("PWS_BWRAP") or shutil.which("bwrap")


SANDBOX_UID = 1000  # the agent's uid inside a user namespace when the harness runs as root
_userns_flags: Dict[str, List[str]] = {}


def userns_flags(bw: str) -> List[str]:
    """How the sandboxes use a user namespace. Every sandbox also passes `--cap-drop ALL` (bwrap keeps all of a root
    caller's capabilities unless told otherwise). As root, a user namespace with a non-zero uid inside is preferred,
    so nothing in the sandbox runs as uid 0; plain root without capabilities if user namespaces are not allowed. As
    another user, `--unshare-user-try` where that is enough, else `--unshare-user` (needed where mounts are allowed
    only inside a user namespace). Raises when nothing works."""
    if bw not in _userns_flags:
        ids = ["--uid", str(SANDBOX_UID), "--gid", str(SANDBOX_UID)]
        choices = ([["--unshare-user"] + ids, []] if os.geteuid() == 0
                   else [["--unshare-user-try"], ["--unshare-user"]])
        why = ""
        for flags in choices:
            try:
                p = subprocess.run([bw, *flags, "--cap-drop", "ALL", "--unshare-pid", "--ro-bind", "/", "/", "--proc",
                                    "/proc", "--", shutil.which("true") or "/bin/true"],
                                   capture_output=True, text=True, timeout=60)
            except (OSError, subprocess.SubprocessError) as e:
                why = f"{type(e).__name__}: {e}"
                continue
            if p.returncode == 0:
                _userns_flags[bw] = flags
                break
            why = p.stderr.strip() or f"exit {p.returncode}"
        else:
            raise SystemExit(f"bubblewrap ({bw}) cannot create the agent sandbox here: {why[:300]}. Allow user "
                             "namespaces, or pass --sandbox none to run the agent without a sandbox")
    return _userns_flags[bw]


def pi_launch(pi: str) -> Tuple[List[str], List[str]]:
    """(command prefix, read-only paths) that start Pi inside the sandbox. An npm install is a JavaScript file with a
    node shebang: run it with the real node binary and mount the outermost node_modules directory it lives in (its
    dependencies are nested in it or next to it). Anything else is run as it is."""
    real = os.path.realpath(pi)
    try:
        with open(real, "rb") as f:
            head = f.readline(200).decode(errors="replace")
    except OSError:
        head = ""
    node = shutil.which("node")
    if head.startswith("#!") and "node" in head and node:
        node = os.path.realpath(node)
        root, d = os.path.dirname(real), real
        while os.path.dirname(d) != d:
            d = os.path.dirname(d)
            if os.path.basename(d) == "node_modules":
                root = d
        return [node, real], [node, root]
    return [real], [real]


def _install_root(real_py: str) -> str:
    inst = os.path.dirname(os.path.dirname(real_py))  # .../cpython-3.12.x-.../
    parent = os.path.dirname(inst)
    # uv's python directory holds the versioned installs and the alias links a venv's bin/python goes through
    return parent if os.path.basename(parent) == "python" else inst


def python_dirs(py: str) -> List[str]:
    """The task environment and the interpreter installation it runs on. A venv whose bin/python is a copy names its
    interpreter only in pyvenv.cfg (`home = .../bin`), so that is read too. Never a system directory or `/`."""
    env = os.path.dirname(os.path.dirname(py))
    out = {env, _install_root(os.path.realpath(py))}
    for e in {env, os.path.realpath(env)}:
        try:
            with open(os.path.join(e, "pyvenv.cfg")) as f:
                lines = f.readlines()
        except OSError:
            continue
        for line in lines:
            k, _, v = line.partition("=")
            if k.strip() == "home" and v.strip():
                home = v.strip()
                out.add(_install_root(os.path.join(os.path.realpath(home), "python")))
                out.add(_install_root(os.path.join(home, "python")))  # the alias path as named
    return sorted(x for x in out if x and x != "/" and os.path.exists(x)
                  and not any(x == s or x.startswith(s + "/") for s in SYSTEM_RO))


def _need_bwrap() -> str:
    bw = bwrap_bin()
    if not bw:
        raise SystemExit("goal mode runs the agent in a bubblewrap sandbox: install bubblewrap (bwrap), or pass "
                         "--sandbox none to run the agent without a sandbox")
    return bw


def _system(bw: str, net: str, hostname: str) -> List[str]:
    """The start of both sandboxes: no capabilities, own namespaces, the system directories read-only, a private
    /proc, /dev, /tmp, /var/tmp, /run and /home."""
    a = [bw, *userns_flags(bw), "--cap-drop", "ALL", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try", net,
         "--die-with-parent", "--new-session", "--hostname", hostname]
    for d in SYSTEM_RO:
        if os.path.exists(d):
            a += ["--ro-bind", d, d] if not os.path.islink(d) else ["--symlink", os.readlink(d), d]
    return a + ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/var/tmp", "--tmpfs", "/run",
                "--tmpfs", "/home", "--dir", INNER_HOME]


def tests(cmd: List[str], *, tree: str, py: str) -> Tuple[List[str], Dict[str, str]]:
    """Wrap a card's test command, which runs candidate code in the evaluation tree `tree` with the task interpreter
    `py`. Returns (argv, env). No network; of the machine only the system directories, the task environment
    (read-only) and the tree (read-write: test runners write caches and temporary files next to the code)."""
    a = _system(_need_bwrap(), "--unshare-net", "goal-tests")
    for p in python_dirs(py):
        a += ["--ro-bind", p, p]
    a += ["--bind", tree, tree, "--chdir", tree]
    env = {"HOME": INNER_HOME, "TMPDIR": "/tmp", "LANG": os.environ.get("LANG", "C.UTF-8"),
           "VIRTUAL_ENV": os.path.dirname(os.path.dirname(py)),
           "PATH": os.pathsep.join([os.path.dirname(py), "/usr/local/bin", "/usr/bin", "/bin"])}
    return a + ["--"] + list(cmd), env


def build(cmd: List[str], *, tree: str, py: str, pi_dir_host: str, session_host: str, ext_dir: str,
          env: Dict[str, str], extra_ro: Optional[List[str]] = None) -> Tuple[List[str], Dict[str, str]]:
    """Wrap the Pi command `cmd` (cmd[0] is the pi binary; its --session-dir must already be INNER_SESSION).
    `py` is the task interpreter. Returns (argv, env): start argv with exactly this
    environment, so nothing else of the harness's environment reaches the agent."""
    a = _system(_need_bwrap(), "--share-net", "goal-agent") + ["--dir", "/run/goal"]
    # /etc/resolv.conf often links into /run (systemd-resolved): keep name resolution working under the private /run
    rc = os.path.realpath("/etc/resolv.conf")
    if rc.startswith("/run/") and os.path.exists(rc):
        a += ["--ro-bind", os.path.dirname(rc), os.path.dirname(rc)]
    launch, ro = pi_launch(cmd[0])
    ro += [ext_dir] + list(extra_ro or [])
    ro += [p for p in os.environ.get("PWS_SANDBOX_RO", "").split(":") if p]
    path = [os.path.dirname(launch[0])]
    inner = {k: v for k, v in env.items() if KEEP_ENV.match(k)}
    # the certificate files those variables name, which may lie outside the system directories (a private /home)
    ro += [c for k in CERT_ENV for c in inner.get(k, "").split(os.pathsep) if os.path.isabs(c)]
    ro += python_dirs(py)
    path.insert(0, os.path.dirname(py))
    inner["VIRTUAL_ENV"] = os.path.dirname(os.path.dirname(py))
    for p in sorted(set(ro)):
        if os.path.exists(p) and not any(p == s or p.startswith(s + "/") for s in SYSTEM_RO):
            a += ["--ro-bind", p, p]
    a += ["--bind", tree, tree, "--bind", pi_dir_host, INNER_PI_DIR, "--bind", session_host, INNER_SESSION,
          "--chdir", tree]
    inner.update({"HOME": INNER_HOME, "TMPDIR": "/tmp", "USER": "agent", "LOGNAME": "agent",
                  "PATH": os.pathsep.join(dict.fromkeys(path + ["/usr/local/bin", "/usr/bin", "/bin"])),
                  "PI_CODING_AGENT_DIR": INNER_PI_DIR, "XDG_CACHE_HOME": "/tmp/.cache",
                  "XDG_CONFIG_HOME": INNER_HOME + "/.config"})
    return a + ["--"] + launch + list(cmd[1:]), inner
