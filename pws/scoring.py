"""PWS scoring.

Run score. After a run, the evaluator measures the run's kept code change (its best step) three more times. Each check
j gives a cost ratio r_j = C_j / B_j (candidate / original; inverted for throughput). With at least two passing checks

    s = max(1, 1 / median_j r_j)

otherwise s = 1. A run whose change alters the output, or does not improve the metric, scores 1x.

Mergeable Score (the headline). Each run's gain as a share of the merged PR's gain on the same task, on a log
scale, counted only as far as the project's maintainers would accept the change (P(accept), the acceptance predictor,
pws/acceptance), with g_t the merged PR's gain (task.json `merged_pr_gain_x`):

    share(m,t,k)     = ln s(m,t,k) / ln g_t                  1 = as good as the merged PR, 0 = no gain; no cap
    Mergeable(m)     = (1/T) * sum_t (1/K(m,t)) * sum_k P(accept)(m,t,k) * share(m,t,k)

Performance gain alone is the same mean with P(accept) = 1:

    Gain(m)          = (1/T) * sum_t (1/K(m,t)) * sum_k share(m,t,k)

The 95% intervals resample tasks, then runs within each resampled task (10,000 draws), and take the 2.5th and
97.5th percentiles. A run at 1x adds 0 to both, so it needs no P(accept). The Mergeable Score is reported only when
every run with a gain has one (the judges `pws score` asks).

Score (x). The geometric mean over a model's runs on each task, then over the tasks:

    Score(m) = exp( (1/T) * sum_t (1/K_t) * sum_k ln s_{t,k} )

so one huge gain cannot swamp the rest (2x and 8x average to 4x). A score is only reported over a complete task
set: every task of the set needs at least one run.
"""
from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple


def run_score(checks: Iterable[Dict[str, Any]]) -> float:
    ratios = [float(c["ratio"]) for c in checks if c.get("valid") and c.get("ratio")]
    if len(ratios) < 2:
        return 1.0
    return max(1.0, 1.0 / statistics.median(ratios))


def share(s: float, merged: float) -> float:
    """A run's gain as a share of the merged PR's gain, on a log scale (no cap)."""
    return math.log(max(1.0, s)) / math.log(merged)


def bootstrap(per_task: List[List[float]], draws: int = 10000, seed: int = 0) -> Tuple[float, float]:
    """95% interval of the mean over tasks of the mean over runs: resample tasks, then runs within each task."""
    rng, n, out = random.Random(seed), len(per_task), []
    for _ in range(draws):
        tot = 0.0
        for _ in range(n):
            v = per_task[rng.randrange(n)]
            tot += sum(v[rng.randrange(len(v))] for _ in v) / len(v)
        out.append(tot / n)
    out.sort()
    return out[int(0.025 * draws)], out[int(0.975 * draws) - 1]


def model_scores(runs: List[Dict[str, Any]], tasks: List[str], gains: Optional[Dict[str, float]] = None,
                 draws: int = 10000) -> Dict[str, Dict[str, Any]]:
    """runs: records with model, task, seed, either `score` or `rescores`, and optionally `p_accept`. Returns per
    model the Score (x), the number of runs and the per-task scores; with `gains` (merged PR gain per task) the
    performance gain alone and its 95% interval; and with `gains`, when every run with a gain has `p_accept`, the
    Mergeable Score and its 95% interval (else `mergeable_missing`, the runs with a gain and no P(accept)). Raises
    if any model is missing a task of the set."""
    scores: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    accept: Dict[str, Dict[str, List[Optional[float]]]] = defaultdict(lambda: defaultdict(list))
    judged = set()  # models with a P(accept) a judge gave (not the 1 that unchanged code gets without a judge)
    for r in runs:
        if r["task"] not in tasks:
            continue
        s = r["score"] if r.get("score") is not None else run_score(r.get("rescores") or [])
        scores[r["model"]][r["task"]].append(max(1.0, float(s)))
        pa = r.get("p_accept")
        if pa not in (None, ""):
            pa = float(pa)
            if not 0.0 <= pa <= 1.0:  # also catches nan
                raise ValueError(f"{r['model']} {r['task']} seed {r.get('seed')}: p_accept must be a probability "
                                 f"from 0 to 1 (got {r.get('p_accept')!r})")
        accept[r["model"]][r["task"]].append(None if pa in (None, "") else pa)
        if pa not in (None, "") and ("patch" not in r or (r["patch"] or "").strip()):
            judged.add(r["model"])
    out: Dict[str, Dict[str, Any]] = {}
    for model, per_task in scores.items():
        missing = [t for t in tasks if t not in per_task]
        if missing:
            raise ValueError(f"{model}: no runs for {len(missing)} of {len(tasks)} tasks ({', '.join(missing[:3])}"
                             f"{'...' if len(missing) > 3 else ''}); a score needs the whole task set")
        task_logs = {t: statistics.mean(math.log(s) for s in per_task[t]) for t in tasks}
        out[model] = {"score": math.exp(sum(task_logs.values()) / len(tasks)),
                      "runs": sum(len(per_task[t]) for t in tasks),
                      "per_task": {t: math.exp(v) for t, v in task_logs.items()}}
        if gains:
            shares = [[share(s, gains[t]) for s in per_task[t]] for t in tasks]
            out[model]["gain"] = statistics.mean(statistics.mean(v) for v in shares)
            out[model]["gain_95"] = bootstrap(shares, draws)
            no_p = [(t, k) for t in tasks for k, (s, pa) in enumerate(zip(per_task[t], accept[model][t]))
                    if s > 1.0 and pa is None]
            out[model]["judged"] = model in judged
            if no_p:
                out[model]["mergeable_missing"] = no_p
            else:
                values = [[share(s, gains[t]) * (pa if s > 1.0 else 1.0)
                           for s, pa in zip(per_task[t], accept[model][t])] for t in tasks]
                out[model]["mergeable"] = statistics.mean(statistics.mean(v) for v in values)
                out[model]["mergeable_95"] = bootstrap(values, draws)
    return out


def markdown(scores: Dict[str, Dict[str, Any]], n_tasks: int) -> str:
    """One row per model. The Mergeable Score column is there when a judge gave any run a P(accept) (n/a for the
    models without a score, listed after the others); rows are sorted by it, then by the performance gain alone, then by
    the Score (x). With no P(accept) at all the column is left out: a model whose runs are all at 1x would otherwise
    show a 0 next to unjudged models with real gains."""
    merge = any(s.get("judged") for s in scores.values()) and any("mergeable" in s for s in scores.values())
    gain = all("gain" in s for s in scores.values())
    key = "gain" if gain else "score"
    cols = (["Mergeable Score (95% interval)"] if merge else []) + (
        ["Performance gain alone (95% interval)"] if gain else []) + ["Score (x)", "Runs"]
    lines = ["| Model | " + " | ".join(cols) + " |", "|---|" + "---:|" * len(cols)]
    order = sorted(scores.items(), key=lambda kv: (merge and "mergeable" not in kv[1],
                                                   -kv[1].get("mergeable", 0) if merge else 0, -kv[1][key]))
    for model, s in order:
        cells = [(f"{s[k]:.2f} ({s[k + '_95'][0]:.2f} to {s[k + '_95'][1]:.2f})" if k in s else "n/a")
                 for k in ("mergeable", "gain") if (k == "mergeable" and merge) or (k == "gain" and gain)]
        lines.append(f"| {model} | " + " | ".join(cells + [f"{s['score']:.2f}", str(s["runs"])]) + " |")
    return f"{n_tasks} tasks\n" + "\n".join(lines)
