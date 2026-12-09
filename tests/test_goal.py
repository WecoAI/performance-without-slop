"""Goal mode: the rules as unit tests, and one whole run against a fake Pi (tests/fake_pi.py) with a stubbed
evaluator and no sandbox."""
import fcntl
import json
import os
import stat
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from pws import cli, goal, goal_sandbox, paths, prompts, tasks
from pws.agents.pi import KEY_ENV, PROVIDER, PiAgent
from pws.pricing import Rates, rates_for
from pws.tasks import taskset

MOD = "SPEED = 1\n\n\ndef f(x):\n    return x + 1\n"
TEST = "import unittest\n\nfrom pkg import mod\n\n\nclass T(unittest.TestCase):\n    def test_f(self):\n" \
       "        self.assertEqual(mod.f(1), 2)\n"


def snap(ratio, ok=True):
    return {"targets": {}, "submittable": ok, "why_not": "" if ok else "x", "ratio": ratio}


def bare_run(tmp_path, **kw):
    agent = SimpleNamespace(model="gpt-6.2-sol", rates=Rates(2.0, 0.1, 10.0), effort="default")
    r = goal.GoalRun("toy", agent, "gpt-6.2-sol", 1, str(tmp_path / "out"), sandbox="none", log=lambda *a: None, **kw)
    r.clock.start()
    r.snaps[1] = snap(0.5)
    return r


def toy_tree(root):
    (root / "pkg").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "pkg" / "__init__.py").write_text("")
    (root / "pkg" / "mod.py").write_text(MOD)
    (root / "pkg" / "other.py").write_text("Y = 1\n")
    (root / "tests" / "__init__.py").write_text("")
    (root / "tests" / "test_mod.py").write_text(TEST)
    return root


def fake_evaluate(slug, candidate, cores=None, timeout_s=0, **kw):
    """Stands in for the evaluator: the cost ratio is 1 / SPEED of the candidate's pkg/mod.py."""
    with open(os.path.join(candidate, "pkg", "mod.py")) as f:
        src = f.read()
    with open(os.path.join(candidate, "pkg", "other.py")) as f:
        assert f.read() == "Y = 1\n"  # the scored version never has the agent's edits outside the target files
    if "BROKEN" in src:
        return {"valid": False, "ratio": None, "gate": "semantic", "detail": "output differs"}
    return {"valid": True, "ratio": 1.0 / int(src.split()[2]), "gate": None, "iqr_rel": 0.01, "eval_wall_s": 0.0}


def working_bwrap():
    bw = goal_sandbox.bwrap_bin()
    try:
        return bool(bw and goal_sandbox.userns_flags(bw) is not None)
    except SystemExit:
        return False


def measuring_run(tmp_path, monkeypatch, evaluate=fake_evaluate):
    """A run that can measure: an original tree, the agent's copy of it, and a stubbed evaluator."""
    r = bare_run(tmp_path)
    r.snaps.clear()
    r.base = str(toy_tree(tmp_path / "base"))
    subprocess.run(["cp", "-a", r.base, str(tmp_path / "agent")], check=True)
    r.tree, r.eval_dir, r.targets = str(tmp_path / "agent"), str(tmp_path / "eval"), ["pkg/mod.py"]
    r.base_snap = goal.read_snapshot(r.base, r.targets)
    r.manifest_cache = {}
    r.manifest_start = goal.tree_manifest(r.tree, r.manifest_cache)
    monkeypatch.setenv("PWS_EVAL_LOCK", str(tmp_path / "eval.lock"))
    monkeypatch.setattr(goal, "evaluate", evaluate)
    return r


# ------------------------------------------------------------------------------------------------ clock, DONE
def test_clock_excludes_pause():
    c = goal.Clock()
    c.start()
    time.sleep(0.2)
    c.pause()
    time.sleep(0.5)
    assert c.used() < 0.35          # frozen while paused
    d = c.resume()
    assert 0.45 < d < 0.8
    time.sleep(0.1)
    assert 0.25 < c.used() < 0.5


def test_clock_pauses_while_waiting_for_lock(tmp_path):
    path = str(tmp_path / "lock")
    holder = open(path, "w")
    fcntl.flock(holder, fcntl.LOCK_EX)
    threading.Timer(0.6, lambda: fcntl.flock(holder, fcntl.LOCK_UN)).start()
    c = goal.Clock()
    c.start()
    c.pause()
    with open(path, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)   # blocks about 0.6 s
        waited = c.resume()
    assert waited > 0.5 and c.used() < 0.2


def test_done_detection():
    for t in ["DONE", "All improvements submitted.\n\nDONE.", "**DONE**", "DONE. Snapshot 1 stays submitted.",
              "DONE. Snapshot 5 is my final answer.", "I will stop here. DONE", "DONE - snapshot 3 submitted",
              "DONE\n\n(snapshot 4 submitted)", "Snapshot 2 is submitted.\nDONE, nothing more worth trying.", "Done."]:
        assert goal.is_done(t), t
    for t in ["", "Done with the first idea; measuring the next one.", "I am not DONE yet; measuring snapshot 3 next.",
              "I am not DONE.", "Progress:\n- DONE: vectorised the inner loop\n- next: measure again",
              "I am not done yet, measuring again"]:
        assert not goal.is_done(t), t


# ------------------------------------------------------------------------------------------------ prompts, model
def test_default_prompt_is_built_from_the_task(monkeypatch):
    monkeypatch.delenv(prompts.ENV, raising=False)
    slug = taskset("pws")[0]
    task = tasks.load_task(slug)
    p = goal.build_prompt(slug, "/envs/x/bin/python", True, 5.0, 3600)
    for part in (task["repo"], task["base_sha"], task["metric"], *task["target_files"], "/envs/x/bin/python",
                 "measure", "submit", "watch", "60 minutes or $5.00", "DONE", "runs the project's tests"):
        assert part in p, part
    assert all(s in p for ss in task["target_symbols"].values() for s in ss)
    assert "${" not in p
    no_cap = goal.build_prompt(slug, "/envs/x/bin/python", False, None, 1800)
    assert "Budget: 60 minutes or $5.00 of model usage, whichever runs out first\n" in p
    assert "Budget: 30 minutes\n" in no_cap
    assert "no separate project tests" in no_cap


def test_template_directory_is_the_default(monkeypatch):
    slug = taskset("pws")[0]
    monkeypatch.delenv(prompts.ENV, raising=False)
    default = goal.build_prompt(slug, "py", True, 5.0, 3600)
    monkeypatch.setenv(prompts.ENV, prompts.TEMPLATE_DIR)
    assert goal.build_prompt(slug, "py", True, 5.0, 3600) == default
    assert prompts.goal_reminder() == prompts.DEFAULT_GOAL_REMINDER and "DONE" in prompts.DEFAULT_GOAL_REMINDER


def test_prompt_directory_overrides_the_defaults(tmp_path, monkeypatch):
    slug = taskset("pws")[0]
    monkeypatch.setenv(prompts.ENV, str(tmp_path))
    assert prompts.goal_template() == prompts.DEFAULT_GOAL and prompts.goal_reminder() == prompts.DEFAULT_GOAL_REMINDER
    (tmp_path / "goal.md").write_text("${repo} | ${task} | ${target_files} | ${budget} | ${max_cost}")
    (tmp_path / "goal_reminder.md").write_text("${minutes_left} min, ${dollars_left}: say DONE\n")
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / f"{slug}.md").write_text("Make it fast.\n")
    task = tasks.load_task(slug)
    assert goal.build_prompt(slug, "py", True, 5.0, 3600) == (
        f"{task['repo']} | Make it fast. | {', '.join(task['target_files'])} | 60 minutes or $5.00 of model usage, "
        "whichever runs out first | $5.00")
    r = bare_run(tmp_path)
    r.proc = SimpleNamespace(stdin=SimpleNamespace(write=lambda b: None, flush=lambda: None))
    r._last_text = "x"
    r.remind()
    assert r.reminders[0]["message"] == "59 min, $5.00: say DONE"
    (tmp_path / "goal.md").write_text("${nope}")
    with pytest.raises(SystemExit, match="unknown placeholder.*base_sha"):
        goal.build_prompt(slug, "py", True, 5.0, 3600)


def test_claude_cache_writes_cost_more_than_input(tmp_path):
    u = {"input": 1000, "cacheRead": 2000, "cacheWrite": 3000, "output": 500}
    r = bare_run(tmp_path)
    assert r.usd(u)[0] == pytest.approx((4000 * 2.0 + 2000 * 0.1 + 500 * 10.0) / 1e6)  # not Claude: writes as input
    r.model = "anthropic/claude-opus-5-5"
    base = (4000 * 2.0 + 2000 * 0.1 + 500 * 10.0) / 1e6
    assert r.usd(u)[0] == pytest.approx(base + 0.25 * 3000 * 2.0 / 1e6)


def test_agent_runs_off_the_timed_cores(tmp_path):
    assert bare_run(tmp_path).agent_affinity() is None  # no --cores: no pinning
    if not hasattr(os, "sched_getaffinity") or len(os.sched_getaffinity(0)) < 2:
        pytest.skip("needs Linux and two cores")
    timed = min(os.sched_getaffinity(0))
    r = bare_run(tmp_path / "b", cores=[timed])
    out = subprocess.run([sys.executable, "-c", "import os; print(sorted(os.sched_getaffinity(0)))"],
                         preexec_fn=r.agent_affinity(), capture_output=True, text=True).stdout
    assert str(timed) not in out.strip("[]\n").split(", ")


def test_reasoning_and_limits_tables(monkeypatch):
    monkeypatch.setenv("PWS_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("PWS_API_KEY", "k")
    with open(os.path.join(os.path.dirname(paths.TASKS_DIR), "results", "pws.json")) as f:
        published = list(json.load(f)["models"])
    for m in published:  # every model of the results has a level, limits and a price
        assert goal.thinking_level(m) in ("medium", "high"), m
        mod = goal.models_json(PiAgent(m, rates_for(m)), goal.thinking_level(m))["providers"][PROVIDER]
        assert mod["models"][0]["reasoning"] is True and mod["models"][0]["contextWindow"] >= 1000000, m
        assert mod["models"][0]["maxTokens"] >= 64000 and mod["compat"]["supportsReasoningEffort"] is True, m
        assert mod["apiKey"] == f"${KEY_ENV}" and mod["baseUrl"] == "http://127.0.0.1:1/v1"
    assert goal.thinking_level("opus-5.5") == "high" and goal.thinking_level("gpt-6.2-astra") == "medium"
    assert goal.thinking_level("gpt-6.2-astra", "low") == "low"       # --effort overrides
    # a model in neither table runs with Pi's defaults instead of failing
    assert goal.thinking_level("some-new-model") is None
    other = goal.models_json(PiAgent("some-new-model", Rates(1, 1, 1)), None)["providers"][PROVIDER]
    assert "compat" not in other and not {"reasoning", "contextWindow", "maxTokens"} & set(other["models"][0])


def test_endpoint_request_format_is_a_setting(monkeypatch):
    monkeypatch.setenv("PWS_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("PWS_API_KEY", "k")
    monkeypatch.setenv("PWS_API_TYPE", "openai-responses")
    agent = PiAgent("gpt-6.2-sol", rates_for("gpt-6.2-sol"))
    agent.binary = "pi"
    agent.check()
    mod = goal.models_json(agent, "medium")["providers"][PROVIDER]
    # the chat-completions switches are left out for any other format; the level still reaches Pi
    assert mod["api"] == "openai-responses" and "compat" not in mod and mod["models"][0]["reasoning"] is True
    monkeypatch.setenv("PWS_API_TYPE", "anthropic-messages")
    claude = PiAgent("claude-haiku-5-5", rates_for("claude-haiku-5-5"))
    # current Claude models refuse fixed-budget thinking ("thinking.type.enabled is not supported")
    assert goal.models_json(claude, "medium")["providers"][PROVIDER]["compat"] == {"forceAdaptiveThinking": True}
    monkeypatch.setenv("PWS_API_TYPE", "openai")
    bad = PiAgent("gpt-6.2-sol", rates_for("gpt-6.2-sol"))
    bad.binary = "pi"
    with pytest.raises(SystemExit, match="PWS_API_TYPE must be one of"):
        bad.check()


# ------------------------------------------------------------------------------------------------ small rules
def test_tree_manifest_sees_every_edit_but_not_tool_output(tmp_path):
    root = tmp_path / "t"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "a.py").write_text("x = 1\n")
    (root / "pkg" / "b.py").write_text("y = 1\n")
    (root / ".gitignore").write_text("*.dat\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    cache = {}
    start = goal.tree_manifest(str(root), cache)
    for rel in [".venv/bin/python", ".coverage", ".coverage.host.1", "build/lib/x.py", "pkg.egg-info/PKG-INFO",
                ".tox/py/x", "pkg/__pycache__/a.cpython-312.pyc"]:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    assert goal.tree_manifest(str(root), cache) == start
    (root / "pkg" / "b.py").write_text("y = 2\n")      # another tracked file
    (root / "pkg" / "c.dat").write_text("ignored\n")   # a git-ignored file
    now = goal.tree_manifest(str(root), cache)
    assert {r for r in set(now) | set(start) if now.get(r) != start.get(r)} == {"pkg/b.py", "pkg/c.dat"}


def test_unified_patch_reproduces_the_snapshot(tmp_path):
    base = {"m.py": "x = 1", "crlf.py": "a\r\nb\r\n", "gone.py": "z\n", "new.py": None}
    new = {"m.py": "x = 2", "crlf.py": "a\r\nc\r\n", "gone.py": None, "new.py": "n = 1\n"}
    p = goal.unified_patch(base, new)
    assert "-x = 1\n\\ No newline at end of file\n+x = 2\n\\ No newline at end of file\n" in p
    for rel, content in base.items():
        if content is not None:
            (tmp_path / rel).write_bytes(content.encode())
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    r = subprocess.run(["git", "apply", "-"], cwd=tmp_path, input=p, text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
    assert goal.read_snapshot(str(tmp_path), list(new)) == new


def test_symlinked_target_makes_the_snapshot_invalid(tmp_path, monkeypatch):
    r = measuring_run(tmp_path, monkeypatch)
    secret = tmp_path / "secret.txt"
    secret.write_text("host-only")
    os.remove(r.tree + "/pkg/mod.py")
    os.symlink(str(secret), r.tree + "/pkg/mod.py")
    out = r.tool_measure()
    assert "symlink" in out and r.measures[-1]["gate"] == "unsafe_target" and not r.snaps[1]["submittable"]
    assert "Not submitted" in r.tool_submit(1) and r.submitted is None
    os.remove(r.tree + "/pkg/mod.py")
    os.rename(r.tree + "/pkg", r.tree + "/real")
    os.symlink("real", r.tree + "/pkg")                  # a target behind a symlinked directory
    (tmp_path / "agent" / "real" / "mod.py").write_text(MOD)
    with pytest.raises(goal.UnsafeTarget, match="pkg/mod.py"):
        goal.read_snapshot(r.tree, r.targets)
    assert "symlink" in r.tool_measure() and len(r.measures) == 2


def test_fifo_in_the_tree_blocks_nothing(tmp_path, monkeypatch):
    r = measuring_run(tmp_path, monkeypatch)
    os.mkfifo(r.tree + "/pkg/pipe")                      # opening a FIFO to read it would wait for ever
    assert goal.tree_manifest(r.tree, r.manifest_cache)["pkg/pipe"] == "special"
    assert "pkg/pipe" in r.tool_measure() and r.snaps[1]["submittable"]
    os.remove(r.tree + "/pkg/mod.py")
    os.mkfifo(r.tree + "/pkg/mod.py")                    # as a scored file it is an invalid snapshot
    assert "not a regular file" in r.tool_measure() and r.measures[-1]["gate"] == "unsafe_target"


def test_file_swapped_for_a_fifo_after_the_check_blocks_nothing(tmp_path, monkeypatch):
    """The agent works while measure runs: a FIFO renamed over a file between the lstat and the open must not make
    the read wait for a writer that never comes (measure holds the lock finish() waits on)."""
    r = measuring_run(tmp_path, monkeypatch)
    victim = os.path.join(r.tree, "pkg", "other.txt")
    open(victim, "w").close()
    real_lstat = os.lstat
    calls, swapped = [], []

    def lstat_then_swap(p, *a, **kw):
        st = real_lstat(p, *a, **kw)
        if os.fspath(p) == victim and stat.S_ISREG(st.st_mode) and len(calls) < 2:
            calls.append(p)  # islink() is the first lstat, the S_ISREG check the second
        if len(calls) == 2 and not swapped:
            swapped.append(p)
            os.mkfifo(victim + ".fifo")
            os.replace(victim + ".fifo", victim)
        return st
    monkeypatch.setattr(goal.os, "lstat", lstat_then_swap)
    got = []
    t = threading.Thread(target=lambda: got.append(goal.tree_manifest(r.tree)), daemon=True)
    t.start()
    t.join(5)
    assert got and got[0]["pkg/other.txt"] == "special"


def test_directory_as_target_makes_the_snapshot_invalid(tmp_path, monkeypatch):
    r = measuring_run(tmp_path, monkeypatch)
    os.remove(r.tree + "/pkg/mod.py")
    os.mkdir(r.tree + "/pkg/mod.py")                     # opens like a file, but is not one
    assert "not a regular file" in r.tool_measure() and r.measures[-1]["gate"] == "unsafe_target"


def test_scored_version_keeps_the_file_mode(tmp_path):
    base = toy_tree(tmp_path / "base")
    os.chmod(base / "pkg" / "mod.py", 0o755)
    goal.build_eval_tree(str(base), str(tmp_path / "eval"), {"pkg/mod.py": "SPEED = 2\n", "pkg/other.py": None,
                                                              "pkg/new/n.py": "N = 1\n"})
    assert (tmp_path / "eval" / "pkg" / "mod.py").read_text() == "SPEED = 2\n"
    assert os.stat(tmp_path / "eval" / "pkg" / "mod.py").st_mode & 0o777 == 0o755
    assert not (tmp_path / "eval" / "pkg" / "other.py").exists()
    assert (tmp_path / "eval" / "pkg" / "new" / "n.py").read_text() == "N = 1\n"


def test_failed_test_names_are_bounded():
    out = "".join(f"FAILED tests/t.py::test_{i}_{'x' * 500}\n" for i in range(300)) + "300 failed in 1s\n"
    t = goal.parse_tests(out, 1, 0.0)
    assert len(t["failed"]) == 200 and max(map(len, t["failed"])) == 200


def test_base_test_run_must_really_run():
    assert goal.base_test_refusal(None) == ""
    assert goal.base_test_refusal({"rc": 0, "summary": "3 passed"}) == ""
    assert goal.base_test_refusal({"rc": 1, "summary": "1 failed, 2 passed", "failed": ["tests/t.py::test_a"]}) == ""
    for rc in (2, 4, 5, 124):  # collection error, usage error, nothing collected, timeout
        assert "did not run" in goal.base_test_refusal({"rc": rc, "summary": "x"})
    assert "no failing test named" in goal.base_test_refusal({"rc": 1, "summary": "No module named x", "failed": []})
    # unittest reports a test module that cannot be imported as one failed "test": nothing of it ran
    assert "could not be imported" in goal.base_test_refusal(
        {"rc": 1, "summary": "FAILED (errors=1)", "failed": ["test_mod (unittest.loader._FailedTest.test_mod)"]})


def test_candidate_fails_tests_only_on_new_failures():
    base = {"rc": 1, "failed": ["t::a"], "summary": "1 failed", "seconds": 0}
    assert goal.test_verdict(base, dict(base))["ok"]
    assert not goal.test_verdict(base, {**base, "failed": ["t::a", "t::b"]})["ok"]
    assert goal.test_verdict(base, {**base, "failed": ["t::a", "t::b"]})["new_failures"] == ["t::b"]
    assert not goal.test_verdict(base, {**base, "rc": 2, "failed": []})["ok"]          # collection broke
    assert not goal.test_verdict({**base, "rc": 0, "failed": []}, {**base, "failed": []})["ok"]  # no name parsed
    assert not goal.test_verdict(base, {**base, "failed": []})["ok"]  # exit 1, no test named: nothing ran


def test_project_tests_run_in_the_eval_tree_with_the_import_root_first(tmp_path, monkeypatch):
    r = measuring_run(tmp_path, monkeypatch)
    goal.build_eval_tree(r.base, r.eval_dir, {})
    r.import_root = "."
    r.test_cmd = [sys.executable, "-m", "unittest", "tests.test_mod"]
    monkeypatch.setenv("PWS_API_KEY", "secret")
    assert r.run_tests()["rc"] == 0
    goal.build_eval_tree(r.base, r.eval_dir, {"pkg/mod.py": MOD.replace("x + 1", "x + 2")})
    out = r.run_tests()
    assert out["rc"] == 1 and len(out["failed"]) == 1 and out["failed"][0].startswith("test_f (")
    r.import_root = "src"  # src layouts: the package is importable from the card's import root
    r.test_cmd = [sys.executable, "-c", "import os, sys; print(os.environ['PYTHONPATH']); "
                                        "sys.exit('PWS_API_KEY' in os.environ)"]
    assert r.run_tests() == {"rc": 0, "failed": [], "seconds": pytest.approx(0, abs=5),
                             "summary": os.pathsep.join([os.path.join(r.eval_dir, "src"), r.eval_dir])}


def test_project_tests_get_a_sandbox_of_their_own(tmp_path, monkeypatch):
    monkeypatch.setattr(goal_sandbox, "bwrap_bin", lambda: "/usr/bin/bwrap")
    monkeypatch.setattr(goal_sandbox, "userns_flags", lambda bw: ["--unshare-user-try"])
    monkeypatch.setenv("PWS_API_KEY", "secret")
    tree = str(tmp_path / "eval")
    argv, env = goal_sandbox.tests([sys.executable, "-m", "pytest"], tree=tree, py=sys.executable)
    s = " ".join(argv)
    for part in ("--cap-drop ALL", "--unshare-net", "--unshare-pid", "--tmpfs /tmp", "--tmpfs /home", f"--bind {tree} {tree}",
                 f"--chdir {tree}"):
        assert part in s, part
    assert "--share-net" not in s and "--ro-bind / /" not in s and paths.TASKS_DIR not in argv
    assert argv[argv.index("--") + 1:] == [sys.executable, "-m", "pytest"]
    assert sorted(env) == ["HOME", "LANG", "PATH", "TMPDIR", "VIRTUAL_ENV"]


def test_project_tests_sandbox_for_real(tmp_path, monkeypatch):
    """With a bubblewrap that works here: the project's tests see their tree and the task environment only."""
    if not working_bwrap():
        pytest.skip("no bubblewrap that can create a sandbox here")
    r = measuring_run(tmp_path, monkeypatch)
    r.sandbox, r.py, r.import_root = "bwrap", sys.executable, "."
    goal.build_eval_tree(r.base, r.eval_dir, {})
    (tmp_path / "host-secret").write_text("s")
    monkeypatch.setenv("PWS_API_KEY", "secret")
    r.test_cmd = [sys.executable, "-m", "unittest", "tests.test_mod"]
    assert r.run_tests()["rc"] == 0
    probe = ("import os, socket, sys\n"
             f"seen = [p for p in ({str(tmp_path / 'host-secret')!r}, {r.base!r}, {r.tree!r}) if os.path.exists(p)]\n"
             "try:\n    socket.create_connection(('1.1.1.1', 53), timeout=3)\n    seen.append('network')\n"
             "except OSError:\n    pass\n"
             "open('written', 'w').close()\n"
             "caps = [l.split()[1] for l in open('/proc/self/status') if l.startswith(('CapEff', 'CapBnd'))]\n"
             "if caps != ['0' * 16] * 2: seen.append(caps)\n"
             "print('seen', seen, sorted(k for k in os.environ if 'PWS' in k or 'PERFORMBENCH' in k), os.getcwd())\n")
    r.test_cmd = [sys.executable, "-c", probe]
    assert r.run_tests()["summary"] == f"seen [] [] {r.eval_dir}"
    assert os.path.exists(os.path.join(r.eval_dir, "written"))


# ------------------------------------------------------------------------------------------------ measure, submit
def test_measure_scores_only_the_target_files_and_reports_the_rest(tmp_path, monkeypatch):
    r = measuring_run(tmp_path, monkeypatch)
    agent = tmp_path / "agent"
    (agent / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 2"))
    (agent / "pkg" / "other.py").write_text("Y = 2\n")           # another file of the project
    (agent / "pkg" / "helper.py").write_text("Z = 3\n")          # a new file
    (agent / "pkg" / "_fast.so").write_bytes(b"\x7fELF")         # a built extension
    out = r.tool_measure()
    assert "ratio: 0.5000" in out and "can be submitted: yes" in out
    assert "left out of the score" in out and "pkg/other.py" in out and "pkg/helper.py" in out
    m = r.measures[-1]
    assert m["n_ignored_outside_targets"] == 3 and m["submittable"] and m["ratio"] == 0.5
    assert sorted(os.listdir(os.path.join(r.eval_dir, "pkg"))) == ["__init__.py", "mod.py", "other.py"]
    assert "is your answer now" in r.tool_submit(1) and r.submitted == 1
    assert "Money: $0.00 spent, $5.00 left of $5.00" in r.tool_watch()


def test_tests_gate_the_submit(tmp_path, monkeypatch):
    r = measuring_run(tmp_path, monkeypatch)
    r.import_root, r.test_cmd = ".", [sys.executable, "-m", "unittest", "tests.test_mod"]
    goal.build_eval_tree(r.base, r.eval_dir, {})
    r.test_base = r.run_tests()
    (tmp_path / "agent" / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 4").replace("x + 1", "x"))
    out = r.tool_measure()
    assert "ratio: 0.2500" in out and "project tests: FAILED" in out and "can be submitted: no" in out
    assert "failing the project's tests" in r.tool_submit(1) and r.submitted is None
    (tmp_path / "agent" / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 4"))
    assert "project tests: passed" in r.tool_measure() and "is your answer now" in r.tool_submit(2)


def test_submit_is_refused_after_the_stop(tmp_path):
    r = bare_run(tmp_path)
    assert "is your answer now" in r.tool_submit(1)
    assert "does not exist" in r.tool_submit(7) and "snapshot number" in r.tool_submit("x")
    r.set_stop("agent_done")
    assert "session is over" in r.tool_submit(1)
    assert r.submitted == 1 and [s["accepted"] for s in r.submits] == [True, False, False]
    assert r.tool_measure() == "Not measured: the session is over."
    r2 = bare_run(tmp_path / "b", max_cost_usd=1.0)     # the money is gone but the session is not yet killed
    r2.cost = 1.0
    assert "session is over" in r2.tool_submit(1) and r2.submitted is None


def test_measure_retries_noise_off_the_clock(tmp_path, monkeypatch):
    calls = []

    def noisy_once(slug, candidate, **kw):
        calls.append(r.clock.paused)
        time.sleep(0.3)
        return {"valid": False, "gate": "noise", "detail": "iqr"} if len(calls) == 1 else fake_evaluate(slug, candidate)
    r = measuring_run(tmp_path, monkeypatch, noisy_once)
    t0 = r.clock.used()
    r.tool_measure()
    assert calls == [False, True]                       # the first evaluation on the clock, the retry off it
    assert r.snaps[1]["submittable"] and r.measures[-1]["retried_off_clock"] == ["noise"]
    assert r.clock.used() - t0 < 0.55 and not r.clock.paused     # 0.3 s on the clock, not 0.6
    calls.clear()
    monkeypatch.setattr(goal, "evaluate", lambda *a, **k: calls.append(1) or {"valid": False, "gate": "semantic"})
    r.tool_measure()
    assert calls == [1] and not r.snaps[2]["submittable"]   # the candidate's own rejection is not retried
    calls.clear()
    monkeypatch.setattr(goal, "evaluate", lambda *a, **k: calls.append(1) or {"valid": False, "gate": "noise"})
    r.tool_measure()                                        # noise that stays: a fixed number of retries
    assert len(calls) == 1 + goal.MEASURE_RETRIES and not r.snaps[3]["submittable"]
    assert goal.retry_gate("config_sample_too_short") and goal.retry_gate("rc_2") and not goal.retry_gate("timeout")


def test_measure_retry_stops_with_the_session_and_keeps_the_first_result_if_it_raises(tmp_path, monkeypatch):
    calls = []

    def stop_then_noise(*a, **k):
        calls.append(1)
        r.set_stop("wall_cap")
        return {"valid": False, "gate": "noise", "detail": "iqr"}
    r = measuring_run(tmp_path, monkeypatch, stop_then_noise)
    r.tool_measure()
    assert calls == [1] and r.measures[-1]["retried_off_clock"] == []

    def noise_then_raise(*a, **k):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("tree changed")
        return {"valid": False, "gate": "noise", "detail": "iqr"}
    calls.clear()
    r = measuring_run(tmp_path / "b", monkeypatch, noise_then_raise)
    r.tool_measure()
    m = r.measures[-1]
    assert len(calls) == 2 and not r.snaps[1]["submittable"] and not r.clock.paused
    assert m["gate"] == "noise" and m["retried_off_clock"] == ["noise"] and "tree changed" in m["retry_error"]


def test_measure_that_stood_in_line_past_the_stop_is_not_run(tmp_path, monkeypatch):
    r = measuring_run(tmp_path, monkeypatch)
    lk = r.lock_evaluation()                             # another run is measuring
    got = []
    t = threading.Thread(target=lambda: got.append(r.tool_measure()))
    t.start()
    time.sleep(0.3)
    r.set_stop("wall_cap")
    fcntl.flock(lk, fcntl.LOCK_UN)
    lk.close()
    t.join(10)
    assert got == ["Not measured: the session is over."] and not r.snaps and not r.measures
    assert r.clock.used() < 0.25                         # the wait was not the agent's time


def test_evaluator_side_exit_is_a_failed_check_not_the_end_of_the_run(tmp_path, monkeypatch):
    def exits(*a, **kw):
        raise SystemExit("task not set up")
    r = measuring_run(tmp_path, monkeypatch, evaluate=exits)
    c = r.check_once(dict(r.base_snap))
    assert not c["valid"] and c["gate"] == "check_error" and "task not set up" in c["detail"]


def test_auto_submit_at_the_budget_cut(tmp_path):
    """At a time or money cut the best submittable snapshot measured after the last submit becomes the answer when
    it beats the submitted one; a session the agent ended itself keeps the agent's choice."""
    r = bare_run(tmp_path)
    r.tool_submit(1)
    r.snaps.update({2: snap(0.4), 3: snap(0.1, ok=False), 4: snap(0.45)})
    r.set_stop("agent_done")
    assert r.auto_submit_at_cut() is None and r.submitted == 1
    r.stop_reason = "wall_cap"
    assert r.auto_submit_at_cut() == 2 and r.submitted == 2 and r.submits[-1]["auto"]

    def cut(name, snaps, submit=None, later=None, reason="wall_cap"):
        g = bare_run(tmp_path / name)
        g.snaps.clear()
        g.snaps.update(snaps)
        if submit:
            g.tool_submit(submit)
        g.snaps.update(later or {})
        g.set_stop(reason)
        return g.auto_submit_at_cut(), g.submitted
    # nothing submitted: the best snapshot below the original
    assert cut("b", {1: snap(1.02), 2: snap(0.9)}, reason="cost_cap") == (2, 2)
    # an earlier snapshot the agent chose not to submit stays unsubmitted
    assert cut("c", {1: snap(0.3), 2: snap(0.6)}, submit=2) == (None, 2)
    # a later snapshot worse than the submitted one
    assert cut("d", {1: snap(0.5)}, submit=1, later={2: snap(0.6)}) == (None, 1)
    # nothing submitted and nothing below the original
    assert cut("e", {1: snap(1.03)}, reason="cost_cap") == (None, None)
    # submitted above 1.0: a lower later one wins
    assert cut("f", {1: snap(1.05)}, submit=1, later={2: snap(1.02)}) == (2, 2)


def test_auto_submit_skips_a_measure_that_finished_after_the_cut(tmp_path, monkeypatch):
    def cut_during_measure(slug, candidate, **kw):
        r.set_stop("wall_cap")
        return fake_evaluate(slug, candidate)
    r = measuring_run(tmp_path, monkeypatch, cut_during_measure)
    (tmp_path / "agent" / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 2"))
    r.tool_measure()
    assert r.snaps[1]["after_cut"] and r.snaps[1]["submittable"]
    assert r.auto_submit_at_cut() is None and r.submitted is None


def test_measure_that_ends_past_the_cap_before_the_session_notices_does_not_count(tmp_path, monkeypatch):
    """The session thread checks the budget twice a second: a measure ending in between is still after the cut."""
    def past_the_cap(slug, candidate, **kw):
        r.wall_cap = 0.0
        return fake_evaluate(slug, candidate)
    r = measuring_run(tmp_path, monkeypatch, past_the_cap)
    (tmp_path / "agent" / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 2"))
    r.tool_measure()
    assert not r.stop_reason and r.snaps[1]["after_cut"]
    r.set_stop(r.over())
    assert r.stop_reason == "wall_cap" and r.auto_submit_at_cut() is None and r.submitted is None


# ------------------------------------------------------------------------------------------------ result
def test_noise_only_check_is_measured_again_a_fixed_number_of_times():
    assert goal.RESCORES == 3 and goal.NOISE_RESCORE_RETRIES == 3
    noise = {"valid": False, "ratio": None, "gate": "noise"}

    def ok(x):
        return {"valid": True, "ratio": x, "gate": None}
    seq = iter([noise, ok(0.5), noise, noise, ok(0.6), noise, noise])
    checks, replaced = goal.rescore(lambda: next(seq))
    # 1st: noise, again (1) -> 0.5; 2nd: noise, noise, again (2, 3) -> 0.6; 3rd: noise, no retries left
    assert [c["ratio"] for c in checks] == [0.5, 0.6, None] and checks[2]["gate"] == "noise"
    assert len(replaced) == 3 and all(c["gate"] == "noise" for c in replaced)
    seq = iter([{"valid": False, "ratio": None, "gate": "semantic"}, ok(0.4), ok(0.4)])
    checks, replaced = goal.rescore(lambda: next(seq))  # any other rejection is final
    assert checks[0]["gate"] == "semantic" and replaced == []


def test_score_rule_and_record(tmp_path):
    r = bare_run(tmp_path)
    r.tool_submit(1)
    seq = iter([{"valid": False, "ratio": None, "gate": "noise"}] + [{"valid": True, "ratio": 0.5, "gate": None}] * 3)
    r.check_once = lambda s: next(seq)
    r.set_stop("agent_done")
    rec = r.finish()
    assert rec["score"] == 2.0 and [c["ratio"] for c in rec["rescores"]] == [0.5, 0.5, 0.5]
    assert len(rec["rescore_noise_retries"]) == 1 and "error" not in rec and rec["stopped_by"] == "agent_done"
    for key in ("task", "arm", "model", "seed", "started_at", "max_cost_usd", "max_wall_s", "stopped_by", "cost_usd",
                "rescores", "score", "patch", "measures", "submits", "reminders"):  # loop.run's record, plus three
        assert key in rec, key
    assert rec["arm"] == "goal" and rec["submitted_snapshot"] == 1
    nothing = bare_run(tmp_path / "b")                    # no submit: the original, 1.0
    nothing.set_stop("agent_done")
    assert nothing.finish()["score"] == 1.0 and nothing.finish()["rescores"] == []
    one = bare_run(tmp_path / "c")                        # one passing check of three is not enough
    one.tool_submit(1)
    seq1 = iter([{"valid": True, "ratio": 0.5, "gate": None}] + [{"valid": False, "ratio": None, "gate": "semantic"}] * 2)
    one.check_once = lambda s: next(seq1)
    assert one.finish()["score"] == 1.0


def test_record_is_written_on_error(tmp_path):
    r = bare_run(tmp_path)
    r.tool_submit(1)
    r.check_once = lambda s: (_ for _ in ()).throw(RuntimeError("boom"))
    rec = r.finish(error="session: BrokenPipeError()")
    assert rec["stopped_by"] == "harness_error" and "BrokenPipeError" in rec["error"] and "boom" in rec["error"]
    assert rec["score"] == 1.0 and rec["submitted_snapshot"] == 1 and rec["eval_failed"]
    r2 = bare_run(tmp_path / "b")                         # a check that fails on the evaluator's side is flagged
    r2.tool_submit(1)
    r2.check_once = lambda s: {"valid": False, "ratio": None, "gate": "rc_2"}
    r2.set_stop("agent_done")
    rec2 = r2.finish()
    assert "evaluator's side (rc_2)" in rec2["error"] and rec2["eval_failed"]
    ok = bare_run(tmp_path / "c")
    ok.tool_submit(1)
    ok.check_once = lambda s: {"valid": True, "ratio": 0.5, "gate": None}
    assert "eval_failed" not in ok.finish()
    two = bare_run(tmp_path / "d")                        # one check of three fails on the evaluator's side:
    two.tool_submit(1)                                    # two valid checks are a score, so the run is kept
    results = iter([{"valid": True, "ratio": 0.5, "gate": None}, {"valid": False, "ratio": None, "gate": "rc_2"},
                    {"valid": True, "ratio": 0.5, "gate": None}])
    two.check_once = lambda s: next(results)
    rec3 = two.finish()
    assert rec3["score"] == 2.0 and "1 of 3 checks failed" in rec3["error"] and "eval_failed" not in rec3
    own = bare_run(tmp_path / "e")                        # a config gate raised in the candidate's process (B...)
    own.tool_submit(1)                                    # is the candidate's failure: scored 1x, not left out
    own.check_once = lambda s: {"valid": False, "ratio": None, "gate": "config_alloc_shim", "detail": "B: gone"}
    rec4 = own.finish()
    assert rec4["score"] == 1.0 and "eval_failed" not in rec4 and "error" not in rec4
    base = bare_run(tmp_path / "f")                       # the same gate from the original's process is not
    base.tool_submit(1)
    base.check_once = lambda s: {"valid": False, "ratio": None, "gate": "config_alloc_shim", "detail": "A: gone"}
    assert base.finish()["eval_failed"]


# ------------------------------------------------------------------------------------------------ sandbox
def sandbox_argv(tmp_path, monkeypatch, cmd, env):
    monkeypatch.setenv("PWS_BWRAP", "/usr/bin/bwrap")
    monkeypatch.setitem(goal_sandbox._userns_flags, "/usr/bin/bwrap", ["--unshare-user-try"])  # do not probe here
    for d in ("tree", "pi", "sess", "ext"):
        (tmp_path / d).mkdir(exist_ok=True)
    return goal_sandbox.build(cmd, tree=str(tmp_path / "tree"), py=sys.executable, pi_dir_host=str(tmp_path / "pi"),
                              session_host=str(tmp_path / "sess"), ext_dir=str(tmp_path / "ext"), env=env)


def test_sandbox_mounts_the_certificate_files_its_environment_names(tmp_path, monkeypatch):
    """A private CA kept in the environment for Pi must be readable inside, also from a home the sandbox hides."""
    (tmp_path / "certs").mkdir()
    (tmp_path / "ca.pem").write_text("x")
    ca, d = str(tmp_path / "ca.pem"), str(tmp_path / "certs")
    argv, env = sandbox_argv(tmp_path, monkeypatch, ["pi", "--mode", "rpc"],
                             {"NODE_EXTRA_CA_CERTS": ca, "SSL_CERT_DIR": d + os.pathsep + "/nonexistent",
                              "SSL_CERT_FILE": "relative.pem"})
    s = " ".join(argv)
    assert env["NODE_EXTRA_CA_CERTS"] == ca and f"--ro-bind {ca} {ca}" in s and f"--ro-bind {d} {d}" in s
    assert "/nonexistent" not in s and "relative.pem" not in s


def test_sandbox_argv_hides_the_host_and_keeps_secrets_off_the_command_line(tmp_path, monkeypatch):
    tree = str(tmp_path / "tree")
    argv, env = sandbox_argv(tmp_path, monkeypatch, ["/bin/true", "--session-dir", goal_sandbox.INNER_SESSION],
                             {KEY_ENV: "k-secret", "PWS_GOAL_TOKEN": "t", "PWS_GOAL_PORT": "1",
                              "AWS_SECRET_ACCESS_KEY": "no", "PWS_API_KEY": "no", "PATH": "/usr/bin"})
    assert "k-secret" not in " ".join(argv) and env[KEY_ENV] == "k-secret" and env["PWS_GOAL_TOKEN"] == "t"
    assert "AWS_SECRET_ACCESS_KEY" not in env and "PWS_API_KEY" not in env
    assert env["HOME"] == goal_sandbox.INNER_HOME and env["PATH"].split(os.pathsep)[0] == os.path.dirname(sys.executable)
    s = " ".join(argv)
    for part in ("--cap-drop ALL", "--unshare-pid", "--tmpfs /tmp", "--tmpfs /home", "--tmpfs /run", f"--bind {tree} {tree}",
                 f"--ro-bind {tmp_path}/ext {tmp_path}/ext", f"--bind {tmp_path}/pi {goal_sandbox.INNER_PI_DIR}",
                 f"--chdir {tree}"):
        assert part in s, part
    assert "--ro-bind / /" not in s and argv[argv.index("--") + 1:] == [os.path.realpath("/bin/true"), "--session-dir",
                                                                         goal_sandbox.INNER_SESSION]


def test_sandbox_starts_an_npm_installed_pi_with_node(tmp_path, monkeypatch):
    prefix = tmp_path / "prefix"
    pkg = prefix / "lib" / "node_modules" / "@scope" / "pi" / "dist"
    pkg.mkdir(parents=True)
    (pkg / "cli.js").write_text("#!/usr/bin/env node\n")
    (prefix / "bin").mkdir()
    (prefix / "bin" / "node").write_text("")
    os.chmod(prefix / "bin" / "node", 0o755)
    os.symlink(pkg / "cli.js", prefix / "bin" / "pi")
    monkeypatch.setenv("PATH", str(prefix / "bin") + os.pathsep + os.environ["PATH"])
    launch, ro = goal_sandbox.pi_launch(str(prefix / "bin" / "pi"))
    assert launch == [str(prefix / "bin" / "node"), str(pkg / "cli.js")]
    assert ro == [str(prefix / "bin" / "node"), str(prefix / "lib" / "node_modules")]
    argv, env = sandbox_argv(tmp_path, monkeypatch, [str(prefix / "bin" / "pi"), "--mode", "rpc"], {})
    assert argv[argv.index("--") + 1:] == launch + ["--mode", "rpc"]
    assert f"--ro-bind {prefix}/lib/node_modules {prefix}/lib/node_modules" in " ".join(argv)
    assert str(prefix / "bin") in env["PATH"].split(os.pathsep)


def test_python_dirs_reads_pyvenv_home(tmp_path):
    uvpy = tmp_path / "uv" / "python"
    inst = uvpy / "cpython-3.12.13-linux"
    (inst / "bin").mkdir(parents=True)
    (inst / "bin" / "python3.12").write_text("x")
    os.symlink(inst, uvpy / "cpython-3.12-linux")
    env = tmp_path / "envs" / "t"
    (env / "bin").mkdir(parents=True)
    (env / "bin" / "python").write_text("copy")
    (env / "pyvenv.cfg").write_text(f"home = {uvpy}/cpython-3.12-linux/bin\nversion_info = 3.12\n")
    d = goal_sandbox.python_dirs(str(env / "bin" / "python"))
    assert str(env) in d and str(uvpy) in d


def test_sandbox_for_real(tmp_path, monkeypatch):
    """With a bubblewrap that works here: the agent's command sees its tree and nothing else of the host."""
    if not working_bwrap():
        pytest.skip("no bubblewrap that can create a sandbox here")
    for d in ("tree", "pi", "sess", "ext"):
        (tmp_path / d).mkdir()
    (tmp_path / "host-secret").write_text("s")
    (tmp_path / "pi" / "models.json").write_text("{}")
    script = (f"touch {tmp_path}/tree/written && test -f {goal_sandbox.INNER_PI_DIR}/models.json && "
              f"! test -e {tmp_path}/host-secret && ! touch /usr/x 2>/dev/null && test \"$HOME\" = /home/agent && "
              "test -z \"$(ls /home/agent)\" && test \"$(ls /proc | grep -c '^[0-9]')\" -lt 6 && "
              "grep -Eq '^CapEff:[[:space:]]+0+$' /proc/self/status && "
              "grep -Eq '^CapBnd:[[:space:]]+0+$' /proc/self/status && "
              "python -c 'import json' && echo inside-ok $PWS_GOAL_TOKEN $AWS_KEY")
    if "--uid" in goal_sandbox.userns_flags(goal_sandbox.bwrap_bin()):  # root: not uid 0 inside either
        script = f"test \"$(id -u)\" = {goal_sandbox.SANDBOX_UID} && " + script
    argv, env = goal_sandbox.build(["/bin/sh", "-c", script], tree=str(tmp_path / "tree"), py=sys.executable,
                                   pi_dir_host=str(tmp_path / "pi"), session_host=str(tmp_path / "sess"),
                                   ext_dir=str(tmp_path / "ext"),
                                   env={"PWS_GOAL_TOKEN": "tok", "AWS_KEY": "no"})
    p = subprocess.run(argv, env=env, cwd=tmp_path / "tree", capture_output=True, text=True, timeout=60)
    assert p.stdout.strip() == "inside-ok tok", p.stderr
    assert (tmp_path / "tree" / "written").exists()


# ------------------------------------------------------------------------------------------------ a whole run
@pytest.fixture
def toy(tmp_path, monkeypatch):
    """A task `toy` in a task set `toy`, set up on this machine, and a fake Pi as the pi binary."""
    card = {"slug": "toy", "repo": "example/toy", "base_sha": "0" * 40, "metric": "toy_time_ratio", "kind": "wall",
            "direction": "minimize", "target_files": ["pkg/mod.py"], "target_symbols": {"pkg/mod.py": ["f"]},
            "import_root": ".", "test_cmd": ["{python}", "-m", "unittest", "tests.test_mod"]}
    (tmp_path / "tasks" / "toy" / "card").mkdir(parents=True)
    (tmp_path / "tasks" / "toy" / "card" / "card.json").write_text(json.dumps(card))
    (tmp_path / "tasks" / "toy" / "task.json").write_text(json.dumps(
        {**card, "language": "Python", "evaluator": "pb_eval", "merged_pr_gain_x": 4.0}))
    (tmp_path / "tasksets.toml").write_text('[sets.toy]\ntasks = ["toy"]\n')
    toy_tree(tmp_path / "targets" / "toy" / "baseline")
    (tmp_path / "envs" / "toy" / "bin").mkdir(parents=True)
    os.symlink(os.path.realpath(sys.executable), tmp_path / "envs" / "toy" / "bin" / "python")
    pi = tmp_path / "pi"
    pi.write_text(f'#!/bin/sh\nexec {sys.executable} {os.path.dirname(__file__)}/fake_pi.py "$@"\n')
    pi.chmod(0o755)
    monkeypatch.setattr(tasks, "TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(paths, "TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(tasks, "TASKSETS_FILE", str(tmp_path / "tasksets.toml"))
    monkeypatch.setattr(goal, "evaluate", fake_evaluate)
    monkeypatch.setattr(goal, "RETRY_BACKOFF_S", 0.2)
    monkeypatch.delenv(prompts.ENV, raising=False)
    for k, v in {"PWS_TARGETS_ROOT": tmp_path / "targets", "PWS_ENVS_ROOT": tmp_path / "envs",
                 "PWS_CACHE": tmp_path / "cache", "PWS_PI_BIN": pi, "FAKE_PI_PLAN": "improve",
                 "PWS_API_BASE": "http://127.0.0.1:9/v1", "PWS_API_KEY": "sk-test",
                 "FAKE_PI_LOG": tmp_path / "pi.json"}.items():
        monkeypatch.setenv(k, str(v))
    return tmp_path


def run_toy(toy, *extra):
    out = str(toy / "runs")
    assert cli.main(["run", "toy", "--model", "gpt-6.2-sol", "--out", out, "--sandbox", "none", *extra]) == 0
    with open(os.path.join(out, "runs.jsonl")) as f:
        recs = [json.loads(line) for line in f]
    with open(toy / "pi.json") as f:
        return recs, json.load(f)


def test_whole_run_against_a_fake_pi(toy, capsys):
    """`pws run toy --model M` with no prompt directory and no arm: setup, the session (tools, reminder,
    DONE), the three checks, the record, and `pws score` on it."""
    recs, pi = run_toy(toy)
    rec = recs[0]
    # what Pi was started with: one RPC session, our extension alone, the model's level, a key only Pi's own
    argv = pi["argv"]
    assert argv[:2] == ["--mode", "rpc"] and argv[argv.index("-e") + 1] == goal.EXT_PATH and "--no-extensions" in argv
    assert os.path.isfile(goal.EXT_PATH) and argv[argv.index("--thinking") + 1] == "medium"
    assert argv[argv.index("--provider") + 1] == PROVIDER and argv[argv.index("--model") + 1] == "gpt-6.2-sol"
    assert pi["key"] == "sk-test" and pi["models"]["providers"][PROVIDER]["models"][0]["contextWindow"] == 1050000
    # the session: the default task message, then one reminder, answered DONE
    assert len(pi["prompts"]) == 2 and "example/toy" in pi["prompts"][0] and "pkg/mod.py" in pi["prompts"][0]
    assert pi["prompts"][1] == rec["reminders"][0]["message"] and "DONE" in pi["prompts"][1]
    assert rec["reminders"][0]["reply_done"] is True and rec["stopped_by"] == "agent_done"
    # the tools, in the order the fake agent used them
    tools = [(name, text.splitlines()[0]) for name, _, text in pi["tools"]]
    assert [t[0] for t in tools] == ["watch", "measure", "measure", "submit", "measure", "submit", "submit"]
    assert tools[0][1].startswith("Time: 0.0 min used, 60.0 min left of 60") and "$5.00 left of $5.00" in tools[0][1]
    assert tools[1][1] == "HTTP 403"                                    # no token, no tool
    assert tools[2][1] == "Snapshot 1" and "ratio: 0.5000" in pi["tools"][2][2]
    assert "project tests: passed" in pi["tools"][2][2] and "pkg/other.py" in pi["tools"][2][2]
    assert tools[3][1].startswith("Submitted: snapshot 1")
    assert "rejected this state (semantic" in pi["tools"][4][2] and "can be submitted: no" in pi["tools"][4][2]
    assert tools[5][1].startswith("Not submitted: snapshot 2 was rejected by the evaluator")
    assert tools[6][1].startswith("Not submitted: snapshot 9 does not exist")
    # the record: loop.run's shape plus measures, submits, reminders; scored by the three checks after the session
    assert (rec["task"], rec["arm"], rec["model"], rec["seed"]) == ("toy", "goal", "gpt-6.2-sol", 1)
    assert rec["submitted_snapshot"] == 1 and rec["score"] == 2.0 and "error" not in rec
    assert [c["ratio"] for c in rec["rescores"]] == [0.5] * 3 and all(c["valid"] for c in rec["rescores"])
    assert [m["snapshot"] for m in rec["measures"]] == [1, 2] and rec["measures"][1]["gate"] == "semantic"
    assert [s["accepted"] for s in rec["submits"]] == [True, False, False]
    assert rec["tests_baseline"]["rc"] == 0 and rec["measures"][0]["tests"]["ok"]
    assert "-SPEED = 1\n+SPEED = 2\n" in rec["patch"] and "other.py" not in rec["patch"]
    # two assistant messages (1000 + 500 cached in, 100 out; 1200 + 1000 cached in, 10 out) at list price
    r = rates_for("gpt-6.2-sol")
    want = (2200 * r.input + 1500 * r.cached_input + 110 * r.output) / 1e6
    assert rec["cost_usd"] == pytest.approx(want) and rec["turns"] == 2 and rec["tool_calls"] == 7
    assert rec["max_cost_usd"] == 5.0 and rec["max_wall_s"] == 3600 and rec["effort"] == "medium"
    # the agent's tree is gone, Pi's events are kept
    assert not os.path.exists(toy / "runs" / "work" / "toy__goal__gpt-6.2-sol__seed1")
    assert os.path.getsize(toy / "runs" / "goal" / "toy__goal__gpt-6.2-sol__seed1" / "events.jsonl") > 0
    # the same command again skips the finished run; `pws score` scores the record as it is
    capsys.readouterr()
    assert len(run_toy(toy)[0]) == 1 and "skip toy seed 1" in capsys.readouterr().out
    assert cli.main(["score", "--set", "toy", str(toy / "runs" / "runs.jsonl")]) == 0
    assert "| gpt-6.2-sol | 0.50 (0.50 to 0.50) | 2.00 | 1 |" in capsys.readouterr().out


def test_money_cap_kills_the_session_and_takes_the_best_measured_snapshot(toy, monkeypatch):
    monkeypatch.setenv("FAKE_PI_PLAN", "cut")
    t0 = time.monotonic()
    rec = run_toy(toy)[0][0]
    assert time.monotonic() - t0 < 30                      # killed at the cap, not when the fake Pi wakes up
    assert rec["stopped_by"] == "cost_cap" and rec["cost_usd"] >= 5.0  # the partial response is paid for
    assert rec["submits"][-1]["auto"] and rec["submits"][-1]["snapshot"] == 3 and rec["submitted_snapshot"] == 3
    assert rec["score"] == 4.0 and "+SPEED = 4" in rec["patch"] and "error" not in rec


def test_time_cap_kills_the_session(toy, monkeypatch):
    monkeypatch.setenv("FAKE_PI_PLAN", "stall")
    t0 = time.monotonic()
    rec = run_toy(toy, "--max-wall", "3")[0][0]
    assert time.monotonic() - t0 < 30                      # killed at the cap, not when the fake Pi wakes up
    assert rec["stopped_by"] == "wall_cap" and rec["max_wall_s"] == 3 and rec["run_clock_s"] >= 3
    assert rec["submitted_snapshot"] is None and rec["score"] == 1.0 and "eval_failed" not in rec


def test_provider_error_is_retried_in_the_same_session(toy, monkeypatch):
    monkeypatch.setenv("FAKE_PI_PLAN", "provider_error")
    recs, pi = run_toy(toy, "--effort", "low", "--max-cost", "0")
    rec = recs[0]
    assert pi["prompts"][1] == prompts.GOAL_RETRY and len(pi["prompts"]) == 3
    assert [x["err"] for x in rec["provider_retries"]] == ["503 overloaded"]
    assert rec["stopped_by"] == "agent_done" and rec["score"] == 2.0 and len(rec["reminders"]) == 1
    assert rec["effort"] == "low" and pi["argv"][pi["argv"].index("--thinking") + 1] == "low"
    assert rec["max_cost_usd"] is None and "no money limit" in pi["prompts"][2]


def test_provider_errors_in_a_row_end_the_run_after_three_retries(toy, monkeypatch):
    monkeypatch.setenv("FAKE_PI_PLAN", "always_error")
    monkeypatch.setattr(goal, "RETRY_BACKOFF_S", 0)
    recs, pi = run_toy(toy)
    assert len(pi["prompts"]) == 1 + goal.MAX_PROVIDER_ERRORS and pi["prompts"][1:] == [prompts.GOAL_RETRY] * 3
    assert recs[0]["stopped_by"] == "provider_error" and "503 overloaded" in recs[0]["error"]
    assert recs[0]["score"] == 1.0 and recs[0]["cost_usd"] > 0


def test_authentication_error_is_not_retried(toy, monkeypatch):
    monkeypatch.setenv("FAKE_PI_PLAN", "auth_error")
    recs, pi = run_toy(toy)
    assert len(pi["prompts"]) == 1 and recs[0]["stopped_by"] == "provider_error"
    assert len(recs[0]["provider_retries"]) == 1 and "401" in recs[0]["error"]


def test_project_tests_are_cut_at_the_time_limit(tmp_path, monkeypatch):
    r = bare_run(tmp_path)
    r.eval_dir, r.import_root = str(tmp_path), "."
    r.test_cmd = [sys.executable, "-c", "import time; time.sleep(30)"]
    monkeypatch.setattr(goal, "TEST_TIMEOUT_S", 0.5)
    assert r.run_tests()["rc"] == 124


def test_compaction_calls_are_priced(tmp_path):
    r = bare_run(tmp_path)
    r.on_event({"type": "compaction_end", "result": {"usage": {"input": 1_000_000, "output": 0}}})
    assert r.cost == pytest.approx(2.0) and r.usage["compactions"] == 1
    r.on_event({"type": "compaction_end", "aborted": True, "result": {"usage": {"input": 1_000_000, "output": 0}}})
    assert r.cost == pytest.approx(2.0)


def test_long_prompts_cost_more_where_the_model_charges_more(tmp_path):
    from pws import pricing
    haiku = pricing.rates_for("haiku-5.5")
    assert pricing.tokens_usd(haiku, 100_000, 0, 1000) == pytest.approx((100_000 * 0.10 + 1000 * 0.50) / 1e6)
    assert pricing.tokens_usd(haiku, 100_001, 0, 1000) == pytest.approx((100_001 * 0.50 + 1000 * 2.50) / 1e6)
    r = bare_run(tmp_path)
    r.model, r.agent.rates = "claude-haiku-5-5", haiku
    u = {"input": 0, "cacheRead": 0, "cacheWrite": 200_000, "output": 0}
    assert r.usd(u)[0] == pytest.approx(5 * 1.25 * 200_000 * 0.10 / 1e6)     # the cache-write surcharge scales too


def test_session_that_fails_before_anything_is_spent_leaves_no_record(toy, monkeypatch):
    (toy / "pi").write_text("#!/bin/sh\necho 'pi: bad flag' >&2\nexit 3\n")
    with pytest.raises(SystemExit, match="before anything was spent: pi exited"):
        cli.main(["run", "toy", "--model", "gpt-6.2-sol", "--out", str(toy / "runs"), "--sandbox", "none"])
    assert not os.path.exists(toy / "runs" / "runs.jsonl")


def test_bad_reminder_template_stops_before_the_session(toy, monkeypatch):
    (toy / "prompts").mkdir()
    (toy / "prompts" / "goal_reminder.md").write_text("You have ${minutes} left.")
    with pytest.raises(SystemExit, match="unknown placeholder"):
        cli.main(["run", "toy", "--model", "gpt-6.2-sol", "--out", str(toy / "runs"), "--sandbox", "none",
                  "--prompt-dir", str(toy / "prompts")])
    assert not (toy / "pi.json").exists() and not (toy / "runs" / "runs.jsonl").exists()


def test_task_whose_base_tests_do_not_run_is_refused_at_setup(toy):
    os.remove(toy / "targets" / "toy" / "baseline" / "tests" / "test_mod.py")
    with pytest.raises(SystemExit, match="toy: the project's tests did not run on the original code"):
        cli.main(["run", "toy", "--model", "gpt-6.2-sol", "--out", str(toy / "runs"), "--sandbox", "none"])
    with pytest.raises(SystemExit, match="not set up"):
        os.remove(toy / "envs" / "toy" / "bin" / "python")
        cli.main(["run", "toy", "--model", "gpt-6.2-sol", "--out", str(toy / "runs"), "--sandbox", "none"])


def test_score_leaves_out_runs_the_evaluator_failed_on(tmp_path, capsys):
    import argparse
    import csv
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results",
                           "pws_runs.csv")) as f:
        rows = [{**r, "seed": int(r["seed"]), "score": float(r["score"])} for r in csv.DictReader(f)]
    plain = tmp_path / "plain.json"
    plain.write_text(json.dumps(rows))
    assert cli.cmd_score(argparse.Namespace(runs=[str(plain)], set="pws", no_judge=True)) == 0
    want = capsys.readouterr().out
    failed = {**rows[0], "score": 1000.0, "eval_failed": True, "error": "final checks failed on the evaluator's side"}
    mixed = tmp_path / "mixed.json"
    mixed.write_text(json.dumps([failed] + rows[1:]))
    cli.cmd_score(argparse.Namespace(runs=[str(mixed)], set="pws", no_judge=True))
    got = capsys.readouterr()
    assert "left out: " + rows[0]["task"] in got.err and "1000" not in got.out
    mixed.write_text(json.dumps(rows + [failed]))  # beside the same run measured properly: the table is unchanged
    assert cli.cmd_score(argparse.Namespace(runs=[str(mixed)], set="pws", no_judge=True)) == 0
    assert capsys.readouterr().out == want


def test_busy_machine_gets_a_warning(monkeypatch):
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    monkeypatch.setattr(os, "getloadavg", lambda: (4.0, 0.0, 0.0))
    assert cli.busy_warning() is None                     # half the CPUs busy is still fine
    monkeypatch.setattr(os, "getloadavg", lambda: (6.5, 0.0, 0.0))
    assert "load 6.5 on 8 CPUs" in cli.busy_warning()


# ------------------------------------------------------------------------------------------- where the model is
def _no_endpoint(monkeypatch):
    for name in ("PWS_API_BASE", "PWS_API_KEY", "PWS_API_TYPE", "ANTHROPIC_API_KEY",
                 "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "OPENAI_BASE_URL", "GEMINI_API_KEY", "GEMINI_BASE_URL",
                 "GOOGLE_API_KEY", "LITELLM_API_BASE", "LITELLM_BASE_URL", "LITELLM_PROXY_API_BASE",
                 "LITELLM_API_KEY", "LITELLM_PROXY_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_BASE_URL",
                 "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "XAI_API_KEY", "XAI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)


def test_model_runs_on_its_providers_api_with_the_usual_key(monkeypatch):
    _no_endpoint(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant")
    monkeypatch.setenv("OPENAI_API_KEY", "oai")
    monkeypatch.setenv("GOOGLE_API_KEY", "goo")
    claude = PiAgent("opus-5.5", rates_for("opus-5.5"))
    claude.binary = "pi"
    claude.check()
    mod = claude.models_json()["providers"][PROVIDER]
    # the short name is the published one; the provider's API gets its own id
    assert (mod["api"], mod["baseUrl"], mod["models"][0]["id"]) == (
        "anthropic-messages", "https://api.anthropic.com", "claude-opus-5-5")
    assert claude.api_key == "ant" and claude.model == "opus-5.5"
    argv = claude.argv("f")
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5"
    # a request format left over from a gateway setup does not change a provider's own format
    monkeypatch.setenv("PWS_API_TYPE", "openai-responses")
    assert PiAgent("opus-5.5", rates_for("opus-5.5")).api_type == "anthropic-messages"
    monkeypatch.delenv("PWS_API_TYPE")
    gpt = PiAgent("gpt-6.2-sol", rates_for("gpt-6.2-sol"))
    assert (gpt.api_type, gpt.base_url, gpt.api_key) == ("openai-responses", "https://api.openai.com/v1", "oai")
    gemini = PiAgent("gemini-4-neon", rates_for("gemini-4-neon"))
    assert gemini.api_type == "google-generative-ai" and gemini.api_key == "goo"
    monkeypatch.setenv("OPENAI_BASE_URL", "https://proxy.example/v1/")
    assert PiAgent("gpt-6.2-sol", rates_for("gpt-6.2-sol")).base_url == "https://proxy.example/v1"


def test_a_gateway_setting_wins_and_sends_the_model_name_unchanged(monkeypatch):
    _no_endpoint(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant")
    monkeypatch.setenv("PWS_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("PWS_API_KEY", "gw")
    agent = PiAgent("opus-5.5", rates_for("opus-5.5"))
    assert (agent.api_type, agent.base_url, agent.api_key, agent.model_id) == (
        "openai-completions", "http://127.0.0.1:1/v1", "gw", "opus-5.5")


def test_litellm_proxy_takes_every_model_but_yields_to_the_explicit_gateway(monkeypatch):
    _no_endpoint(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant")
    monkeypatch.setenv("LITELLM_API_KEY", "ll")
    alone = PiAgent("opus-5.5", rates_for("opus-5.5"))  # a key with no address is not a proxy
    assert alone.source == "the provider's API" and alone.api_key == "ant"
    monkeypatch.setenv("LITELLM_API_BASE", "http://127.0.0.1:4000/")
    for model in ("opus-5.5", "glm-5.3-flash"):
        agent = PiAgent(model, rates_for(model))
        agent.binary = "pi"
        agent.check()
        assert (agent.api_type, agent.base_url, agent.api_key, agent.model_id, agent.source) == (
            "openai-completions", "http://127.0.0.1:4000", "ll", model, "the LiteLLM proxy")
    monkeypatch.setenv("PWS_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("PWS_API_KEY", "gw")
    assert PiAgent("opus-5.5", rates_for("opus-5.5")).api_key == "gw"


def test_openrouter_serves_a_model_whose_provider_has_no_key(monkeypatch):
    _no_endpoint(monkeypatch)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or")
    monkeypatch.setenv("OPENAI_API_KEY", "oai")
    for model in ("opus-5.5", "glm-5.3-flash"):  # no Anthropic key; no provider known
        agent = PiAgent(model, rates_for(model))
        assert (agent.base_url, agent.api_key, agent.model_id, agent.source, agent.api_type) == (
            "https://openrouter.ai/api/v1", "or", model, "OpenRouter", "openai-completions")
    assert PiAgent("gpt-6.2-sol", rates_for("gpt-6.2-sol")).source == "the provider's API"  # its own key comes first
    routed = PiAgent("openai/gpt-6.2-sol", rates_for("gpt-6.2-sol"))  # OpenRouter's form of the id goes there as is
    assert (routed.source, routed.model_id, routed.api_key) == ("OpenRouter", "openai/gpt-6.2-sol", "or")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds")
    deepseek = PiAgent("deepseek-v4.1-flash", rates_for("deepseek-v4.1-flash"))
    assert (deepseek.base_url, deepseek.api_key) == ("https://api.deepseek.com", "ds")


def test_missing_key_names_the_variables_to_set(monkeypatch):
    _no_endpoint(monkeypatch)
    agent = PiAgent("sonnet-5.5", rates_for("sonnet-5.5"))
    agent.binary = "pi"
    with pytest.raises(SystemExit, match=r"ANTHROPIC_API_KEY \(the model's own provider\), OPENROUTER_API_KEY.*\.env"):
        agent.check()
    other = PiAgent("glm-5.3-flash", rates_for("glm-5.3-flash"))
    other.binary = "pi"
    with pytest.raises(SystemExit, match="Set one of: OPENROUTER_API_KEY, LITELLM_API_BASE"):
        other.check()
    monkeypatch.setenv("PWS_API_BASE", "http://127.0.0.1:1/v1")  # half a gateway setting
    half = PiAgent("sonnet-5.5", rates_for("sonnet-5.5"))
    half.binary = "pi"
    with pytest.raises(SystemExit, match="set both PWS_API_BASE and PWS_API_KEY"):
        half.check()


def test_env_file_fills_only_what_is_not_set(tmp_path, monkeypatch):
    _no_endpoint(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "from-shell")
    (tmp_path / ".env").write_text("# keys\nANTHROPIC_API_KEY=\"from file\"\nexport GEMINI_API_KEY=g=1\n"
                                   "OPENAI_API_KEY=from-file\nnot a line\nXAI_API_KEY=x#1  # my key\n")
    monkeypatch.chdir(tmp_path)
    cli.load_env_file()
    assert os.environ["ANTHROPIC_API_KEY"] == "from file" and os.environ["GEMINI_API_KEY"] == "g=1"
    assert os.environ["OPENAI_API_KEY"] == "from-shell" and os.environ["XAI_API_KEY"] == "x#1"
    for name in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        del os.environ[name]
    monkeypatch.delenv("PWS_PROMPT_DIR", raising=False)
    (tmp_path / ".env").write_text(f"PWS_PROMPT_DIR={tmp_path}\n")
    seen = {}
    monkeypatch.setattr(cli.harbor_export, "run", lambda a: seen.update(prompt_dir=a.prompt_dir) or 0)
    try:  # an option whose default is read from the environment sees the file's value
        assert cli.main(["harbor-export", "pws", "--out", str(tmp_path / "out")]) == 0
        assert seen["prompt_dir"] == str(tmp_path)
    finally:
        os.environ.pop("PWS_PROMPT_DIR", None)


def test_the_default_harness_sends_the_providers_model_id(toy, monkeypatch):
    """A whole fake-Pi run with a short Claude name and only the provider's key: Pi is started with the id the
    provider knows, and the record keeps the published name."""
    _no_endpoint(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant")
    out = str(toy / "runs")
    assert cli.main(["run", "toy", "--model", "opus-5.5", "--out", out, "--sandbox", "none"]) == 0
    with open(toy / "pi.json") as f:
        argv = json.load(f)["argv"]
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5"
    with open(os.path.join(out, "runs.jsonl")) as f:
        assert json.loads(f.readline())["model"] == "opus-5.5"


# ------------------------------------------------------------------------------------- patches from elsewhere
def toy_patch(new_first_line):
    return goal.unified_patch({"pkg/mod.py": MOD}, {"pkg/mod.py": MOD.replace("SPEED = 1\n", new_first_line, 1)})


def test_changes_from_elsewhere_are_matched_measured_and_scored(toy, capsys, monkeypatch):
    """`pws score CHANGE...`: a GitHub link, a file and a folder are each matched to their task, stored,
    applied to the base commit, measured with the project's tests and checked three times, with no agent and no key;
    then the changes and the table are printed (no judges' keys here, so the gain alone)."""
    from pws import changes
    for name in ("PWS_API_BASE", "PWS_API_KEY", "PWS_PI_BIN", "ANTHROPIC_API_KEY",
                 "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    asked = []
    monkeypatch.setattr(changes, "fetch_github", lambda url: (asked.append(url), ("someone/toy", toy_patch("SPEED = 4\n")))[1])
    folder, out = toy / "mine", str(toy / "runs")
    folder.mkdir()
    (folder / "anything.patch").write_text(toy_patch("SPEED = 4\nBROKEN = 1\n"))  # matched by the file it changes
    (folder / "notes.txt").write_text("ignored")
    link = "https://github.com/someone/toy/pull/7"
    args = ["score", link, str(folder), "--out", out, "--sandbox", "none", "--set", "toy"]
    assert cli.main(args) == 0 and asked == [link]
    with open(os.path.join(out, "runs.jsonl")) as f:
        good, bad = [json.loads(line) for line in f]
    assert (good["model"], good["seed"], good["score"], good["cost_usd"]) == ("my-agent", 1, 4.0, 0.0)
    assert len(good["rescores"]) == 3 and "+SPEED = 4" in good["patch"] and good["measures"][0]["tests"]["ok"]
    # a change the evaluator refuses cannot be submitted: it scores 1x with no change, as a run with no submission
    assert (bad["seed"], bad["score"], bad["patch"]) == (2, 1.0, "") and not bad["submits"][0]["accepted"]
    # what was scored is kept beside the scores, with where it came from
    assert (toy / "runs" / "diffs" / "toy" / "my-agent__seed1.patch").read_text() == toy_patch("SPEED = 4\n")
    assert (toy / "runs" / "diffs" / "toy" / "my-agent__seed1.source").read_text() == link + "\n"
    said = capsys.readouterr()
    assert "| toy | 1 | 4.000 | not judged |" in said.out and "| my-agent |" in said.out
    assert "not submitted, so 1x" in said.out and "not judged: set ANTHROPIC_API_KEY" in said.err
    assert "--sandbox none: the project's tests run the changed code" in said.err
    with open(os.path.join(out, "runs.jsonl")) as f:
        assert "Infinity" not in f.read()
    # the same command continues: a change is known by its diff, so nothing is measured twice ...
    assert cli.main(args) == 0 and capsys.readouterr().out.count("skip toy: this change is already") == 2
    # ... and a diff added later is a new run, whatever its file is called; an empty diff is a change of nothing
    (folder / "aaa.patch").write_text(toy_patch("SPEED = 2\n"))
    (folder / "toy.patch").write_text("")
    assert cli.main(args) == 0
    with open(os.path.join(out, "runs.jsonl")) as f:
        recs = [json.loads(line) for line in f]
    assert [(r["seed"], r["score"]) for r in recs] == [(1, 4.0), (2, 1.0), (3, 2.0), (4, 1.0)]
    assert recs[3]["measures"] == [] and "eval_failed" not in recs[3]
    capsys.readouterr()
    # a task this machine has not got is set up by the command itself
    import shutil
    shutil.rmtree(toy / "envs" / "toy")
    made = []
    monkeypatch.setattr("pws.setup_task.setup", lambda slug: (made.append(slug), os.makedirs(
        toy / "envs" / "toy" / "bin"), os.symlink(os.path.realpath(sys.executable), toy / "envs" / "toy" / "bin" / "python")))
    assert cli.main(args) == 0 and made == ["toy"] and "setting up toy" in capsys.readouterr().out
    stale = toy / "stale.patch"
    stale.write_text(toy_patch("SPEED = 4\n").replace("-SPEED = 1", "-SPEED = 7"))
    # changes scored under another name in the same folder do not get in the way of this name's table
    assert cli.main(["score", str(folder / "aaa.patch"), "--model", "second", "--out", out, "--sandbox", "none",
                     "--set", "toy"]) == 0
    said = capsys.readouterr().out
    assert "| second |" in said and "| my-agent |" not in said and "| toy | 1 | 2.000 |" in said
    assert sorted(os.listdir(toy / "runs" / "diffs" / "toy"))[-2:] == ["second__seed1.patch", "second__seed1.source"]
    # with the judges' keys set, only this name's changes are sent to them
    asked_for = []
    monkeypatch.setattr("pws.acceptance.run.accept", lambda files, models: asked_for.append(models) or 0)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert cli.main(["score", str(folder / "aaa.patch"), "--model", "second", "--out", out, "--sandbox", "none",
                     "--set", "toy"]) == 0 and asked_for == [{"second"}]
    capsys.readouterr()
    fresh = toy / "fresh.patch"
    fresh.write_text(toy_patch("SPEED = 8\n"))
    # a diff that does not apply stops the command before anything is measured, the good one included
    with pytest.raises(SystemExit, match="stale.patch: does not apply to the task's base commit"):
        cli.main(["score", str(fresh), str(stale), "--model", "other", "--out", out, "--sandbox", "none", "--set", "toy"])
    with open(os.path.join(out, "runs.jsonl")) as f:
        assert "other" not in f.read()


def test_a_measurement_refused_for_noise_is_not_the_changes_result(toy, capsys, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(goal, "evaluate", lambda *a, **k: {"valid": False, "ratio": None, "gate": "noise",
                                                           "detail": "spread", "iqr_rel": 0.5})
    change = toy / "toy.patch"
    change.write_text(toy_patch("SPEED = 4\n"))
    out = str(toy / "runs")
    assert cli.main(["score", str(change), "--out", out, "--sandbox", "none", "--set", "toy"]) == 0
    with open(os.path.join(out, "runs.jsonl")) as f:
        rec = json.loads(f.readline())
    assert rec["eval_failed"] is True and "not the change's (noise)" in rec["error"]
    said = capsys.readouterr()
    assert "not counted" in said.out and "left out: toy my-agent seed 1" in said.err
    # the same command measures it again, as seed 2, once the machine is quiet
    monkeypatch.setattr(goal, "evaluate", fake_evaluate)
    assert cli.main(["score", str(change), "--out", out, "--sandbox", "none", "--set", "toy"]) == 0
    assert "| toy | 2 | 4.000 |" in capsys.readouterr().out
    # a gate the change's own process raised is the change's result: 1x, counted, and not measured again
    monkeypatch.setattr(goal, "evaluate", lambda *a, **k: {"valid": False, "ratio": None, "iqr_rel": None,
                                                           "gate": "config_census_inactive",
                                                           "detail": "BW0: shim did not count"})
    change.write_text(toy_patch("SPEED = 2\n"))
    assert cli.main(["score", str(change), "--out", out, "--sandbox", "none", "--set", "toy"]) == 0
    with open(os.path.join(out, "runs.jsonl")) as f:
        rec = json.loads(f.readlines()[-1])
    assert (rec["seed"], rec["score"]) == (3, 1.0) and "eval_failed" not in rec


def test_a_diff_keeps_its_line_endings(tmp_path, monkeypatch):
    from pws import changes
    monkeypatch.setattr(changes, "cards", lambda: {"toy": {"repo": "o/toy", "target_files": ["a.py"]}})
    (tmp_path / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    diff = b"--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n-x = 1\r\n+x = 3\r\n y = 2\r\n"
    (tmp_path / "toy.patch").write_bytes(diff)
    (found,) = changes.collect([str(tmp_path / "toy.patch")], None)
    assert found[2].encode() == diff and changes.apply(found[2], str(tmp_path), ["a.py"], check=True) == ""
    assert "patch failed" in changes.apply(found[2].replace("\r", ""), str(tmp_path), ["a.py"], check=True)
    # only the scored files are applied: a binary file or a file that moved on elsewhere in the diff does not matter
    rest = "diff --git a/logo.png b/logo.png\nBinary files a/logo.png and b/logo.png differ\n" \
           "--- a/NEWS\n+++ b/NEWS\n@@ -1 +1 @@\n-old\n+new\n"
    assert changes.apply(found[2] + rest, str(tmp_path), ["a.py"]) == ""
    assert (tmp_path / "a.py").read_bytes() == b"x = 3\r\ny = 2\r\n"


def test_a_change_is_matched_to_its_task_or_refused_with_the_reason(toy, monkeypatch):
    from pws import changes
    known = {"a": {"repo": "o/p", "target_files": ["x.py"]}, "b": {"repo": "o/p", "target_files": ["x.py"]},
             "c": {"repo": "o/q", "target_files": ["y.py"]}}
    diff = "--- a/y.py\n+++ b/y.py\n@@ -1 +1 @@\n-1\n+2\n"
    assert changes.task_of(diff, "o/q", known, "w") == "c" and changes.task_of(diff, "fork/q", known, "w") == "c"
    assert changes.task_of(diff, None, known, "w") == "c"
    with pytest.raises(SystemExit, match="more than one task .a, b.. Say which with --task"):
        changes.task_of(diff.replace("y.py", "x.py"), "o/p", known, "w")
    with pytest.raises(SystemExit, match="no task is built on o/zzz"):
        changes.task_of(diff, "o/zzz", known, "w")
    with pytest.raises(SystemExit, match="touches none of a task's scored files"):
        changes.task_of(diff.replace("y.py", "docs.md"), "o/q", known, "w")
    for url in ("https://github.com/o/q/pull/12", "https://github.com/o/q/pull/12/files",
                "https://github.com/o/q/commit/abcdef1", "https://github.com/o/q/compare/main...me:fast"):
        assert changes.GITHUB.match(url)
    with pytest.raises(SystemExit, match="not a link this command can read"):
        changes.fetch_github("https://example.com/o/q/pull/12")
    with pytest.raises(SystemExit, match="unknown task"):
        changes.collect([], "nosuch")
    (toy / "toy.patch").write_text(diff)  # the file's name, or --task, does not replace the check of the files
    with pytest.raises(SystemExit, match="touches none of toy's scored files .pkg/mod.py."):
        changes.collect([str(toy / "toy.patch")], None)
    (toy / "empty.diff").write_text("")
    with pytest.raises(SystemExit, match="an empty diff does not say which task"):
        changes.collect([str(toy / "empty.diff")], None)
