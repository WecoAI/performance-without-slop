"""Run a task's evaluator on a candidate tree and turn its output into one result.

Each task names one of three evaluators (task.json "evaluator"); all three use the same trust model (the parent
process owns the clock, interleaved ABAB pairs on fresh random inputs, outputs compared with the original code in a
separate process, edits allowed only in the target files):

    pb_eval   run time (wall clock)                    pws/evaluator/pb_eval.py
    mm_eval      throughput, memory, allocations, size    pws/evaluator/mm_eval.py
    census       peak memory in bytes                     pws/evaluator/census/pb_eval.py

The result's `ratio` is a cost ratio: candidate / original, lower is better, 1.0 = no change (for throughput the
evaluator already inverts it). The improvement is 1 / ratio.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional

from .paths import EVALUATOR_DIR, baseline_dir, card_dir, task_python
from .tasks import load_card, load_task

SCRIPTS = {
    "pb_eval": os.path.join(EVALUATOR_DIR, "pb_eval.py"),
    "mm_eval": os.path.join(EVALUATOR_DIR, "mm_eval.py"),
    "census": os.path.join(EVALUATOR_DIR, "census", "pb_eval.py"),
}


def script_for(slug: str) -> str:
    return SCRIPTS[load_task(slug).get("evaluator", "pb_eval")]


def evaluator_env(slug: str) -> Dict[str, str]:
    env = dict(os.environ)
    env["PWS_BASELINE_TREE"] = baseline_dir(slug)
    env["PWS_PYTHON"] = task_python(slug)
    # the evaluators and cards are frozen with the benchmark's earlier name in the settings they read
    return {**env, **{"PERFORMBENCH_" + k[len("PWS_"):]: v for k, v in env.items() if k.startswith("PWS_")}}


def check_ready(slug: str) -> None:
    if not (os.path.isdir(baseline_dir(slug)) and os.path.exists(task_python(slug))):
        raise SystemExit(f"{slug} is not set up on this machine: run `pws setup {slug}` first")


def metric_values(text: str, metric: str) -> List[float]:
    """Every `<metric>: <value>` line. A PASS prints exactly one; any other count is treated as invalid, because the
    candidate's own processes could try to print a forged line."""
    return [float(v) for v in re.findall(rf"^\s*{re.escape(metric)}\s*:\s*([0-9.eE+-]+)\s*$", text, re.M)]


def parse(text: str, rc: int, metric: str, j: Optional[Dict[str, Any]], evaluator: str) -> Dict[str, Any]:
    rej = re.search(r"(?:pb|mm)_eval:\s*REJECTED\s+gate=(\S+)(?:\s+detail=(.*))?", text)
    if rej:
        return {"valid": False, "ratio": None, "gate": rej.group(1), "detail": (rej.group(2) or "").strip()[:400]}
    vals = metric_values(text, metric)
    if rc != 0 or len(vals) != 1:
        gate = "metric_lines" if rc == 0 else f"rc_{rc}"
        return {"valid": False, "ratio": None, "gate": gate, "detail": text[-400:].strip()}
    out: Dict[str, Any] = {"valid": True, "ratio": vals[0], "gate": None, "detail": ""}
    m = re.search(r"iqr_rel=([0-9.]+)", text)
    out["iqr_rel"] = float(m.group(1)) if m else None
    if evaluator == "census":
        # the census evaluator prints the candidate's value in bytes and measures the original in the same run
        j = j or {}
        cand, base = j.get("candidate_score", vals[0]), j.get("baseline_score")
        if base is None:
            mb = re.search(r"\bbaseline_score=([0-9.]+)", text)
            base = float(mb.group(1)) if mb else None
        if not base:
            return {"valid": False, "ratio": None, "gate": "byte_metric_no_baseline", "detail": f"candidate={cand}"}
        out.update(ratio=float(cand) / float(base), metric_value=cand, baseline_value=base)
    return out


def evaluate(slug: str, candidate: str, mode: str = "score", cores: Optional[List[int]] = None,
             timeout_s: int = 1800, json_out: Optional[str] = None) -> Dict[str, Any]:
    """mode: score (a candidate tree) | noise (the original against itself)."""
    check_ready(slug)
    task, card = load_task(slug), load_card(slug)
    evaluator = task.get("evaluator", "pb_eval")
    with tempfile.TemporaryDirectory(prefix="pws-eval-") as tmp:
        jpath = json_out or os.path.join(tmp, "result.json")
        cmd = [sys.executable, script_for(slug), "--card", card_dir(slug), "--mode", mode,
               "--candidate", os.path.abspath(candidate), "--json", jpath]
        if cores:
            cmd += ["--cores", ",".join(map(str, cores))]
        t0 = time.monotonic()
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, env=evaluator_env(slug), timeout=timeout_s)
            text, rc = (p.stdout or "") + (p.stderr or ""), p.returncode
        except subprocess.TimeoutExpired:
            return {"valid": False, "ratio": None, "gate": "eval_timeout", "detail": f">{timeout_s}s",
                    "eval_wall_s": round(time.monotonic() - t0, 1)}
        j = None
        if os.path.exists(jpath):
            try:
                with open(jpath) as f:
                    j = json.load(f)
            except ValueError:
                j = None
    res = parse(text, rc, card["metric"], j, evaluator)
    res["eval_wall_s"] = round(time.monotonic() - t0, 1)
    res["summary"] = next((l for l in text.splitlines() if re.match(r"(pb|mm)_eval: ", l)), "")[:400]
    return res


def selftest(slug: str, out_json: Optional[str] = None, cores: Optional[List[int]] = None) -> int:
    """The evaluator's built-in control suite (no-op change, duplicated work, clock tampering, output spoofing,
    wrong output, edits out of scope, and the merged PR as positive control). Runs on a copy of the card so the
    committed FREEZE.json is not overwritten."""
    check_ready(slug)
    with tempfile.TemporaryDirectory(prefix="pws-selftest-") as tmp:
        card_copy = os.path.join(tmp, "card")
        shutil.copytree(card_dir(slug), card_copy)
        cmd = [sys.executable, script_for(slug), "--card", card_copy, "--mode", "selftest"]
        if out_json:
            cmd += ["--json", os.path.abspath(out_json)]
        if cores:
            cmd += ["--cores", ",".join(map(str, cores))]
        env = evaluator_env(slug)
        base = baseline_dir(slug)
        if os.stat(base).st_dev == os.stat(tempfile.gettempdir()).st_dev:
            return subprocess.run(cmd, env=env).returncode
        # the suite hard-links the original tree into its temporary folder, which only works on one filesystem
        with tempfile.TemporaryDirectory(prefix="selftest-tmp-", dir=os.path.dirname(base)) as near:
            return subprocess.run(cmd, env={**env, "TMPDIR": near}).returncode
