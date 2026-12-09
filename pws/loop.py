"""One run: one model, one task, one seed, under a budget ($5 at list price or one hour by default).

Every step:
  1. the harness picks the parent step, and the step prompt is rendered from your template (prompts are not
     included in PWS; see pws/prompts.py);
  2. the working tree is reset to the original code plus the parent step's target files (any other change is
     discarded);
  3. the coding agent edits the tree;
  4. the evaluator measures the new target files against the original code.
A step that ends past the budget is recorded but not kept. After the loop, the run's best step is measured three
more times (`rescores`); the run score is scoring.run_score of those checks.
"""
from __future__ import annotations

import ast
import datetime as _dt
import json
import os
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

from .evaluate import evaluate
from .harnesses import HARNESS_REGISTRY, StepRecord
from .paths import baseline_dir, task_python
from .scoring import run_score
from . import prompts
from .tasks import load_card, load_task, workload_source

ARMS = {"aide-85": "aide-85", "pi": "vanilla"}  # arm -> harness


def read_targets(tree: str, targets: List[str]) -> Dict[str, str]:
    out = {}
    for rel in targets:
        with open(os.path.join(tree, rel)) as f:
            out[rel] = f.read()
    return out


def reset_tree(base: str, cand: str, snap: Dict[str, str]) -> None:
    """candidate = a fresh copy of the original tree + this snapshot's target files."""
    if os.path.exists(cand):
        shutil.rmtree(cand)
    shutil.copytree(base, cand, symlinks=True)
    for rel, content in snap.items():
        with open(os.path.join(cand, rel), "w") as f:
            f.write(content)


def diff_of(cand: str, targets: List[str]) -> Dict[str, str]:
    stat = subprocess.run(["git", "-C", cand, "diff", "--shortstat", "--"] + targets, capture_output=True, text=True)
    diff = subprocess.run(["git", "-C", cand, "diff", "--"] + targets, capture_output=True, text=True)
    return {"summary": (stat.stdout or "").strip() or "no changes", "patch": diff.stdout or ""}


FENCE = {".py": "python"}


def fence(name: str) -> str:
    return FENCE.get(os.path.splitext(name)[1], "")


def source_pack(tree: str, card: Dict[str, Any], slug: str) -> str:
    parts = []
    for rel in card["target_files"]:
        p = os.path.join(tree, rel)
        if os.path.exists(p):
            with open(p) as f:
                parts.append(f"### File: `{rel}` (in current working tree)\n```{fence(rel)}\n{f.read().rstrip()}\n```")
    parts.append(f"### Benchmark Workload (`workload.py` — read-only)\n```python\n{workload_source(slug)}\n```")
    return "\n\n".join(parts)


def hotspot_report(slug: str, card: Dict[str, Any], base: str) -> str:
    """Deterministic pre-run report (the ${hotspot} field of the aide-85 template): the measurement settings, the
    workload, and a static look at the target functions."""
    lines = [
        f"# Static report: `{slug}`", "",
        "## Measurement and scope",
        f"- **Metric**: `{card['metric']}` (direction: `{card.get('direction', 'minimize')}`, kind: `{card.get('kind', 'wall')}`)",
        f"- **Paired Measurement**: `{card.get('pairs', 9)}` ABAB pairs x `{card.get('reps', 1)}` reps per sample; noise limit IQR/median <= `{card.get('noise_limit', 0.05)}`",
        f"- **Editable Target Files**: `{', '.join(card['target_files'])}`",
        f"- **Functions the merged PR changed** (a hint, not a rule): `{json.dumps(card.get('target_symbols', {}))}`", "",
        "## Workload (`workload.py`)", "```python", workload_source(slug).strip(), "```", "",
        "## Target functions",
    ]
    for rel in card["target_files"]:
        full = os.path.join(base, rel)
        if not os.path.exists(full):
            continue
        with open(full) as f:
            src = f.read()
        if not rel.endswith(".py"):
            lines.append(f"### File `{rel}` (total {len(src.splitlines())} lines)")
            continue
        tree = ast.parse(src)
        allowed = card.get("target_symbols", {}).get(rel, ["*"])
        lines.append(f"### File `{rel}` (total {len(src.splitlines())} lines)")
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and ("*" in allowed or node.name in allowed):
                seg = ast.get_source_segment(src, node) or ""
                loops = sum(isinstance(n, (ast.For, ast.While, ast.ListComp, ast.GeneratorExp)) for n in ast.walk(node))
                calls = sorted({(n.func.id if isinstance(n.func, ast.Name) else
                                 (n.func.attr if isinstance(n.func, ast.Attribute) else ""))
                                for n in ast.walk(node) if isinstance(n, ast.Call)} - {""})
                lines.append(f"- **Function `{node.name}`** (lines {node.lineno}-{node.end_lineno}, "
                             f"{len(seg.splitlines())} LOC, {loops} loops/comprehensions; calls: `{', '.join(calls[:18])}`)")
    return "\n".join(lines)


def task_brief(slug: str, card: Dict[str, Any]) -> str:
    """A plain description generated from task.json and card.json (used as ${task} when tasks/<slug>.md is absent)."""
    t = load_task(slug)
    syms = card.get("target_symbols", {})
    lines = [f"Repository: {t['repo']} at {t['base_sha']}.",
             f"Metric: {card['metric']} ({card.get('kind', 'wall')}); the score is the original's cost over yours.",
             "Editable code:"]
    lines += [f"- {rel}: {', '.join(syms.get(rel, ['*']))}" for rel in card["target_files"]]
    return "\n".join(lines)


def run(slug: str, arm: str, agent, model: str, seed: int, out_dir: str, max_cost_usd: Optional[float] = 5.0,
        max_wall_s: float = 3600, agent_timeout_s: int = 600, max_steps: int = 200, rescores: int = 3,
        eval_timeout_s: int = 1800, cores: Optional[List[int]] = None, log=print) -> Dict[str, Any]:
    harness = HARNESS_REGISTRY[ARMS[arm]](config={"seed": seed})
    card = load_card(slug)
    py = task_python(slug)
    card["python"] = py
    base = baseline_dir(slug)
    targets = card["target_files"]
    work = os.path.join(out_dir, "work", f"{slug}__{arm}__{model.replace('/', '_')}__seed{seed}")
    cand = os.path.join(work, "candidate")
    os.makedirs(work, exist_ok=True)
    agent.python_bin = py
    template = prompts.step_template(harness.prompt_name)
    brief = task_brief(slug, card)
    common = {"task": prompts.task_text(slug) or brief, "task_brief": brief, "slug": slug,
              "repo": load_task(slug)["repo"], "metric": card["metric"], "direction": card.get("direction", "minimize"),
              "kind": card.get("kind", "wall"), "target_files": ", ".join(targets),
              "target_symbols": json.dumps(card.get("target_symbols", {})), "python": py, "total_steps": max_steps}
    hot = hotspot_report(slug, card, base) if getattr(harness, "uses_hotspot_analyst_f0", False) else ""
    snaps = {0: read_targets(base, targets)}
    recs: List[StepRecord] = []
    history: List[Dict[str, Any]] = []
    best_step, best_ratio, spent, stopped_by = 0, 1.0, 0.0, "max_steps"
    t0 = time.monotonic()
    started = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")

    def ev() -> Dict[str, Any]:
        return evaluate(slug, cand, cores=cores, timeout_s=eval_timeout_s)

    for step in range(1, max_steps + 1):
        if max_cost_usd is not None and spent >= max_cost_usd:
            stopped_by = "cost_cap"
            break
        if time.monotonic() - t0 >= max_wall_s:
            stopped_by = "wall_cap"
            break
        if hasattr(harness, "select_parent_and_stage"):
            parent, stage, _ = harness.select_parent_and_stage(step, max_steps, recs)
        else:
            parent, stage = harness.select_parent_step(recs), "improve"
        parent = parent if parent in snaps else best_step
        p_ratio = next((h.ratio for h in recs if h.step == parent and h.ratio is not None), 1.0)
        reset_tree(base, cand, snaps[parent])
        fields = {k: "" for k in prompts.FIELDS}
        fields.update(common)
        fields.update({"step": step, "parent_step": f"s{parent}", "parent_ratio": f"{p_ratio:.4f}",
                       "best_step": f"s{best_step}", "best_ratio": f"{best_ratio:.4f}", "hotspot": hot,
                       "source_pack": source_pack(cand, card, slug)})
        fields.update(harness.step_fields(step=step, total_steps=max_steps, parent_step=parent, parent_ratio=p_ratio,
                                          best_step=best_step, best_ratio=best_ratio, history=recs))
        prompt = prompts.render(template, fields)
        left = max_wall_s - (time.monotonic() - t0)
        ta = time.monotonic()
        am = agent.run(prompt, cand, timeout_s=max(1, int(min(agent_timeout_s, left))),
                       budget_usd=None if max_cost_usd is None else max_cost_usd - spent)
        spent += float(am.get("cost_usd") or 0.0)
        gen_wall = time.monotonic() - ta
        over = (max_cost_usd is not None and spent > max_cost_usd) or time.monotonic() - t0 > max_wall_s
        snap = read_targets(cand, targets)
        d = diff_of(cand, targets)
        row = {"step": step, "parent": parent, "stage": stage, "agent_wall_s": round(gen_wall, 1),
               "cost_usd": round(float(am.get("cost_usd") or 0.0), 6), "cum_cost_usd": round(spent, 6),
               **{k: am.get(k) for k in ("input_tokens", "cached_tokens", "output_tokens", "tool_calls",
                                         "stop_reason", "err")}, "diff": d["summary"]}
        if over:
            row["admitted"] = False
            history.append(row)
            stopped_by = "cost_cap" if max_cost_usd is not None and spent > max_cost_usd else "wall_cap"
            log(f"  s{step}: past the budget, not kept (${spent:.3f}, {time.monotonic() - t0:.0f}s)")
            break
        r = ev()
        row.update({"admitted": True, "valid": r.get("valid"), "ratio": r.get("ratio"), "gate": r.get("gate"),
                    "iqr_rel": r.get("iqr_rel"), "eval_wall_s": r.get("eval_wall_s")})
        history.append(row)
        snaps[step] = snap
        recs.append(StepRecord(step=step, parent_step=parent, valid=bool(r.get("valid")), ratio=r.get("ratio"),
                               gate=r.get("gate"), iqr_rel=r.get("iqr_rel"), wall_s=gen_wall,
                               tool_calls=int(am.get("tool_calls") or 0), diff_summary=d["summary"],
                               detail=(r.get("detail") or "")[:300], summary=(am.get("last_message") or "")[-400:],
                               cost_usd=float(am.get("cost_usd") or 0.0)))
        if r.get("valid") and r.get("ratio") is not None and r["ratio"] < best_ratio:
            best_step, best_ratio = step, r["ratio"]
        log(f"  s{step} (from s{parent}, {stage}): {'ratio %.4f' % r['ratio'] if r.get('valid') else 'REJECTED ' + str(r.get('gate'))}"
            f" | ${spent:.3f} | best s{best_step} {best_ratio:.4f}")
    loop_wall = time.monotonic() - t0
    checks: List[Dict[str, Any]] = []
    patch = ""
    if best_step > 0:
        reset_tree(base, cand, snaps[best_step])
        patch = diff_of(cand, targets)["patch"]
        for _ in range(rescores):
            r = ev()
            checks.append({k: r.get(k) for k in ("valid", "ratio", "gate", "iqr_rel")})
    rec = {"task": slug, "arm": arm, "model": model, "seed": seed, "started_at": started,
           "max_cost_usd": max_cost_usd, "max_wall_s": max_wall_s, "stopped_by": stopped_by,
           "steps": len(history), "best_step": best_step, "best_ratio": best_ratio, "cost_usd": round(spent, 6),
           "loop_wall_s": round(loop_wall, 1), "rescores": checks, "score": run_score(checks),
           "history": history, "patch": patch}
    shutil.rmtree(work, ignore_errors=True)
    return rec
