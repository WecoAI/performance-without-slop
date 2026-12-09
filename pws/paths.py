"""Where things live. Every path can be moved with an environment variable."""
import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS_DIR = os.path.join(REPO_ROOT, "tasks")
TASKSETS_FILE = os.path.join(REPO_ROOT, "tasksets.toml")
EVALUATOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evaluator")


def cache_root() -> str:
    return os.path.abspath(os.environ.get("PWS_CACHE", os.path.join(REPO_ROOT, "cache")))


def targets_root() -> str:
    """Pristine checkouts of each task's repository at its base commit: <root>/<slug>/baseline."""
    return os.path.abspath(os.environ.get("PWS_TARGETS_ROOT", os.path.join(cache_root(), "targets")))


def envs_root() -> str:
    """One uv virtual environment per task: <root>/<slug>/bin/python."""
    return os.path.abspath(os.environ.get("PWS_ENVS_ROOT", os.path.join(cache_root(), "envs")))


def eval_lock() -> str:
    """The file lock goal mode holds while it measures, so that runs started side by side on one machine never time
    code at the same moment."""
    return os.path.abspath(os.environ.get("PWS_EVAL_LOCK", os.path.join(cache_root(), "eval.lock")))


def baseline_dir(slug: str) -> str:
    return os.path.join(targets_root(), slug, "baseline")


def task_python(slug: str) -> str:
    return os.path.join(envs_root(), slug, "bin", "python")


def card_dir(slug: str) -> str:
    return os.path.join(TASKS_DIR, slug, "card")
