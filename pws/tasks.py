"""Task sets (tasksets.toml) and task definitions (tasks/<slug>/)."""
from __future__ import annotations

import json
import os
import tomllib
from typing import Any, Dict, List

from .paths import TASKS_DIR, TASKSETS_FILE, card_dir

DEFAULT_SET = "pws"


def load_tasksets() -> Dict[str, Dict[str, Any]]:
    with open(TASKSETS_FILE, "rb") as f:
        return tomllib.load(f).get("sets", {})


def taskset(name: str = DEFAULT_SET) -> List[str]:
    sets = load_tasksets()
    if name not in sets:
        raise SystemExit(f"unknown task set {name!r}; known: {', '.join(sorted(sets))}")
    slugs = list(sets[name]["tasks"])
    missing = [s for s in slugs if not os.path.isdir(os.path.join(TASKS_DIR, s))]
    if missing:
        raise SystemExit(f"task set {name!r} names tasks with no directory: {missing}")
    return slugs


def resolve(name_or_slug: str) -> List[str]:
    """A task set name, or one task slug."""
    if os.path.isdir(os.path.join(TASKS_DIR, name_or_slug)):
        return [name_or_slug]
    return taskset(name_or_slug)


def load_task(slug: str) -> Dict[str, Any]:
    path = os.path.join(TASKS_DIR, slug, "task.json")
    if not os.path.exists(path):
        raise SystemExit(f"no task {slug!r} (looked for {path})")
    with open(path) as f:
        return json.load(f)


def load_card(slug: str) -> Dict[str, Any]:
    with open(os.path.join(card_dir(slug), "card.json")) as f:
        return json.load(f)


def workload_source(slug: str) -> str:
    with open(os.path.join(card_dir(slug), "workload.py")) as f:
        return f.read()
