"""Changes made outside this harness, as patches `pws score` can measure.

A change is a git diff against a task's base commit. It can be given as a GitHub link (a pull request, a commit or a
comparison), a .patch or .diff file, or a folder of such files. Each one is matched to its task and stored under
OUT/changes/, so what was scored stays beside the scores.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple

from . import paths

GITHUB = re.compile(r"^https://github\.com/([^/\s]+)/([^/\s]+?)(?:\.git)?/"
                    r"(pull/\d+|commit/[0-9a-fA-F]{7,40}|compare/[^?#\s]+?)(?:\.diff|\.patch|/files|/commits)?/?(?:[?#].*)?$")


def is_change(arg: str) -> bool:
    return arg.startswith(("https://", "http://")) or os.path.isdir(arg) or arg.endswith((".patch", ".diff"))


def fetch_github(url: str) -> Tuple[str, str]:
    """(owner/repo, diff) of a pull request, commit or comparison on github.com."""
    m = GITHUB.match(url)
    if not m:
        raise SystemExit(f"not a link this command can read: {url}. Give a GitHub pull request, commit or "
                         "comparison (https://github.com/OWNER/REPO/pull/N, .../commit/SHA, .../compare/A...B), or "
                         "save the diff to a file")
    owner, repo, what = m.groups()
    req = urllib.request.Request(f"https://github.com/{owner}/{repo}/{what}.diff",
                                 headers={"User-Agent": "pws"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return f"{owner}/{repo}", r.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as e:
        raise SystemExit(f"could not fetch {url}: {e}. A private repository cannot be read this way: save the diff "
                         "to a file (`git diff BASE_SHA > change.patch`) and give that file") from e


def touched(diff: str) -> List[str]:
    return sorted(set(re.findall(r"^\+\+\+ b/(\S+)", diff, re.M)) | set(re.findall(r"^--- a/(\S+)", diff, re.M)))


def targets(card: Dict[str, object]) -> List[str]:
    return [os.path.normpath(x) for x in card.get("target_files") or []]


def cards() -> Dict[str, Dict[str, object]]:
    out = {}
    for slug in sorted(os.listdir(paths.TASKS_DIR)):
        try:
            with open(os.path.join(paths.TASKS_DIR, slug, "task.json")) as f:
                out[slug] = json.load(f)
        except (OSError, ValueError):
            continue
    return out


def task_of(diff: str, repo: Optional[str], known: Dict[str, Dict[str, object]], where: str) -> str:
    """The task a change belongs to: the task of that project whose scored files the diff changes."""
    files = set(touched(diff))
    hit = [s for s, t in known.items() if files & set(targets(t))]
    if repo:  # a fork keeps the project's name, so the name alone is tried second
        same = [s for s in hit if str(known[s].get("repo", "")).lower() == repo.lower()] or \
               [s for s in hit if str(known[s].get("repo", "")).lower().split("/")[-1] == repo.lower().split("/")[-1]]
        if not same and not any(str(t.get("repo", "")).lower().split("/")[-1] == repo.lower().split("/")[-1]
                                for t in known.values()):
            raise SystemExit(f"{where}: no task is built on {repo} (`pws list pws-full`)")
        hit = same
    if len(hit) == 1:
        return hit[0]
    if not hit:
        raise SystemExit(f"{where}: the change touches none of a task's scored files ({', '.join(sorted(files)[:5])}). "
                         "Only changes to a task's target files are scored (`target_files` in its task.json)")
    raise SystemExit(f"{where}: the change fits more than one task ({', '.join(hit[:6])}). Say which with --task")


def collect(sources: List[str], task: Optional[str]) -> List[Tuple[str, str, str]]:
    """(task, where it came from, diff) for every change of the sources, in the order given. An empty diff is a
    change of nothing (it scores 1x); its task must be named, by the file or by --task."""
    known = cards()
    if task and task not in known:
        raise SystemExit(f"unknown task {task!r} (`pws list pws-full`)")
    found: List[Tuple[str, str, str]] = []

    def add(diff: str, where: str, repo: Optional[str] = None, name: Optional[str] = None) -> None:
        slug = task or (name if name in known else None)
        if slug and diff.strip() and not set(touched(diff)) & set(targets(known[slug])):
            raise SystemExit(f"{where}: the change touches none of {slug}'s scored files "
                             f"({', '.join(targets(known[slug]))})")
        if not slug and not diff.strip():
            raise SystemExit(f"{where}: an empty diff does not say which task it is for. Name the file <task>.patch "
                             "or pass --task")
        found.append((slug or task_of(diff, repo, known, where), where, diff))

    def read(path: str) -> str:
        with open(path, encoding="utf-8", errors="replace", newline="") as f:  # CRLF lines stay as they are
            return f.read()

    for src in sources:
        if src.startswith(("https://", "http://")):
            repo, diff = fetch_github(src)
            add(diff, src, repo=repo)
        elif os.path.isdir(src):
            before = len(found)
            for name in sorted(os.listdir(src)):
                path = os.path.join(src, name)
                if os.path.isdir(path):  # <task>/*.patch: several attempts at one task
                    for f in sorted(f for f in os.listdir(path) if f.endswith((".patch", ".diff"))):
                        add(read(os.path.join(path, f)), os.path.join(path, f), name=name)
                elif name.endswith((".patch", ".diff")):
                    add(read(path), path, name=os.path.splitext(name)[0])
            if len(found) == before:
                raise SystemExit(f"no .patch or .diff files in {src}")
        else:
            add(read(src), src, name=os.path.splitext(os.path.basename(src))[0])
    return found


def apply(diff: str, tree: str, files: List[str], check: bool = False) -> str:
    """Apply the diff's changes to the given files (a task's scored files) in the tree, or with `check` only see
    whether they would apply. The rest of the diff is left out: it is not scored, and a binary file or a file that
    has moved on must not stop the change. Returns "" when it worked (or the diff is empty), else git's reason."""
    if not diff.strip():
        return ""
    p = subprocess.run(["git", "apply", "--whitespace=nowarn", *(["--check"] if check else []),
                        *(f"--include={f}" for f in files), "-"], cwd=tree, input=diff.encode(), capture_output=True)
    return "" if p.returncode == 0 else (p.stderr.decode("utf-8", "replace").strip()[:300] or "git apply failed")
