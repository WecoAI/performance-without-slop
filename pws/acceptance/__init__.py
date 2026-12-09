"""The acceptance predictor: the chance that a project's maintainers would merge a run's change, P(accept).

Two judges (Claude Sonnet 5.5 and Gemini 4 Neon, `judges.py`) read the change as a pull request (`judge_input.py`) and
score it on a rubric (`rubric.md`). The predictor (`predictor.json`) turns four of the items into P(accept):

    P(accept) = sigmoid( alpha_t + w_C1 * z(C1) + w_C3 * z(C3) )
    alpha_t   = b + w_V3 * z(V3_t) + w_V4 * z(V4_t)

with z(x) = (x - mean) / sd on the pull requests the predictor was fitted on, C1 (fit with the maintainer's design)
and C3 (readability) the run's own scores, each the mean of the two judges, and V3 (breadth) and V4 (user-visible
effect) the task's: the mean over the judged changes of the published results on that task, so they are the same for
every model. A task without them (any task outside the 20 of PWS) has no P(accept).
"""
from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from typing import Any, Dict, Optional

HERE = os.path.dirname(os.path.abspath(__file__))


@lru_cache(maxsize=1)
def predictor() -> Dict[str, Any]:
    with open(os.path.join(HERE, "predictor.json")) as f:
        return json.load(f)


def has_task(slug: str) -> bool:
    return slug in predictor()["tasks"]


def _z(p: Dict[str, Any], item: str, x: float) -> float:
    return (x - p["mean"][item]) / p["sd"][item]


def task_alpha(slug: str) -> float:
    p = predictor()
    t = p["tasks"][slug]
    return p["intercept"] + sum(p["weights"][k] * _z(p, k, t[k]) for k in ("V3", "V4"))


def p_accept(slug: str, c1: float, c3: float) -> Optional[float]:
    """P(accept) of a change on task `slug` with mean judge scores C1 and C3; None for a task with no intercept."""
    if not has_task(slug):
        return None
    p = predictor()
    x = task_alpha(slug) + p["weights"]["C1"] * _z(p, "C1", c1) + p["weights"]["C3"] * _z(p, "C3", c3)
    return 1.0 / (1.0 + math.exp(-x))
