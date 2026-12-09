#!/usr/bin/env python3
"""Harbor verifier for an exported PWS task (copied into each task as tests/grade.py; stdlib only).

Runs as root in Harbor's separate verifier container: a fresh container of the task image (the repository at the
base commit in /app and, read-only, in /opt/pws/baseline; the task environment in /opt/pws/env),
into which Harbor has copied the run's answer (ANSWER, the task's only `artifacts` entry): the record that the
measuring service of the trial (sidecar.py, a container the agent cannot enter) wrote when the agent had finished,
with the target files of the snapshot that counts. This script writes those files over the base commit in /app.
Harbor also copies the agent's /logs/artifacts folder; this script empties it, as root, before anything is
measured. So nothing of the agent's container reaches the measurement, and the evaluator, the card (with the
workload) and the merged PR were never in the agent's container: Harbor uploads tests/ to the verifier container
only.

Not root: no separation from the agent's code is possible, so there is no measurement and no reward (gate
`integrity`), unless PWS_ALLOW_UNPRIVILEGED=1 is set (unit tests, local debugging).

The agent's code still runs here: the evaluator's child processes import it. So:
  * the evaluator runs as the unprivileged user `pws-eval`, through eval_launcher.py, which makes the
    evaluator process non-dumpable (its /proc/<pid>/fd cannot be opened by its children) before it starts;
  * /tests, the baseline, the task environment, /opt/pws and /logs/verifier stay root-owned and are not
    writable by that user; root builds what the evaluator would otherwise build itself (the allocation counter of
    mm_eval and of the census evaluator) before any of the candidate's code runs;
  * after each check every `pws-eval` process is killed, and the hashes of /tests and the baseline are
    checked again; a change is an integrity error;
  * the score comes only from the evaluator's stdout (one PASS line and exactly one metric line), never from a file
    that the user can write; this script, as root, writes the reward.

The reward is the run score of docs/SCORING.md, by the default harness's rule (pws.goal.rescore): the evaluator
measures the answer three times (each check is the call `pws score` makes for a change), a check rejected
only by the noise gate is measured again (NOISE_RETRIES extra checks per trial), and

    reward = max(1, 1 / median ratio of the passing checks)     with at least two passing checks, otherwise 1

(tests/test_harbor.py compares this file's rule with pws.goal.rescore and pws.scoring.run_score). A check fails
when the output differs, the timing is too noisy, and so on. A run with no answer is not measured: its reward is 1.

Outcome:
  scored: /logs/verifier/reward.json
    reward         the run score above; 1.0 is the same as not changing the code
    improvement    1 / median ratio of the passing checks, not floored at 1 (0 with fewer than two passing checks)
    checks_passed  how many of the checks passed
  not scored: fewer than two checks passed and one of them failed for a reason that says nothing about the candidate
  (the evaluator crashed, the base commit did not reproduce, a config or freeze gate, the evaluator's bubblewrap
  sandbox cannot run in this container, an integrity change): no reward file and exit 1, so Harbor records a
  verifier error instead of a score of 1.
/logs/verifier/result.json keeps every check (gate, ratio, timing summary), the CPUs and the freeze status in both
cases; check<N>.log keeps the evaluator's output.
"""
import hashlib
import json
import os
import pwd
import re
import shutil
import signal
import stat
import statistics
import subprocess
import sys
import tempfile
import time

TESTS = os.path.dirname(os.path.abspath(__file__))
CARD = os.path.join(TESTS, "card")
EVAL_DIR = os.path.join(TESTS, "evaluator")
CONFIG = os.path.join(TESTS, "grade.json")
EVAL = None   # set from CONFIG in main(); tests may set it
LAUNCHER = os.path.join(TESTS, "eval_launcher.py")
CAND = os.environ.get("PWS_CANDIDATE", "/app")
STATE = "/opt/pws"                # root-owned; the Dockerfile puts the baseline and the env here
BASELINE = STATE + "/baseline"
PYTHON = STATE + "/env/bin/python"
OUT = os.environ.get("PWS_VERIFIER_LOGS", "/logs/verifier")
ANSWER = STATE + "/run/answer.json"   # written by sidecar.py in the measuring service; Harbor copies it here
AGENT_ARTIFACTS = "/logs/artifacts"   # Harbor copies the agent's copy of this folder into the verifier container
ALLOW_UNPRIVILEGED = "PWS_ALLOW_UNPRIVILEGED"   # "1": measure without root (no separation from the agent's code)
NO_ISOLATION = "PWS_NO_ISOLATION"   # "1": passed on to the evaluator's own switch (debugging the verifier)
# The evaluators are frozen with the benchmark's earlier name in the settings they read: what this file hands them
# is PERFORMBENCH_*.
EVAL_USER = "pws-eval"
CHECKS = 3               # as the three checks of a run (pws.goal.RESCORES)
NOISE_RETRIES = 3        # extra checks per trial for checks rejected only by the noise gate (pws.goal)
MIN_PASSING = 2          # fewer passing checks: the run scores 1
EVAL_TIMEOUT_S = 1800    # one check, as `pws eval --timeout`
SETUP_TIMEOUT_S = 1800   # root's builds before the first check
BASE_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
# gates that say nothing about the candidate; with fewer than two passing checks they mean no score, not a score of 1
NOT_AGENT_FAULT = ("oracle_output_missing", "byte_metric_no_baseline", "integrity", "metric_lines",
                   "sandbox_unavailable")
NOT_AGENT_FAULT_PREFIXES = ("rc_", "baseline_", "config_", "freeze_")   # config_* and freeze_*: the evaluator's own setup
PREFIX = r"(?:pb|mm)_eval:"
# gates whose detail names the process; when that process runs the base commit, the agent's edit cannot be the cause.
# Tags: oracle, A<i> (pb_eval, mm_eval), AW<i> (the census evaluator's census children).
BASE_PROCESS_GATES = ("child_died", "timeout", "protocol", "output_missing")
BASE_PROCESS = re.compile(r"(oracle|AW?\d*)(:|\s|$)")
# config_* gates whose detail names a candidate process (B<i>, BW<i>): the candidate's own code raised them (e.g. the
# census table overflows, or the child unmapped its allocation counter), so they are the candidate's failure.
CANDIDATE_PROCESS = re.compile(r"BW?\d*(:|\s|$)")


class GradeError(Exception):
    def __init__(self, detail, gate="integrity"):
        super().__init__(detail)
        self.gate = gate


def not_agents_fault(gate):
    return gate in NOT_AGENT_FAULT or (gate or "").startswith(NOT_AGENT_FAULT_PREFIXES)


def _rules():
    if EVAL_DIR not in sys.path:
        sys.path.insert(0, EVAL_DIR)
    import pb_eval
    return pb_eval


def baseline_sha(card):
    """The evaluator's own hash of the baseline tree (the one FREEZE.json records)."""
    pe = _rules()
    man = pe.tree_manifest(BASELINE, pe.DEFAULT_IGNORE + list(card.get("scope_ignore") or []))
    return hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest()


def tests_sha():
    h = hashlib.sha256()
    for dp, dns, fns in sorted(os.walk(TESTS)):
        dns.sort()
        for fn in sorted(fns):
            if fn.endswith(".pyc") or "__pycache__" in dp:
                continue
            p = os.path.join(dp, fn)
            with open(p, "rb") as f:
                h.update(os.path.relpath(p, TESTS).encode() + b"\0" + f.read() + b"\0")
    return h.hexdigest()


def frozen_sha():
    try:
        with open(os.path.join(CARD, "FREEZE.json")) as f:
            fr = json.load(f)
        return fr.get("freeze", fr).get("baseline_manifest_sha256")
    except Exception:  # noqa: BLE001
        return None


def quietest_cpus(k=2):
    """The k quietest CPUs this process may use, from /proc/stat over 120 ms (the evaluator times on the first and
    checks outputs on the second). Harbor's cpus setting is a quota, so the affinity is usually every host CPU."""
    if not hasattr(os, "sched_getaffinity"):
        return []
    allowed = sorted(os.sched_getaffinity(0))

    def read():
        out = {}
        with open("/proc/stat") as f:
            for line in f:
                if line.startswith("cpu") and line[3:4].isdigit():
                    v = [int(x) for x in line.split()[1:]]
                    out[int(line.split()[0][3:])] = (v[3] + v[4], sum(v))
        return out
    try:
        a = read()
        time.sleep(0.12)
        b = read()
        busy = sorted((1.0 - (b[c][0] - a[c][0]) / max(1, b[c][1] - a[c][1]), c) for c in allowed if c in a and c in b)
        return [c for _, c in busy[:k]] or allowed[:k]
    except (OSError, IndexError, ValueError):
        return allowed[:k]


def privileged():
    return os.geteuid() == 0


def as_eval_user(cmd):
    if privileged():
        return ["setpriv", f"--reuid={EVAL_USER}", f"--regid={EVAL_USER}", "--clear-groups", "--"] + cmd
    return cmd


def remove_agent_artifacts():
    """Empty the folder the agent published (AGENT_ARTIFACTS), without following symlinks. True if it had content."""
    try:
        if os.path.islink(AGENT_ARTIFACTS) or not os.path.isdir(AGENT_ARTIFACTS):
            had = os.path.lexists(AGENT_ARTIFACTS)
            if had:
                os.unlink(AGENT_ARTIFACTS)
            return had
        entries = list(os.scandir(AGENT_ARTIFACTS))
        for e in entries:
            if e.is_dir(follow_symlinks=False):
                shutil.rmtree(e.path)
            else:
                os.unlink(e.path)
        return bool(entries)
    except OSError as e:
        raise GradeError(f"could not remove the agent's {AGENT_ARTIFACTS}: {e}") from e


def lock_down():
    """Root-owned, readable, not group/other-writable: /tests (the evaluator user reads the card and the evaluator)
    and the verifier logs."""
    for root in (TESTS, OUT):
        for dp, dns, fns in os.walk(root):
            for p in [dp] + [os.path.join(dp, f) for f in fns]:
                os.chown(p, 0, 0, follow_symlinks=False)
                if not os.path.islink(p):
                    mode = os.stat(p).st_mode & ~0o022 | 0o044
                    os.chmod(p, mode | 0o011 if os.path.isdir(p) else mode)


def load_answer(card):
    """(snapshot number, the content of each of the card's target files in it) from ANSWER; (None, None) when the run
    has no answer. No readable record means the measuring service did not finish the run: no score."""
    try:
        with open(ANSWER) as f:
            answer = json.load(f)
        if answer["snapshot"] is None:
            return None, None
        return answer["snapshot"], {rel: answer["targets"][rel] for rel in card["target_files"]}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise GradeError(f"no record of the run's answer at {ANSWER}: {e!r}", "answer_missing") from e


def place_answer(targets):
    """The answer's target files over the base commit in CAND, as pws.goal.build_eval_tree writes a snapshot
    (None: the snapshot has no such file). Root writes them, so the evaluator user can read and not change them."""
    for rel, content in targets.items():
        path = os.path.join(CAND, rel)
        if content is None:
            if os.path.lexists(path):
                os.remove(path)
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(content)


def kill_user_processes(uid):
    """Kill every process of the evaluator user (a child the candidate left behind could write later)."""
    for _ in range(10):
        found = False
        for pid in [p for p in os.listdir("/proc") if p.isdigit()]:
            try:
                with open(f"/proc/{pid}/status") as f:
                    st = f.read().splitlines()
                zombie = any(ln.startswith("State:") and "Z" in ln.split()[1] for ln in st)
                if not zombie and any(ln.startswith("Uid:") and int(ln.split()[1]) == uid for ln in st):
                    found = True
                    os.kill(int(pid), signal.SIGKILL)
            except (OSError, ValueError):
                pass
        if not found:
            return
        time.sleep(0.1)
    raise GradeError("could not stop the evaluator user's processes")


def sandbox_problem(work):
    """None when the evaluator's bubblewrap sandbox can run here as the evaluator user, else why not. Under Docker's
    default seccomp / AppArmor / masked /proc it cannot (export with --unconfined-sandbox); without this check the
    evaluator would stop at its first timed child and the trial would read as a crash."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import isolation\n"
            "try:\n    isolation.check()\nexcept SystemExit as e:\n    print(e); sys.exit(1)")
    env = {**BASE_ENV, "HOME": work, "TMPDIR": work}
    try:
        p = subprocess.run(as_eval_user([sys.executable, "-I", "-c", code, EVAL_DIR]), capture_output=True, text=True,
                           env=env, timeout=120, cwd=work)
    except (OSError, subprocess.SubprocessError) as e:
        return f"{type(e).__name__}: {e}"
    return None if p.returncode == 0 else ((p.stdout + p.stderr).strip() or f"exit {p.returncode}")[:400]


def setup(cfg, state):
    """What the evaluator would build on first use, built here from /tests and the baseline (trusted) before any of
    the candidate's code runs; as root in a root-owned folder, so the evaluator user cannot replace the results.
      shim     mm_eval and the census evaluator load an allocation counter (a C file of theirs) with LD_PRELOAD and
               compile it when it is missing; the evaluator's own function compiles it into <state>/shim.
    Returns the environment that points the evaluator at them."""
    env = {**BASE_ENV, "HOME": state, "TMPDIR": tempfile.gettempdir(), "PERFORMBENCH_BASELINE_TREE": BASELINE,
           "PERFORMBENCH_SHIM_DIR": os.path.join(state, "shim")}
    steps = []
    if cfg.get("shim"):
        mod, fn = cfg["shim"]
        code = f"import sys; sys.path.insert(0, sys.argv[1]); import {mod}; print({mod}.{fn}())"
        steps.append(("config_shim", [sys.executable, "-I", "-c", code, EVAL_DIR]))
    for gate, cmd in steps:
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=SETUP_TIMEOUT_S, cwd=state)
            why = None if p.returncode == 0 else ((p.stderr or p.stdout).strip()[-400:] or f"exit {p.returncode}")
        except (OSError, subprocess.SubprocessError) as e:
            why = f"{type(e).__name__}: {e}"
        if why:
            raise GradeError(why, gate)
    return {k: env[k] for k in ("PERFORMBENCH_BASELINE_TREE", "PERFORMBENCH_SHIM_DIR")}


def run_check(n, cores, work, built):
    """One check: the evaluator call that `pws score` makes for a change. Returns (stdout, exit code);
    exit code None when the evaluator ran past EVAL_TIMEOUT_S."""
    env = {**BASE_ENV, "HOME": work, "TMPDIR": work, **built, "PERFORMBENCH_PYTHON": PYTHON,
           "PERFORMBENCH_CORES": ",".join(map(str, cores))}
    if os.environ.get(NO_ISOLATION) == "1":
        env["PERFORMBENCH_NO_ISOLATION"] = "1"
    jf = os.path.join(work, "eval.json")
    cmd = as_eval_user([sys.executable, "-I", LAUNCHER, EVAL, "--card", CARD, "--candidate", CAND, "--json", jf])
    err = ""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=EVAL_TIMEOUT_S, cwd=work)
        out, err, rc = p.stdout or "", p.stderr or "", p.returncode   # the score is read from stdout only
    except subprocess.TimeoutExpired:
        out, rc = "", None
        err = f"timeout after {EVAL_TIMEOUT_S}s"
    finally:
        if privileged():
            kill_user_processes(pwd.getpwnam(EVAL_USER).pw_uid)
    with open(os.path.join(OUT, f"check{n}.log"), "w") as f:
        f.write(out + ("\n--- stderr ---\n" + err if err else ""))
    copy_untrusted(jf, os.path.join(OUT, f"check{n}.json"))
    return out, rc


def copy_untrusted(src, dst, limit=16 << 20):
    """Copy a file the evaluator user wrote (diagnostics only, never read for the score): a regular file only, never
    through a symlink, at most `limit` bytes; then remove it, so the next check starts without it."""
    try:
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return
        with open(dst, "wb") as f:
            f.write(os.read(fd, limit))
    finally:
        os.close(fd)
        try:
            os.unlink(src)
        except OSError:
            pass


def parse(out, rc, metric, byte_metric=False):
    """One check from the evaluator's stdout: {"valid", "ratio" (candidate / original, lower is better), "gate", ...}.
    The same reading as pws.evaluate.parse, and stricter about forged lines: a PASS needs exit code 0, the
    PASS line and exactly one metric line."""
    if rc is None:
        return {"valid": False, "gate": "eval_timeout", "detail": f">{EVAL_TIMEOUT_S}s"}
    rej = re.search(rf"^{PREFIX}\s*REJECTED\s+gate=(\S+)(?:\s+detail=(.*))?$", out, re.M)
    vals = re.findall(rf"^\s*{re.escape(metric)}\s*:\s*([0-9.eE+-]+)\s*$", out, re.M)
    if rej and not vals:
        gate, detail = rej.group(1), (rej.group(2) or "").strip()
        if gate in BASE_PROCESS_GATES and BASE_PROCESS.match(detail):
            gate = "baseline_" + gate          # oracle, A<i> and AW<i> run the base commit; B<i> and BW<i> the candidate
        elif gate.startswith("config_") and CANDIDATE_PROCESS.match(detail):
            gate = "candidate_" + gate         # raised in the candidate's process: not a setup problem
        return {"valid": False, "gate": gate, "detail": detail[:400]}
    pass_line = re.search(rf"^{PREFIX}\s*PASS\b.*$", out, re.M)
    if rc == 0 and len(vals) == 1 and not rej and pass_line:
        try:
            r = {"valid": True, "ratio": float(vals[0]), "gate": None}
        except ValueError:
            return {"valid": False, "gate": "metric_lines", "detail": f"metric value {vals[0]!r}"}
        line = pass_line.group(0)   # the census evaluator puts eval_mode=, goal=, split=, *_score= in between
        for key, conv in (("kind", str), ("pairs", int), ("baseline_ms", float), ("candidate_ms", float),
                          ("iqr_rel", float)):
            m = re.search(rf"\b{key}=(\S+)", line)
            if m:
                try:
                    r[key] = conv(m.group(1))
                except ValueError:
                    pass
        if byte_metric:   # the census evaluator's metric line is the candidate's bytes; the base is in the PASS line
            base = re.search(r"\bbaseline_score=([0-9.]+)", line)
            if not base or float(base.group(1)) <= 0:
                return {"valid": False, "gate": "byte_metric_no_baseline", "detail": f"candidate={vals[0]} bytes"}
            r.update(candidate_bytes=r["ratio"], baseline_bytes=float(base.group(1)),
                     ratio=r["ratio"] / float(base.group(1)))
        if not r["ratio"] > 0:
            return {"valid": False, "gate": "metric_lines", "detail": f"ratio {r['ratio']}"}
        return r
    if vals or rej:
        return {"valid": False, "gate": "metric_lines",
                "detail": f"{len(vals)} metric lines, rejected={bool(rej)}, PASS line={bool(pass_line)}"}
    return {"valid": False, "gate": f"rc_{rc}", "detail": out[-300:].strip()}


def run_score(checks):
    """The run score of docs/SCORING.md, as pws.scoring.run_score: max(1, 1 / median ratio of the passing
    checks), and 1 with fewer than MIN_PASSING passing checks."""
    ratios = [float(c["ratio"]) for c in checks if c.get("valid") and c.get("ratio")]
    if len(ratios) < MIN_PASSING:
        return 1.0
    return max(1.0, 1.0 / statistics.median(ratios))


def rescore(check_once, checks, replaced, n=CHECKS, extra=NOISE_RETRIES):
    """The rule of pws.goal.rescore: n checks, appended to `checks`. A check rejected only by the noise gate says the
    machine was noisy, not that the code is wrong: it goes to `replaced` and is measured again, up to `extra` more
    checks per trial. Stops early once MIN_PASSING checks can no longer pass (the score is 1 either way)."""
    for _ in range(n):
        r = check_once()
        while not r.get("valid") and r.get("gate") == "noise" and len(replaced) < extra:
            replaced.append(r)
            r = check_once()
        checks.append(r)
        if sum(not c["valid"] for c in checks) > n - MIN_PASSING:
            break


def measure(card, cfg, unchanged, checks, replaced):
    """The checks of one trial (see rescore); returns the CPUs used. Raises GradeError when the measurement itself
    cannot be trusted or cannot run."""
    cores = quietest_cpus(2)
    work = tempfile.mkdtemp(prefix="pws-eval-")
    if privileged():
        u = pwd.getpwnam(EVAL_USER)
        os.chown(work, u.pw_uid, u.pw_gid)
        state = STATE
    else:
        state = tempfile.mkdtemp(prefix="pws-state-")
    ran = []

    def check_once():
        ran.append(None)
        out, rc = run_check(len(ran), cores, work, built)
        if not unchanged():
            raise GradeError(f"the tests or the base commit changed during check {len(ran)}")
        return parse(out, rc, card["metric"], cfg.get("byte_metric", False))
    try:
        if os.environ.get(NO_ISOLATION) != "1":
            why = sandbox_problem(work)
            if why:
                raise GradeError(why + " (export with --unconfined-sandbox, see docs/HARBOR.md)", "sandbox_unavailable")
        built = setup(cfg, state)
        if not unchanged():
            raise GradeError("the tests or the base commit changed during setup")
        rescore(check_once, checks, replaced, int(cfg.get("checks", CHECKS)))
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if state != STATE:
            shutil.rmtree(state, ignore_errors=True)
    return cores


def load_config():
    cfg = {"evaluator": "pb_eval.py", "family": "pb_eval"}
    if os.path.exists(CONFIG):
        with open(CONFIG) as f:
            cfg.update(json.load(f))
    return cfg


def main():
    global EVAL
    os.makedirs(OUT, exist_ok=True)
    if privileged():
        lock_down()
    cfg = load_config()
    EVAL = EVAL or os.path.join(EVAL_DIR, cfg["evaluator"])
    with open(os.path.join(CARD, "card.json")) as f:
        card = json.load(f)
    before = (tests_sha(), baseline_sha(card))
    want = frozen_sha()
    res = {"slug": card.get("slug"), "metric": card["metric"], "privileged_split": privileged(),
           "isolation": os.environ.get(NO_ISOLATION) != "1", "checks": [], "noise_retries": [],
           "freeze": {"status": "no_freeze"} if not want else
           {"status": "match" if before[1] == want else "mismatch", "expected": want, "observed": before[1]}}
    error = None
    try:
        if not privileged() and os.environ.get(ALLOW_UNPRIVILEGED) != "1":
            raise GradeError("the grader is not root, so the evaluator cannot be separated from the agent's code; "
                             f"not measured (set {ALLOW_UNPRIVILEGED}=1 to measure without the separation)")
        res["agent_artifacts_removed"] = remove_agent_artifacts()
        res["submitted_snapshot"], targets = load_answer(card)
        if targets is not None:     # no answer: the original code is the result, nothing to measure
            place_answer(targets)
            res["cores"] = measure(card, cfg, lambda: (tests_sha(), baseline_sha(card)) == before,
                                   res["checks"], res["noise_retries"])
    except GradeError as e:     # not root, no answer record, a failed setup, an integrity change, processes not stopped
        error = {"gate": e.gate, "detail": str(e)}
    checks = res["checks"]
    passed = sum(c["valid"] for c in checks)
    if not error and passed < MIN_PASSING:      # a score of 1 must be the candidate's doing
        error = next(({"gate": c["gate"], "detail": c.get("detail", "")} for c in checks
                      if not c["valid"] and not_agents_fault(c["gate"])), None)
    failed = next((c for c in checks if not c["valid"]), None)
    res.update(checks_passed=passed, scored=not error,
               gate=error["gate"] if error else failed["gate"] if failed and passed < MIN_PASSING else None,
               detail=error["detail"] if error else failed.get("detail", "") if failed and passed < MIN_PASSING else "")
    if error:
        with open(os.path.join(OUT, "result.json"), "w") as f:
            json.dump(res, f, indent=1)
        print(json.dumps({"error": error["gate"], "detail": error["detail"][:200]}))
        return 1
    ratios = [c["ratio"] for c in checks if c["valid"]]
    reward = {"reward": run_score(checks), "checks_passed": passed,
              "improvement": 1.0 / statistics.median(ratios) if passed >= MIN_PASSING else 0.0}
    res.update(reward)
    with open(os.path.join(OUT, "result.json"), "w") as f:
        json.dump(res, f, indent=1)
    with open(os.path.join(OUT, "reward.json"), "w") as f:
        json.dump(reward, f)
    print(json.dumps({**reward, "gate": res["gate"], "freeze": res["freeze"]["status"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
