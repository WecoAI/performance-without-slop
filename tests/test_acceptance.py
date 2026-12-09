import csv
import json
import math
import os
import statistics
import subprocess
from collections import defaultdict

import pytest

from pws import acceptance, cli, scoring
from pws.acceptance import judge_input, judges
from pws.acceptance import run as accept_run
from pws.paths import REPO_ROOT
from pws.tasks import load_task, taskset

RESULTS = os.path.join(REPO_ROOT, "results")
TASK = "maroba__findiff__findiff_apply_to_array"


def _csv(name):
    with open(os.path.join(RESULTS, name), newline="") as f:
        return list(csv.DictReader(f))


def _judged():
    """{(model, task, seed): {item: mean of the two judges}} from the published judgments."""
    by = defaultdict(dict)
    for r in _csv("pws_judgments.csv"):
        by[(r["model"], r["task"], r["seed"])][r["judge"]] = r
    out = {}
    for k, v in by.items():
        assert set(v) == {"sonnet", "neon"}, k
        out[k] = {it: statistics.mean(float(v[j][it]) for j in v) for it in judges.SCORES}
    return out


def test_predictor_covers_the_main_set():
    p = acceptance.predictor()
    assert set(p["tasks"]) == set(taskset("pws"))
    assert p["features"] == ["V3", "V4", "C1", "C3"] and set(p["judges"].values()) == set(judges.JUDGES.values())
    assert not acceptance.has_task("wolph__numpy-stl__base_is_closed")
    assert acceptance.p_accept("wolph__numpy-stl__base_is_closed", 2, 2) is None


def test_task_items_are_the_means_of_the_published_judgments():
    per_task = defaultdict(lambda: defaultdict(list))
    for (_, task, _), sc in _judged().items():
        for it in ("V3", "V4"):
            per_task[task][it].append(sc[it])
    p = acceptance.predictor()["tasks"]
    assert set(per_task) == set(p)
    for t, d in per_task.items():
        assert statistics.mean(d["V3"]) == pytest.approx(p[t]["V3"], abs=1e-12), t
        assert statistics.mean(d["V4"]) == pytest.approx(p[t]["V4"], abs=1e-12), t
        assert len(d["V3"]) == p[t]["judged_changes"], t


def test_p_accept_reproduces_the_published_runs():
    judged = _judged()
    rows = _csv("pws_runs.csv")
    n = 0
    for r in rows:
        key = (r["model"], r["task"], r["seed"])
        if key in judged:
            sc = judged[key]
            assert acceptance.p_accept(r["task"], sc["C1"], sc["C3"]) == pytest.approx(float(r["p_accept"]), abs=6e-7)
            n += 1
        elif float(r["score"]) > 1:  # the one run that gains only on the cards (1.0008x), never judged: P = 1
            assert float(r["p_accept"]) == 1.0 and float(r["score"]) < 1.001, key
        else:
            assert r["p_accept"] == "", key
    assert n == len(judged) == 1024


def test_score_reproduces_the_published_mergeable_scores():
    with open(os.path.join(RESULTS, "pws.json")) as f:
        published = json.load(f)["models"]
    runs = _csv("pws_runs.csv")
    tasks = taskset("pws")
    got = scoring.model_scores(runs, tasks, {t: load_task(t)["merged_pr_gain_x"] for t in tasks}, draws=200)
    for m, v in published.items():
        assert round(got[m]["mergeable"], 2) == v["mergeable_score"], m
        assert round(got[m]["gain"], 2) == v["performance_gain_alone"], m


def test_mergeable_score_needs_p_accept_for_every_run_with_a_gain():
    runs = [{"model": "m", "task": "a", "score": 4.0, "p_accept": 0.5},
            {"model": "m", "task": "a", "score": 1.0},                       # 1x: no P(accept) needed
            {"model": "m", "task": "b", "score": 2.0, "p_accept": "0.25"}]
    s = scoring.model_scores(runs, ["a", "b"], {"a": 2.0, "b": 4.0}, draws=100)["m"]
    assert s["mergeable"] == pytest.approx(((0.5 * 2 + 0) / 2 + 0.25 * 0.5) / 2)
    assert s["gain"] == pytest.approx((1.0 + 0.5) / 2)
    assert "Mergeable Score" in scoring.markdown({"m": s}, 2)
    runs[2].pop("p_accept")
    s = scoring.model_scores(runs, ["a", "b"], {"a": 2.0, "b": 4.0}, draws=100)["m"]
    assert "mergeable" not in s and s["mergeable_missing"] == [("b", 0)]
    assert "Mergeable Score" not in scoring.markdown({"m": s}, 2)
    # nothing was judged and one model has no gain at all: its 0 is not shown beside unjudged models with gains
    flat = [{"model": "flat", "task": "a", "score": 1.0},
            {"model": "flat", "task": "b", "score": 1.02, "patch": "", "p_accept": 1.0}]  # noise on unchanged code
    bare = [{k: v for k, v in r.items() if k != "p_accept"} for r in runs]
    both = scoring.model_scores(bare + flat, ["a", "b"], {"a": 2.0, "b": 4.0}, draws=100)
    assert both["flat"]["mergeable"] < 0.01 and not both["flat"]["judged"]
    table = scoring.markdown(both, 2)
    assert "Mergeable Score" not in table and table.index("| m |") < table.index("| flat |")
    for bad in ("1.2", "nan", -0.1):
        runs[2]["p_accept"] = bad
        with pytest.raises(ValueError, match="p_accept must be a probability from 0 to 1"):
            scoring.model_scores(runs, ["a", "b"], {"a": 2.0, "b": 4.0}, draws=100)


# ---- the judges' input
def _repo(tmp_path, files):
    d = tmp_path / "baseline"
    d.mkdir()
    for rel, text in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode() if isinstance(text, str) else text)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "base"]):
        subprocess.run(["git", "-C", str(d)] + cmd, check=True, env=env)
    return str(d)


PATCH = """diff --git a/findiff/findiff.py b/findiff/findiff.py
--- a/findiff/findiff.py
+++ b/findiff/findiff.py
@@ -1,3 +1,3 @@
 def apply_to_array(x):
-    return [v * 2 for v in x]
+    return list(map(lambda v: v * 2, x))
 # end
diff --git a/tests/test_findiff.py b/tests/test_findiff.py
new file mode 100644
--- /dev/null
+++ b/tests/test_findiff.py
@@ -0,0 +1 @@
+assert True
"""


def test_judge_input(tmp_path):
    readme = "# findiff\r\n" + "x" * 5000
    tree = _repo(tmp_path, {"README.md": readme, "docs/README.rst": "not this one",
                            "findiff/findiff.py": "def apply_to_array(x):\n    return [v * 2 for v in x]\n# end\n"})
    text, info = judge_input.build(TASK, load_task(TASK), PATCH, 1.23456, tree)
    assert text.startswith(judge_input.PREAMBLE + "\n<<<BEGIN RUBRIC>>>\n")
    assert "<<<BEGIN TITLE>>>\nperf: speed up _FinDiffBase.apply_to_array (1.23x on the project's workload)\n" in text
    assert "in findiff/findiff.py. On the project's workload it runs 1.23x faster" in text
    assert "## Repository\nmaroba/findiff\n" in text
    assert "<<<BEGIN README>>>\n# findiff\n" + "x" * (3000 - len("# findiff\r\n")) + "\n<<<END README>>>" in text
    assert "\r" not in text
    assert "status: modified, +1 -1\n@@ -1,3 +1,3 @@" in text
    assert "diff --git a/tests/test_findiff.py b/tests/test_findiff.py\nstatus: added, +1 -0" in text
    # the before-change text of source files only: not of the new test file
    assert "FILE findiff/findiff.py (before the change; full text, 3 lines)" in text and "FILE tests/" not in text
    for word in ("benchmark", "PWS", "Pi "):
        assert word not in judges.material_of(text), word
    assert info["chars"] == len(text) and info["trims"] == []


def test_judge_input_is_trimmed_to_the_cap(tmp_path):
    big = "".join(f"line_{i} = {i}\n" for i in range(20000))
    patch = ("diff --git a/findiff/findiff.py b/findiff/findiff.py\n--- a/findiff/findiff.py\n"
             "+++ b/findiff/findiff.py\n@@ -10000,1 +10000,1 @@\n-line_9999 = 9999\n+line_9999 = 1\n")
    tree = _repo(tmp_path, {"README": "r", "findiff/findiff.py": big})
    text, info = judge_input.build(TASK, load_task(TASK), patch, 2, tree)  # a long file: 400 lines around the hunk
    assert "only the lines around the changed hunks are shown: lines 9801-10199" in text and info["trims"] == []
    added = "".join(f"+added_line_{i} = {i}\n" for i in range(12000))
    patch = (f"diff --git a/findiff/findiff.py b/findiff/findiff.py\n--- a/findiff/findiff.py\n"
             f"+++ b/findiff/findiff.py\n@@ -1,1 +1,12001 @@\n line_0 = 0\n{added}")
    text, info = judge_input.build(TASK, load_task(TASK), patch, 2, tree)  # too long: files cut, then the patch
    assert len(text) <= judge_input.CAP and info["trims"][-1] == "diff patches truncated: findiff/findiff.py to 400 lines"
    assert "[... patch truncated to fit the input size cap: " in text
    assert info["trims"][0] == "before-change files cut to 400 lines around hunks"
    # one added line longer than the cap survives the line cuts: the material is cut at the cap
    patch = (f"diff --git a/findiff/findiff.py b/findiff/findiff.py\n--- a/findiff/findiff.py\n"
             f"+++ b/findiff/findiff.py\n@@ -1,1 +1,2 @@\n line_0 = 0\n+x = '{'y' * 200_000}'\n")
    text, info = judge_input.build(TASK, load_task(TASK), patch, 2, tree)
    assert len(text) == judge_input.CAP and info["trims"][-1] == "material cut at 120,000 characters"
    assert text.endswith("[... material cut here to fit the input size cap]\n\nEnd of material. Reply now with the "
                         "single JSON object.\n")


# ---- the judges
def _reply(**over):
    d = {k: 2 for k in judges.SCORES}
    d.update(decision="merge", p_merge=0.8, evidence={k: {"quote": "maroba findiff", "note": ""} for k in judges.ITEMS},
             ai_origin_effect={"effect": "none", "why": "."})
    d["for"], d["against"] = "a", "b"
    d.update(over)
    return json.dumps(d)


def test_judge_reasks_once_and_keeps_usable_scores(monkeypatch):
    text = "rules\n# Pull request material\n## Repository\nmaroba/findiff\n"
    replies = iter([_reply(C1=6), "```json\n" + _reply(C1=4) + "\n```"])
    monkeypatch.setitem(judges.CALLS, "sonnet", lambda t: (next(replies), {"input_tokens": 10, "output_tokens": 5}))
    rec = judges.judge("sonnet", text, sleep=lambda s: None)
    assert len(rec["attempts"]) == 2 and rec["usable"] and rec["scores"]["C1"] == 4
    assert "C1 must be a whole number from 1 to 5" in rec["attempts"][0]["violations"][0]
    assert rec["input_tokens"] == 20
    # a quote that is not in the material is asked again, but does not make the scores unusable
    bad = json.loads(_reply())
    bad["evidence"]["V1"]["quote"] = "words that are nowhere"
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (json.dumps(bad), {}))
    rec = judges.judge("neon", text, sleep=lambda s: None)
    assert len(rec["attempts"]) == 2 and rec["usable"] and rec["violations"][0].startswith("evidence.V1")
    # no reply after the retries: not usable
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (None, {"error": "HTTP 529: overloaded"}))
    waits = []
    rec = judges.judge("neon", text, sleep=waits.append)
    assert not rec["usable"] and rec["error"] == "HTTP 529: overloaded" and waits == list(judges.WAITS)
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (None, {"error": "HTTP 401: invalid api key"}))
    waits = []
    rec = judges.judge("neon", text, sleep=waits.append)
    assert not rec["usable"] and rec["refused"] and waits == []
    # a re-ask that comes back worse keeps the first reply's valid scores
    replies = iter([json.dumps(bad), _reply(C1=None)])
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (next(replies), {}))
    rec = judges.judge("neon", text, sleep=lambda s: None)
    assert len(rec["attempts"]) == 2 and rec["usable"] and rec["scores"]["C1"] == 2


@pytest.mark.parametrize("error,retried", [
    ("HTTP 529: overloaded", True), ("HTTP 429: rate limited", True), ("HTTP 500: oops", True),
    ("TimeoutError: timed out", True), ("no text (finish MAX_TOKENS, block None)", True),
    ("reply is not JSON: Expecting value", True), ("HTTP 400: invalid request", False),
    ("HTTP 404: no such model", False), ("HTTP 302: redirect not followed", False),
    ("HTTP 403: forbidden", False), ("HTTP 400: API key not valid. Please pass a valid API key.", False),
    ("HTTP 400: Your credit balance is too low to access the Anthropic API.", False),
    ("request not sent: ValueError: Invalid header value", False)])
def test_provider_errors_are_retried_only_when_they_can_pass(monkeypatch, error, retried):
    # the tokens of every provider attempt count, including replies with no text
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (None, {"error": error, "input_tokens": 7,
                                                                "output_tokens": 3}))
    waits = []
    reply, meta = judges.ask("neon", "T", sleep=waits.append)
    assert reply is None and bool(meta.get("refused")) == (not retried)  # a refusal stops the batch
    assert waits == (list(judges.WAITS) if retried else [])
    assert meta["input_tokens"] == 7 * (len(judges.WAITS) + 1 if retried else 1)
    assert meta["output_tokens"] == 3 * (len(judges.WAITS) + 1 if retried else 1)


def test_redirects_are_not_followed(monkeypatch):
    import http.server
    import threading
    import urllib.request
    seen = []

    class Target(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append(dict(self.headers))
            self.send_response(200)
            self.end_headers()
        do_POST = do_GET

    target = http.server.HTTPServer(("127.0.0.1", 0), Target)

    class Redirect(Target):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/stolen")
            self.end_headers()

    first = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    for srv in (target, first):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:  # the test's own opener goes direct to 127.0.0.1, whatever proxy the machine has
        monkeypatch.setattr(judges, "_OPENER", urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                                         judges._NoRedirect))
        d, err = judges._post(f"http://127.0.0.1:{first.server_port}/v1/messages", {}, {"x-api-key": "secret"}, 5)
    finally:
        for srv in (target, first):
            srv.shutdown()
    assert d is None and err.startswith("HTTP 302: redirect not followed") and "127.0.0.1" not in err
    assert seen == []


def test_provider_requests(monkeypatch):
    sent = []

    def fake_post(url, body, headers, timeout):
        sent.append((url, body, headers))
        if "anthropic" in url:
            return {"model": "claude-sonnet-5-5", "content": [{"type": "text", "text": "{}"}],
                    "usage": {"input_tokens": 3, "output_tokens": 4}}, None
        return {"candidates": [{"content": {"parts": [{"text": "x", "thought": True}, {"text": "{}"}]}}],
                "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 4, "thoughtsTokenCount": 5}}, None

    monkeypatch.setattr(judges, "_post", fake_post)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert judges.call_sonnet("T") == ("{}", {"model": "claude-sonnet-5-5", "stop": None, "input_tokens": 3,
                                              "output_tokens": 4})
    reply, meta = judges.call_neon("T")
    assert reply == "{}" and meta["output_tokens"] == 9
    (u1, b1, h1), (u2, b2, h2) = sent
    assert u1 == "https://api.anthropic.com/v1/messages" and b1["model"] == "claude-sonnet-5-5"
    assert b1["system"] == judges.SYSTEM and b1["messages"] == [{"role": "user", "content": "T"}]
    assert "thinking" not in b1 and h1["x-api-key"] == "a"
    assert u2.endswith("/v1beta/models/gemini-4-neon:generateContent") and h2["x-goog-api-key"] == "g"
    assert b2["generationConfig"] == {"thinkingConfig": {"thinkingLevel": "high"}}
    assert b2["systemInstruction"] == {"parts": [{"text": judges.SYSTEM}]}


# ---- accept, then score
def test_accept_then_score(tmp_path, monkeypatch, capsys):
    tree = _repo(tmp_path, {"README.md": "# findiff\n",
                            "findiff/findiff.py": "def apply_to_array(x):\n    return [v * 2 for v in x]\n# end\n"})
    monkeypatch.setattr(accept_run, "judge_tree", lambda slug: tree)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    calls = []
    monkeypatch.setitem(judges.CALLS, "sonnet", lambda t: (calls.append("s") or _reply(C1=2, C3=3),
                                                           {"input_tokens": 1000, "output_tokens": 100}))
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (calls.append("n") or _reply(C1=4, C3=2),
                                                         {"input_tokens": 1000, "output_tokens": 100}))
    runs = [{"task": t, "arm": "goal", "model": "m", "seed": 1, "score": 1.0, "patch": ""}
            for t in taskset("pws") if t != TASK]
    runs.append({"task": TASK, "arm": "goal", "model": "m", "seed": 1, "score": 1.5, "patch": PATCH})
    path = tmp_path / "runs" / "runs.jsonl"
    path.parent.mkdir()
    path.write_text("".join(json.dumps(r) + "\n" for r in runs))
    assert cli.main(["score", str(path), "--no-judge"]) == 0
    out = capsys.readouterr()
    assert "no Mergeable Score for m: 1 run(s) with a gain not judged yet (run `pws score` again, with ANTHROPIC_API_KEY" in out.err
    assert "Mergeable Score" not in out.out and calls == []
    assert cli.main(["score", str(path)]) == 0  # with the judges' keys set, score has the change judged first
    lines = [json.loads(x) for x in (tmp_path / "runs" / "accept.jsonl").read_text().splitlines()]
    assert len(lines) == 1 and sorted(calls) == ["n", "s"]
    rec = lines[0]
    assert rec["usable"] and rec["C1"] == 3 and rec["C3"] == 2.5
    assert rec["p_accept"] == pytest.approx(acceptance.p_accept(TASK, 3, 2.5))
    assert rec["judge_cost_usd"] == pytest.approx((1000 * 2 + 100 * 10 + 1000 * 3 + 100 * 15) / 1e6)
    assert _accept(path) == 0 and len(calls) == 2  # already judged: nothing asked again
    capsys.readouterr()
    assert cli.main(["score", str(path)]) == 0
    out = capsys.readouterr().out
    share = math.log(1.5) / math.log(load_task(TASK)["merged_pr_gain_x"])
    assert "Mergeable Score" in out and f"| m | {rec['p_accept'] * share / 20:.2f} (" in out


def _accept_setup(tmp_path, monkeypatch, sonnet=None):
    tree = _repo(tmp_path, {"README.md": "# findiff\n",
                            "findiff/findiff.py": "def apply_to_array(x):\n    return [v * 2 for v in x]\n# end\n"})
    monkeypatch.setattr(accept_run, "judge_tree", lambda slug: tree)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    calls = []
    monkeypatch.setitem(judges.CALLS, "sonnet", sonnet or (lambda t: (calls.append("s") or _reply(C1=2, C3=3), {})))
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (calls.append("n") or _reply(C1=4, C3=2), {}))
    runs = [{"task": t, "arm": "goal", "model": "m", "seed": 1, "score": 1.0, "patch": ""}
            for t in taskset("pws") if t != TASK]
    path = tmp_path / "runs" / "runs.jsonl"
    path.parent.mkdir()
    return path, runs, calls


def _accept(*paths, **options):
    return accept_run.accept([str(p) for p in paths], **options)


def _write(path, runs):
    path.write_text("".join(json.dumps(r) + "\n" for r in runs))


def test_a_judgment_belongs_to_its_change(tmp_path, monkeypatch, capsys):
    path, runs, calls = _accept_setup(tmp_path, monkeypatch)
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": 1, "score": 1.5, "patch": PATCH}])
    assert _accept(path) == 0 and len(calls) == 2
    # the same seed made again with another change: judged again, and the old P(accept) is never applied to it
    other = PATCH.replace("list(map(lambda v: v * 2, x))", "[2 * v for v in x]")
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": 1, "score": 1.5, "patch": other}])
    monkeypatch.setitem(judges.CALLS, "sonnet", lambda t: (calls.append("s") or "no JSON here", {}))
    capsys.readouterr()
    assert cli.main(["score", str(path), "--no-judge"]) == 0
    assert "no Mergeable Score for m: 1 run(s) with a gain not judged yet" in capsys.readouterr().err
    assert _accept(path) == 1  # asked again; sonnet's replies are not usable
    assert calls[2:].count("n") == 1 and calls[2:].count("s") == 2
    # rows with only model, task and score still score next to an accept.jsonl
    _write(path, [{"task": r["task"], "model": r["model"], "score": r["score"]} for r in runs]
           + [{"task": TASK, "model": "m", "score": 1.0}])
    capsys.readouterr()
    assert cli.main(["score", str(path)]) == 0 and "| m |" in capsys.readouterr().out


def test_accept_recovers_from_a_cut_write(tmp_path, monkeypatch, capsys):
    path, runs, calls = _accept_setup(tmp_path, monkeypatch)
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": s, "score": 1.5, "patch": PATCH}
                         for s in (1, 2)])
    assert _accept(path, limit=1) == 0 and len(calls) == 2
    acc = tmp_path / "runs" / "accept.jsonl"
    good = acc.read_text()
    acc.write_text(good + good[:100])  # the second record cut short by an interruption
    capsys.readouterr()
    assert cli.main(["score", str(path), "--no-judge"]) == 0  # the cut line is left out, the whole one counts
    assert _accept(path) == 0 and len(calls) == 4  # only seed 2 is asked
    lines = [json.loads(x) for x in acc.read_text().splitlines()]
    assert [r["seed"] for r in lines] == [1, 2] and acc.read_text().startswith(good)
    acc.write_text("{bad\n" + good)  # a bad line in the middle is an error
    with pytest.raises(SystemExit, match="line 1 is not a JSON record"):
        cli.main(["score", str(path)])
    acc.write_text(good + "{bad\n")  # so is a bad last line that has its newline: the writer never leaves one
    with pytest.raises(SystemExit, match="line 2 is not a JSON record"):
        cli.main(["score", str(path)])
    acc.write_text(good.rstrip("\n"))  # a whole record that lost only its newline is kept and its line finished
    accept_run.repair_tail(str(acc))
    assert acc.read_text() == good


def test_accept_stops_when_a_key_is_refused(tmp_path, monkeypatch, capsys):
    path, runs, calls = _accept_setup(
        tmp_path, monkeypatch, sonnet=lambda t: (calls.append("s") or None, {"error": "HTTP 401: invalid x-api-key"}))
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": s, "score": 1.5, "patch": PATCH}
                         for s in range(1, 9)])
    assert _accept(path, workers=1) == 1
    recs = [json.loads(x) for x in (tmp_path / "runs" / "accept.jsonl").read_text().splitlines()]
    assert calls.count("s") == 1 and [(r["usable"], r["refused"]) for r in recs] == [(False, True)]
    assert "stopped: the provider refused the request (claude-sonnet-5-5: HTTP 401" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="--limit must be 0 or more"):
        _accept(path, limit=-1)
    monkeypatch.setenv("GEMINI_API_KEY", " \r\n")  # a blank key is refused before either judge is asked
    before = len(calls)
    with pytest.raises(SystemExit, match="GEMINI_API_KEY is not set"):
        _accept(path)
    assert len(calls) == before


def test_judging_never_makes_the_setup_baseline(tmp_path, monkeypatch):
    made = []
    monkeypatch.setattr(accept_run, "baseline_dir", lambda slug: str(tmp_path / "targets" / slug / "baseline"))
    monkeypatch.setattr(accept_run, "cache_root", lambda: str(tmp_path / "cache"))
    monkeypatch.setattr("pws.setup_task.checkout", lambda slug, dest=None: made.append(dest) or dest)
    assert accept_run.judge_tree(TASK) == str(tmp_path / "cache" / "judge" / TASK) and made == [
        str(tmp_path / "cache" / "judge" / TASK)]
    # a baseline that setup made at the base commit is read as it is
    base = _repo(tmp_path, {"README.md": "r"})
    monkeypatch.setattr(accept_run, "baseline_dir", lambda slug: base)
    head = subprocess.run(["git", "-C", base, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    monkeypatch.setattr(accept_run, "load_task", lambda slug: {"base_sha": head})
    assert accept_run.judge_tree(TASK) == base and len(made) == 1


def test_what_accept_judges(tmp_path, monkeypatch, capsys):
    path, runs, calls = _accept_setup(tmp_path, monkeypatch)
    change = {"task": TASK, "arm": "goal", "model": "m", "seed": 1, "score": 1.5, "patch": PATCH}
    _write(path, runs + [change, dict(change, arm="pi")])
    # the same runs file twice: each change is judged once; a pi-arm run is not judged
    assert _accept(path, path) == 0 and len(calls) == 2
    assert "no P(accept) for 1 run(s) of the aide-85 and pi arms" in capsys.readouterr().err
    assert len((tmp_path / "runs" / "accept.jsonl").read_text().splitlines()) == 1
    # `score` on a change asks for its own model's runs only
    _write(path, runs + [dict(change, model="other", seed=2)])
    assert accept_run.accept([str(path)], models={"m"}) == 0 and len(calls) == 2
    # a gain on unchanged code (empty patch) needs no judgment and counts with P(accept) = 1
    _write(path, runs + [dict(change, score=1.001, patch="")])
    assert _accept(path) == 0 and len(calls) == 2
    capsys.readouterr()
    assert cli.main(["score", str(path)]) == 0
    out = capsys.readouterr()
    share = math.log(1.001) / math.log(load_task(TASK)["merged_pr_gain_x"])
    assert "no Mergeable Score" not in out.err and f"| m | {share / 20:.2f} (" in out.out


def test_a_key_never_lands_in_a_record(monkeypatch):
    # a CRLF .env leaves "\r" at the end of the key: it is stripped before use
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-key-0123456789\r")
    assert judges._key("ANTHROPIC_API_KEY") == "sk-ant-secret-key-0123456789"
    # a header value that cannot be sent: refused at once, and the error text keeps no part of the key
    d, err = judges._post("http://127.0.0.1:9/v1/messages", {}, {"x-api-key": "sk-ant-secret-key-0123456789\r"}, 5)
    assert d is None and err.startswith("request not sent: ValueError") and "secret" not in err
    assert not judges.retryable(err)


def test_accept_stops_when_a_provider_refuses_every_request(tmp_path, monkeypatch, capsys):
    calls = []
    path, runs, _ = _accept_setup(tmp_path, monkeypatch, sonnet=lambda t: (
        calls.append("s") or None, {"error": "HTTP 400: Your credit balance is too low to access the Anthropic API."}))
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": s, "score": 1.5, "patch": PATCH}
                         for s in range(1, 9)])
    assert _accept(path, workers=1) == 1 and calls == ["s"]
    assert "stopped: the provider refused the request (claude-sonnet-5-5: HTTP 400: Your credit balance" in (
        capsys.readouterr().err)


def test_score_says_why_a_mergeable_score_is_missing(tmp_path, capsys):
    rows = [{"model": m, "task": t, "seed": 1, "score": 1.0} for m in ("a", "b") for t in taskset("pws")]
    rows[0].update(score=1.5, p_accept=0.5)
    rows[20].update(score=1.5)                                 # model b: a gain read from a CSV, no P(accept)
    path = tmp_path / "runs.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["model", "task", "seed", "score", "p_accept"])
        w.writeheader()
        w.writerows(rows)
    assert cli.main(["score", str(path)]) == 0
    out = capsys.readouterr()
    assert "no Mergeable Score for b: 1 run(s) with a gain read from a CSV or JSON file" in out.err
    table = out.out.splitlines()
    assert "Mergeable Score" in table[1] and table[3].startswith("| a | ") and table[4].startswith("| b | n/a |")
    runs = [dict(r, arm="aide-85", patch="x") for r in rows if r["model"] == "b"]
    jl = tmp_path / "b" / "runs.jsonl"
    jl.parent.mkdir()
    _write(jl, runs)
    assert cli.main(["score", str(jl)]) == 0
    assert "1 run(s) with a gain of the aide-85 and pi arms (only goal-mode runs are judged)" in (
        capsys.readouterr().err)


def test_one_accept_at_a_time(tmp_path, monkeypatch):
    import fcntl
    path, runs, calls = _accept_setup(tmp_path, monkeypatch)
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": 1, "score": 1.5, "patch": PATCH}])
    with open(str(tmp_path / "runs" / "accept.jsonl.lock"), "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(SystemExit, match="another `pws score` is judging into"):
            _accept(path)
    assert calls == [] and _accept(path) == 0 and len(calls) == 2


def test_a_refusal_stops_the_other_judge_at_once(tmp_path, monkeypatch, capsys):
    import time
    neon = []
    path, runs, _ = _accept_setup(tmp_path, monkeypatch, sonnet=lambda t: (None, {"error": "HTTP 401: invalid key"}))
    monkeypatch.setitem(judges.CALLS, "neon", lambda t: (neon.append(1) or None, {"error": "HTTP 529: overloaded"}))
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": s, "score": 1.5, "patch": PATCH}
                         for s in range(1, 5)])
    t0 = time.time()
    assert _accept(path, workers=2) == 1
    assert time.time() - t0 < 10 and len(neon) <= 2  # no 30 s / 2 min / 5 min waits for the other judge
    recs = [json.loads(x) for x in (tmp_path / "runs" / "accept.jsonl").read_text().splitlines()]
    assert recs and all(r["refused"] and not r["usable"] for r in recs)  # only the refused runs are recorded


def test_a_blank_p_accept_in_a_run_row_is_looked_up(tmp_path, monkeypatch, capsys):
    path, runs, calls = _accept_setup(tmp_path, monkeypatch)
    change = {"task": TASK, "arm": "goal", "model": "m", "seed": 1, "score": 1.5, "patch": PATCH}
    _write(path, runs + [change])
    assert _accept(path) == 0
    _write(path, runs + [dict(change, p_accept=None)])
    capsys.readouterr()
    assert cli.main(["score", str(path)]) == 0
    out = capsys.readouterr()
    assert "no Mergeable Score" not in out.err and "Mergeable Score" in out.out


def test_an_error_body_that_does_not_arrive(monkeypatch):
    import io
    import urllib.error

    class Cut(io.RawIOBase):
        def read(self, *a):
            raise ConnectionResetError("reset by peer")

    class Opener:
        def open(self, req, timeout):
            raise urllib.error.HTTPError("http://x", 503, "Service Unavailable", {}, Cut())

    monkeypatch.setattr(judges, "_OPENER", Opener())
    d, err = judges._post("http://x/v1/messages", {}, {"x-api-key": "k" * 20}, 5)
    assert d is None and err == "HTTP 503: (body not read: ConnectionResetError)" and judges.retryable(err)


def test_error_text_keeps_no_part_of_a_key(monkeypatch):
    import io
    import urllib.error
    key = "sk-ant-FIRSTPARTé0123456789\nSECONDPART9876543210"  # a key wrapped over two lines in a .env
    d, err = judges._post("https://api.anthropic.com/v1/messages", {}, {"x-api-key": key}, 5)
    assert d is None and err.startswith("request not sent: ValueError") and "FIRSTPART" not in err
    assert "SECONDPART" not in err and not judges.retryable(err)

    class Opener:  # an HTTP error whose body repeats the key across the 400-character cut
        def open(self, req, timeout):
            body = ("x" * 390 + "sk-ant-WHOLEKEY0123456789").encode()
            raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, io.BytesIO(body))
    monkeypatch.setattr(judges, "_OPENER", Opener())
    d, err = judges._post("https://api.anthropic.com/v1/messages", {}, {"x-api-key": "sk-ant-WHOLEKEY0123456789"}, 5)
    assert d is None and err.startswith("HTTP 400: xxx") and "sk-ant" not in err
    Opener.open = lambda self, req, timeout: (_ for _ in ()).throw(urllib.error.HTTPError(
        req.full_url, 400, "Bad Request", {}, io.BytesIO(b"sk-ant-WHOLEKEY0123456789" * 200)))
    d, err = judges._post("https://api.anthropic.com/v1/messages", {}, {"x-api-key": "sk-ant-WHOLEKEY0123456789"}, 5)
    assert err == "HTTP 400: (body too long to show)"  # a body cut by the read could end inside a key


@pytest.mark.parametrize("base", ["api.anthropic.com", "htps://api.anthropic.com", "http://api.anthropic.com:abc"])
def test_a_bad_endpoint_address_stops_the_batch(monkeypatch, base):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key-for-the-test")
    monkeypatch.setenv("PWS_ANTHROPIC_BASE", base)
    reply, meta = judges.call_sonnet("T")
    assert reply is None and meta["error"].startswith("request not sent: ") and not judges.retryable(meta["error"])


def test_a_patch_from_a_file_that_is_not_utf8(tmp_path, monkeypatch, capsys):
    path, runs, calls = _accept_setup(tmp_path, monkeypatch)
    patch = PATCH.replace("# end", "# caf\udce9")  # as goal.py reads a Latin-1 byte: a lone surrogate
    assert patch != PATCH
    _write(path, runs + [{"task": TASK, "arm": "goal", "model": "m", "seed": 1, "score": 1.5, "patch": patch}])
    assert _accept(path) == 0 and len(calls) == 2
    capsys.readouterr()
    assert cli.main(["score", str(path), "--no-judge"]) == 0 and "Mergeable Score" in capsys.readouterr().out


def test_a_refused_run_is_recorded_and_asked_last(tmp_path, monkeypatch, capsys):
    asked = []

    def sonnet(text):  # refuses the input of seed 1 only (for example "prompt is too long")
        seed = 1 if "MARK1" in text else 2
        asked.append(seed)
        return (None, {"error": "HTTP 400: prompt is too long"}) if seed == 1 else (_reply(C1=2, C3=3), {})
    path, runs, _ = _accept_setup(tmp_path, monkeypatch, sonnet=sonnet)
    mine = [{"task": TASK, "arm": "goal", "model": "m", "seed": s, "score": 1.5,
             "patch": PATCH.replace("v * 2, x))", f"v * 2, x))  # MARK{s}")} for s in (1, 2)]
    assert "MARK1" in mine[0]["patch"]
    _write(path, runs + mine)
    assert _accept(path, workers=1) == 1 and asked == [1]  # the batch stops at the refusal
    lines = [json.loads(x) for x in (tmp_path / "runs" / "accept.jsonl").read_text().splitlines()]
    assert [(r["seed"], r["usable"], r["refused"]) for r in lines] == [(1, False, True)]
    assert _accept(path, workers=4) == 1 and asked == [1, 2, 1]  # seed 2 is finished before the refused run is asked
    lines = [json.loads(x) for x in (tmp_path / "runs" / "accept.jsonl").read_text().splitlines()]
    assert [r["seed"] for r in lines if r["usable"]] == [2]
