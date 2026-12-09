"""Process isolation and CPU accounting for the evaluator's timed children (trusted parent side). Stdlib only.

Each timed child (baseline A and candidate B) runs under bubblewrap in its own PID namespace with a private /proc.
The whole filesystem is read-only to it; /tmp, /dev/shm and /run are its own empty tmpfs; it has its own network,
IPC and UTS namespaces (loopback only); only its own folder (and, for native drivers, its own build) is writable. So
the candidate cannot:

  * find, stop (SIGSTOP), renice or trace the baseline child, the oracle or the parent: their PIDs are not visible
    and kill / setpriority / ptrace resolve PIDs in the caller's namespace only;
  * read the oracle's or the baseline's output files (or another evaluation's on the same host), or the baseline's
    control channel through /proc/<pid>/fd;
  * slow or change a later baseline child by writing to the baseline tree, the card, the harness, the Python
    environment, a shared cache (a numba cache in /tmp, a file hard-linked from a package cache) or anything else
    on disk: a read-only mount covers every path to a file, so a hard link does not help either;
  * reach a host service that could start a process outside the sandbox (the systemd user manager on
    /run/user/<uid>/bus, dockerd, any TCP / abstract-socket service on the host).

Out of reach: a host Unix socket at a path outside /run and /tmp (a path socket works across network namespaces and
through read-only mounts) stays reachable; none exists on the scoring hosts checked (find / -xdev -type s).

CPU is read per process with the kernel's CPU clock (clock_gettime on the process clock id): nanoseconds, all
threads including exited ones, instead of /proc/<pid>/stat clock ticks (10 ms). Reaped children add their
cutime/cstime (ticks).
"""
import os, shutil, time

CLK = os.sysconf("SC_CLK_TCK")
BWRAP = shutil.which("bwrap") or "/usr/bin/bwrap"


def enabled():
    """PERFORMBENCH_NO_ISOLATION=1 turns isolation off (debugging on a host without bwrap; results then say so)."""
    return os.environ.get("PERFORMBENCH_NO_ISOLATION") != "1"


_problem = None   # "" once bwrap has been seen to work in this process


def check():
    """Stop with a configuration error when bwrap is missing or cannot create the sandbox here (for example in a
    container without user namespaces). Without this, every isolated child would die at start and the run would
    look like a candidate crash."""
    global _problem
    if _problem is None:
        import subprocess, tempfile
        d = tempfile.mkdtemp(prefix="pb-bwrap-check-")
        before = set(children(os.getpid()))
        try:
            p = subprocess.run([BWRAP, *_mounts(d, d), "--", shutil.which("true") or "/bin/true"],
                               capture_output=True, text=True, timeout=60)
            _problem = "" if p.returncode == 0 else (p.stderr.strip() or f"exit {p.returncode}")
        except (OSError, subprocess.SubprocessError) as e:
            _problem = f"{type(e).__name__}: {e}"
        finally:
            shutil.rmtree(d, ignore_errors=True)
            # The probe's namespace init can outlive bwrap by a moment and is then re-parented to this evaluator (a
            # child subreaper): reap it, or it would look like a process that left the candidate's tree.
            for q in set(children(os.getpid())) - before:
                try:
                    os.waitpid(q, 0)
                except ChildProcessError:
                    pass
    if _problem:
        raise SystemExit(f"bubblewrap ({BWRAP}) cannot create the sandbox that isolates the candidate from the baseline "
                         f"here: {_problem[:300]}. Install bubblewrap and allow user namespaces, or set "
                         "PERFORMBENCH_NO_ISOLATION=1 for an unisolated debugging run")


def _mounts(tmp, own, binds=(), chdir=None, ro=()):
    # Own network, IPC and UTS namespaces: no TCP/UDP to host services, no abstract Unix sockets, no SysV IPC with
    # host processes (only a private loopback). Workloads are offline, so baseline and candidate lose nothing.
    m = ["--die-with-parent", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--unshare-uts",
         "--ro-bind", "/", "/", "--dev-bind", "/dev", "/dev",
         "--tmpfs", "/dev/shm", "--proc", "/proc", "--tmpfs", "/tmp"]
    # Path Unix sockets work across network namespaces and through read-only mounts, so the directories that hold
    # host sockets are hidden: /run (/run/user/<uid>/bus, the systemd user manager that can start processes outside
    # the sandbox; /run/docker.sock; /run/dbus) and /var/run when it is a separate folder. /tmp (X11, tmux, ssh-agent
    # sockets) is hidden above.
    for d in ("/run", "/var/run"):
        if os.path.isdir(d) and not os.path.islink(d):
            m += ["--tmpfs", d]
    if os.path.commonpath([os.path.abspath(tmp), "/tmp"]) != "/tmp":
        m += ["--tmpfs", tmp]                # scratch dir outside /tmp: still hidden
    # What the child needs to read (its card, its tree, the harness, a shim) is mounted back read-only: the private
    # /tmp above would hide it when it lives under /tmp.
    for p in dict.fromkeys(os.path.realpath(p) for p in ro if p):   # a symlinked folder: mount where it points
        if os.path.exists(p):
            m += ["--ro-bind", p, p]
    # PERFORMBENCH_SANDBOX_RW: extra writable paths, for tests and debugging only (the parent's environment, never the
    # candidate's).
    extra = [p for p in os.environ.get("PERFORMBENCH_SANDBOX_RW", "").split(":") if p]
    for p in [own, *binds, *extra]:
        m += ["--bind", p, p]
    return m + ["--chdir", chdir or own]


def wrap(cmd, tmp, tag, setenv=None, own=None, binds=(), chdir=None, ro=()):
    """Command that runs `cmd` isolated. `tmp` is the evaluation's scratch dir, `own` (default `tmp/tag`) the child's
    own folder, which stays writable and is its working directory unless `chdir` is given; `binds` are more folders
    of this child's own that stay writable (a native driver's build); `ro` are paths it reads (card, tree,
    harness), mounted back read-only in case they live under /tmp. `setenv` is set inside the sandbox only
    (LD_PRELOAD must not load into bwrap itself: the census and alloc shims take their fd in the first process that
    loads them)."""
    if not enabled():
        return list(cmd)
    check()
    python = os.path.basename(cmd[0]).startswith("python")
    if python:
        ro = tuple(ro) + _prefixes(cmd[0], tmp)
    pre = [BWRAP, *_mounts(tmp, own or os.path.join(tmp, tag), binds, chdir, ro)]
    for k, v in (setenv or {}).items():
        pre += ["--setenv", k, str(v)]
    if python:
        _check_python(pre, cmd[0])
    return pre + ["--"] + list(cmd)


def _prefixes(exe, tmp):
    """The installation a python interpreter belongs to (<prefix>/bin/python), through a venv's symlink too, so that
    an environment under /tmp stays visible in the sandbox. Never "/", a folder that holds the evaluation's scratch dir
    or one inside it: that would mount the other child's folders back (a native driver at <scratch>/run-A/bench)."""
    if not os.path.isabs(exe):
        return ()
    scratch = os.path.realpath(tmp)
    out = []
    for p in (exe, os.path.realpath(exe)):
        d = os.path.dirname(os.path.dirname(p))
        r = os.path.realpath(d)
        if r != "/" and os.path.commonpath([r, scratch]) not in (r, scratch):   # not around or inside the scratch
            out.append(d)
    return tuple(dict.fromkeys(out))


_python_ok = set()


def _check_python(pre, exe):
    """Stop with a configuration error when the child's interpreter cannot start inside the sandbox (its environment,
    or a path it needs, is hidden), instead of every child dying at start like a candidate crash."""
    key = (exe, tuple(pre))
    if key in _python_ok:
        return
    import subprocess
    try:
        p = subprocess.run(pre + ["--", exe, "-I", "-c", "pass"], capture_output=True, text=True, timeout=120)
        why = None if p.returncode == 0 else (p.stderr.strip() or f"exit {p.returncode}")
    except (OSError, subprocess.SubprocessError) as e:
        why = f"{type(e).__name__}: {e}"
    if why:
        raise SystemExit(f"the child's python ({exe}) cannot start inside the sandbox: {why[:300]}. Its environment or "
                         "a path it needs is hidden (only the card, the tree, the harness and the interpreter's own "
                         "installation are mounted back under /tmp)")
    _python_ok.add(key)


def children(pid):
    """Direct children of pid, from /proc/<pid>/task/*/children."""
    out = []
    try:
        tids = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return out
    for tid in tids:
        try:
            with open(f"/proc/{pid}/task/{tid}/children") as f:
                out.extend(int(x) for x in f.read().split())
        except OSError:
            pass
    return out


def stat(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()
    except OSError:
        return None


def descendants(pid):
    out, todo = [], children(pid)
    while todo:
        p = todo.pop()
        out.append(p)
        todo.extend(children(p))
    return out


def proc_cpu_s(pid):
    """CPU seconds of one process (all its threads, live and exited) plus its reaped children."""
    st = stat(pid)
    if not st:
        return 0.0
    try:
        own = time.clock_gettime_ns((~pid << 3) | 2) / 1e9      # MAKE_PROCESS_CPUCLOCK(pid, CPUCLOCK_SCHED)
    except OSError:
        own = (int(st[11]) + int(st[12])) / CLK
    return own + (int(st[13]) + int(st[14])) / CLK


def tree_cpu_s(root):
    """CPU seconds of root and every live descendant (each with its reaped children)."""
    return sum(proc_cpu_s(p) for p in [root] + descendants(root))


def main_pid(outer):
    """The child's python process inside the sandbox: bwrap (outer) -> bwrap (namespace init) -> python. Orphans the
    candidate leaves behind are re-parented to the namespace init too; python started first, so it is the init's
    child with the earliest start time. Unisolated: the Popen process itself."""
    if not enabled():
        return outer
    inits = children(outer)
    if len(inits) != 1:
        return None
    kids = [(int(st[19]), p) for p in children(inits[0]) for st in [stat(p)] if st]
    return min(kids)[1] if kids else None

