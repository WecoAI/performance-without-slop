import hashlib
import json
import os

import pytest

from pws import scoring
from pws.evaluate import parse
from pws.paths import EVALUATOR_DIR as EVALUATOR, TASKS_DIR
from pws.tasks import load_card, load_task, taskset


def test_taskset_has_20_complete_tasks():
    slugs = taskset("pws")
    assert len(slugs) == 20 == len(set(slugs))
    for s in slugs:
        t, c = load_task(s), load_card(s)
        assert t["base_sha"] == c["base_sha"]
        assert c["target_files"] == t["target_files"]
        for fn in ("card/workload.py", "card/FREEZE.json", "merged_pr.diff", "requirements.txt"):
            assert os.path.exists(os.path.join(TASKS_DIR, s, fn)), (s, fn)
        assert not os.path.exists(os.path.join(TASKS_DIR, s, "card", "instructions.txt"))  # prompts are not published
        assert "summary" not in t
        assert t["merged_pr_gain_x"] > 1 and t["licence"]


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def test_full_set_is_frozen():
    """PWS-Full: 145 tasks, the 20 a subset; every card's FREEZE.json passed and pins the files shipped here
    (the hash part of `--mode replay`)."""
    full = taskset("pws-full")
    assert len(full) == 145 == len(set(full)) and set(taskset("pws")) <= set(full)
    assert sorted(full) == sorted(d for d in os.listdir(TASKS_DIR) if os.path.isdir(os.path.join(TASKS_DIR, d)))  # a folder per task, and tasks/README.md
    for s in full:
        t, c = load_task(s), load_card(s)
        assert t["base_sha"] == c["base_sha"] and t["target_files"] == c["target_files"], s
        assert t["merged_pr_gain_x"] > 1 and t["licence"], s
        for fn in ("merged_pr.diff", "requirements.txt", "card/workload.py", "README.md"):
            assert os.path.exists(os.path.join(TASKS_DIR, s, fn)), (s, fn)
        with open(os.path.join(TASKS_DIR, s, "README.md")) as f:
            readme = f.read()
        assert t["pr_url"] in readme and f"**Licence:** {t['licence']}" in readme, s
        assert any(fn.upper().startswith(("LICENSE", "COPYING")) for fn in os.listdir(os.path.join(TASKS_DIR, s))), s
        card = os.path.join(TASKS_DIR, s, "card")
        with open(os.path.join(card, "FREEZE.json")) as f:
            fr = json.load(f)
        assert fr["status"] == "PASS" and fr["card"] == f"tasks/{s}/card", s
        files = sorted(fn for fn in os.listdir(card) if fn != "FREEZE.json")
        assert "instructions.txt" not in files and "SELFTEST.json" not in files, s
        assert fr["freeze"]["card_sha256"] == {fn: _sha(os.path.join(card, fn)) for fn in files}, s
        assert fr["freeze"]["python"] == c["python"], s
        for name, h in fr["freeze"]["harness_sha256"].items():
            own = os.path.join(EVALUATOR, "census", name)
            path = own if t["evaluator"] == "census" and os.path.exists(own) else os.path.join(EVALUATOR, name)
            assert _sha(path) == h, (s, name)


def test_share_and_bootstrap():
    assert scoring.share(1.0, 2.0) == 0.0
    assert scoring.share(4.0, 2.0) == pytest.approx(2.0)  # no cap
    assert scoring.share(0.5, 2.0) == 0.0                 # a slower change counts as no gain
    lo, hi = scoring.bootstrap([[1.0, 1.0], [1.0]], draws=200)
    assert lo == hi == 1.0
    lo, hi = scoring.bootstrap([[0.0, 2.0], [1.0, 1.0]], draws=2000)
    assert 0.0 <= lo < 1.0 < hi <= 2.0
    runs = [{"model": "m", "task": "a", "score": 4.0}, {"model": "m", "task": "a", "score": 1.0},
            {"model": "m", "task": "b", "score": 2.0}]
    s = scoring.model_scores(runs, ["a", "b"], {"a": 2.0, "b": 4.0}, draws=100)["m"]
    assert s["gain"] == pytest.approx((1.0 + 0.5) / 2)


def test_run_score():
    assert scoring.run_score([]) == 1.0
    assert scoring.run_score([{"valid": True, "ratio": 0.5}]) == 1.0  # one passing check is not enough
    assert scoring.run_score([{"valid": True, "ratio": 0.5}, {"valid": True, "ratio": 0.25},
                              {"valid": False, "ratio": None}]) == pytest.approx(1 / 0.375)
    assert scoring.run_score([{"valid": True, "ratio": 1.2}, {"valid": True, "ratio": 1.1}]) == 1.0


def test_geomean_and_complete_set():
    tasks = ["a", "b"]
    runs = [{"model": "m", "task": "a", "score": 2.0}, {"model": "m", "task": "b", "score": 8.0}]
    assert scoring.model_scores(runs, tasks)["m"]["score"] == pytest.approx(4.0)
    with pytest.raises(ValueError):
        scoring.model_scores(runs[:1], tasks)


def test_parse_lines():
    ok = "pb_eval: PASS kind=wall pairs=9 baseline_ms=10 candidate_ms=5 iqr_rel=0.01 core=2\nm_ratio: 0.5\n"
    assert parse(ok, 0, "m_ratio", None, "pb_eval")["ratio"] == 0.5
    assert parse(ok + "m_ratio: 0.1\n", 0, "m_ratio", None, "pb_eval")["gate"] == "metric_lines"
    rej = "pb_eval: REJECTED gate=semantic detail=output differs"
    assert parse(rej, 1, "m_ratio", None, "pb_eval")["gate"] == "semantic"
    census = "pb_eval: PASS kind=peak_memory_bytes baseline_score=100.0 candidate_score=20.0\nm: 20.0\n"
    assert parse(census, 0, "m", {"candidate_score": 20.0, "baseline_score": 100.0}, "census")["ratio"] == 0.2


def test_score_reproduces_shipped_results(capsys):
    """`pws score` on the shipped run scores gives the shipped table (interval ends are not compared)."""
    from pws import cli
    results = os.path.join(os.path.dirname(TASKS_DIR), "results")
    with open(os.path.join(results, "pws.json")) as f:
        want = json.load(f)["models"]
    assert cli.main(["score", os.path.join(results, "pws_runs.csv")]) == 0
    got, cols = {}, None
    for line in capsys.readouterr().out.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells[0] == "Model":
            cols = cells
        elif cells[0] in want:
            row = dict(zip(cols, cells))
            got[cells[0]] = (float(row["Mergeable Score (95% interval)"].split()[0])
                             if "Mergeable Score (95% interval)" in row else None,
                             float(row["Performance gain alone (95% interval)"].split()[0]), float(row["Score (x)"]))
    assert got == {m: (v.get("mergeable_score"), v["performance_gain_alone"], v["score_x"]) for m, v in want.items()}


def test_setup_uses_the_pytorch_cpu_index_for_cpu_pins(tmp_path, monkeypatch):
    """PyPI has no `+cpu` build: a requirements.txt that pins one is installed with PyTorch's CPU index as well."""
    from pws import setup_task
    calls = []
    monkeypatch.setattr(setup_task, "_run", lambda cmd, **kw: calls.append((cmd, kw)))
    monkeypatch.setattr(setup_task, "uv_bin", lambda: "uv")
    monkeypatch.setattr(setup_task, "envs_root", lambda: str(tmp_path))
    monkeypatch.setattr(setup_task, "task_python", lambda slug: str(tmp_path / slug / "bin" / "python"))
    setup_task.build_env("opengeos__segment-geospatial__samgeo3_save_masks")
    env = calls[-1][1]["env"]
    assert env["UV_EXTRA_INDEX_URL"] == setup_task.TORCH_CPU and env["UV_INDEX_STRATEGY"] == "unsafe-best-match"
    setup_task.build_env("maroba__findiff__findiff_apply_to_array")
    assert calls[-1][1]["env"] is None


def test_setup_of_a_set_continues_past_a_failed_task(monkeypatch, capsys):
    import subprocess
    from pws import cli, setup_task
    slugs, done = taskset("pws")[:3], []

    def setup(slug, force=False):
        if slug == slugs[1]:
            raise subprocess.CalledProcessError(1, ["uv"])
        done.append(slug)
    monkeypatch.setattr(setup_task, "setup", setup)
    monkeypatch.setattr(cli, "resolve", lambda target: slugs)
    assert cli.main(["setup", "pws"]) == 1
    assert done == [slugs[0], slugs[2]]
    assert f"1 of 3 tasks were not set up: {slugs[1]}" in capsys.readouterr().err


def test_eval_before_setup_says_what_to_run(tmp_path, monkeypatch):
    from pws import cli
    monkeypatch.setenv("PWS_TARGETS_ROOT", str(tmp_path))
    with pytest.raises(SystemExit, match="pws setup maroba__findiff__findiff_apply_to_array"):
        cli.main(["eval", "maroba__findiff__findiff_apply_to_array"])
