"""Build what one task needs on this machine: the repository at its base commit and a uv environment.

    baseline  <targets_root>/<slug>/baseline   git checkout of task.json base_sha, then the task's `prepare` steps
    env       <envs_root>/<slug>               uv venv (Python 3.12) with tasks/<slug>/requirements.txt

The task's own package is not installed: the evaluator puts the candidate tree first on sys.path, so the installed
packages only supply dependencies.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import List, Optional

from .paths import TASKS_DIR, baseline_dir, envs_root, task_python
from .tasks import load_task


TORCH_CPU = "https://download.pytorch.org/whl/cpu"    # the index of the `+cpu` pins in some requirements.txt


def uv_bin() -> str:
    uv = os.environ.get("UV") or shutil.which("uv")
    if not uv:
        raise SystemExit("uv is required: https://docs.astral.sh/uv/getting-started/installation/")
    return uv


def _run(cmd: List[str], **kw) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def checkout(slug: str, force: bool = False, dest: Optional[str] = None) -> str:
    """The task's repository at its base commit, in the baseline directory (or in `dest`)."""
    task = load_task(slug)
    base = dest or baseline_dir(slug)
    if os.path.isdir(os.path.join(base, ".git")) and not force:
        head = subprocess.run(["git", "-C", base, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head == task["base_sha"]:
            return base
    if os.path.exists(base):
        shutil.rmtree(base)
    os.makedirs(base)
    _run(["git", "init", "-q", base])
    _run(["git", "-C", base, "remote", "add", "origin", task["repo_url"]])
    _run(["git", "-C", base, "fetch", "-q", "--depth", "1", "origin", task["base_sha"]])
    _run(["git", "-C", base, "checkout", "-q", "FETCH_HEAD"])
    return base


def build_env(slug: str, force: bool = False) -> str:
    uv = uv_bin()
    env_dir = os.path.join(envs_root(), slug)
    py = task_python(slug)
    if force and os.path.exists(env_dir):
        shutil.rmtree(env_dir)
    if not os.path.exists(py):
        _run([uv, "venv", "-q", "--python", load_task(slug).get("python", "3.12"), env_dir])
    req = os.path.join(TASKS_DIR, slug, "requirements.txt")
    if os.path.exists(req) and os.path.getsize(req):
        env = None
        with open(req) as f:
            if "+cpu" in f.read():     # PyPI has no `+cpu` build
                env = dict(os.environ, UV_EXTRA_INDEX_URL=TORCH_CPU, UV_INDEX_STRATEGY="unsafe-best-match")
        _run([uv, "pip", "install", "-q", "--python", py, "-r", req], env=env)
    return py


def prepare(slug: str) -> None:
    """Steps some repositories need in the baseline tree before they import (a data directory, a compiled
    extension). They run once, before any candidate is copied, so baseline and candidate stay identical."""
    steps = load_task(slug).get("prepare") or []
    base, py = baseline_dir(slug), task_python(slug)
    for step in steps:
        cmd = step.replace("{python}", py).replace("{uv}", uv_bin())
        print("+", cmd, flush=True)
        subprocess.run(cmd, shell=True, check=True, cwd=base)


def setup(slug: str, force: bool = False) -> None:
    fresh = force or not os.path.isdir(os.path.join(baseline_dir(slug), ".git"))
    checkout(slug, force=force)
    build_env(slug, force=force)
    if fresh:
        prepare(slug)
    print(f"ready: {slug}\n  baseline {baseline_dir(slug)}\n  python   {task_python(slug)}")
