"""The judging step of `pws score`: P(accept) of every run's kept change, written to accept.jsonl beside
the runs.

A goal-mode run is judged when it has a gain (score above 1x) and a non-empty patch. Each judged run gets one line in
accept.jsonl with both judges' scores, their replies and P(accept). A line belongs to a run by its task, arm, model,
seed, patch (sha256) and score, so a run made again under the same seed is judged again, and `score` never applies
a P(accept) to another change. A run that is already there with usable judgments under the current predictor is
skipped, so the same command continues an interrupted job (a last line cut short by the interruption is dropped); a
run whose judgments were not usable is asked again. A request that a provider refuses (a bad key, no credit, an
unknown model) stops the job. One command at a time writes a folder's accept.jsonl. Runs at 1x need no judgment:
they add nothing to the Mergeable Score. A gain measured with an empty patch (noise on unchanged code)
counts with P(accept) = 1 in `score`, as in the published scores. aide-85 and pi runs are not judged: the input
tells the judges that the project's tests pass, which only goal mode checks.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

from .. import pricing
from ..paths import baseline_dir, cache_root
from ..tasks import load_task
from . import has_task, judge_input, judges, p_accept, predictor

ACCEPT_FILE = "accept.jsonl"


def run_key(r: Dict[str, Any]) -> Tuple[str, str, str, int]:
    return (r["task"], r.get("arm", ""), r["model"], int(r["seed"]))


def patch_sha256(patch: Optional[str]) -> str:
    return hashlib.sha256((patch or "").encode("utf-8", "surrogateescape")).hexdigest()  # as the file's bytes


def judgment_key(r: Dict[str, Any]) -> Tuple[Any, ...]:
    """A run (a line of runs.jsonl) or its judgment (a line of accept.jsonl): the run, its change and its score."""
    sha = r["patch_sha256"] if "patch_sha256" in r else patch_sha256(r.get("patch"))
    return run_key(r) + (sha, float(r["score"]))


def accept_path(runs_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(runs_path)), ACCEPT_FILE)


def load_accept(path: str) -> Dict[Tuple[Any, ...], Dict[str, Any]]:
    """The last line for each judged run (a run asked again appends a new line). A last line without its newline that
    is not a whole record (a write cut short) is left out; any other bad line is an error."""
    out: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    filled = [i for i, line in enumerate(lines) if line.strip()]
    for i in filled:
        try:
            r = json.loads(lines[i])
        except ValueError:
            if i == len(lines) - 1:  # the writer ends each record with its newline: this one was cut short
                break
            raise SystemExit(f"{path}: line {i + 1} is not a JSON record")
        out[judgment_key(r)] = r
    return out


def repair_tail(path: str) -> None:
    """Before appending: a last line without its newline is either a whole record (its newline is added) or one cut
    short by an interrupted write (only that line is cut off, in place)."""
    if not os.path.exists(path):
        return
    with open(path, "r+b") as f:
        data = f.read()
        if not data or data.endswith(b"\n"):
            return
        start = data.rfind(b"\n") + 1
        try:
            json.loads(data[start:])
            f.write(b"\n")
        except ValueError:
            f.truncate(start)
            print(f"{path}: dropped an incomplete last line (an interrupted write)", file=sys.stderr)


@contextlib.contextmanager
def writing(paths: List[str]) -> Iterator[None]:
    """Holds each accept.jsonl for this process: a second command on the same folder stops at once instead of
    judging the same changes again."""
    with contextlib.ExitStack() as stack:
        for path in sorted(set(paths)):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            lk = stack.enter_context(open(path + ".lock", "w"))
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit(f"another `pws score` is judging into {path}: let it finish first") from None
        yield


def needs_judging(r: Dict[str, Any]) -> bool:
    return float(r.get("score") or 1.0) > 1.0 and bool((r.get("patch") or "").strip())


def unchanged_gain(r: Dict[str, Any]) -> bool:
    """A gain measured on code the run left unchanged (an empty patch: noise around 1x). There is no change to judge;
    it counts with P(accept) = 1, the rule the published scores use for a run whose change was never judged."""
    return "patch" in r and float(r.get("score") or 1.0) > 1.0 and not (r.get("patch") or "").strip()


def step_arm(r: Dict[str, Any]) -> bool:
    """aide-85 and pi runs: the judges' input says the project's tests pass, which only goal mode checks."""
    return r.get("arm", "goal") != "goal"


def judge_tree(slug: str) -> str:
    """The task's repository at its base commit, read with git only: the baseline of `pws setup` when it is
    there, else a checkout of its own (one made in the baseline's place would make a later setup skip the task's
    prepare step)."""
    from ..setup_task import checkout
    base = baseline_dir(slug)
    if os.path.isdir(os.path.join(base, ".git")):
        head = subprocess.run(["git", "-C", base, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head == load_task(slug)["base_sha"]:
            return base
    return checkout(slug, dest=os.path.join(cache_root(), "judge", slug))


def judge_run(r: Dict[str, Any], tree: str, stop: Optional[threading.Event] = None,
              names=tuple(judges.JUDGES)) -> Dict[str, Any]:
    """Both judges on one run's change, side by side. A refusal by either sets `stop`, which ends the other's
    waits and retries at once."""
    slug = r["task"]
    text, info = judge_input.build(slug, load_task(slug), r["patch"], float(r["score"]), tree)
    recs: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(len(names)) as ex:
        futs = {n: ex.submit(judges.judge, n, text, stop.wait if stop else time.sleep, stop) for n in names}
        for n, fut in futs.items():
            recs[n] = fut.result()
    ok = all(recs[n]["usable"] for n in names)
    c1 = sum(recs[n]["scores"]["C1"] for n in names) / len(names) if ok else None
    c3 = sum(recs[n]["scores"]["C3"] for n in names) / len(names) if ok else None
    cost = 0.0
    for n in names:
        rates = pricing.rates_for(judges.JUDGES[n])
        cost += pricing.tokens_usd(rates, recs[n]["input_tokens"], 0, recs[n]["output_tokens"])
    return {"task": slug, "arm": r.get("arm", ""), "model": r["model"], "seed": int(r["seed"]),
            "score": float(r["score"]), "patch_sha256": patch_sha256(r["patch"]),
            "p_accept": p_accept(slug, c1, c3) if ok else None, "C1": c1, "C3": c3,
            "usable": ok, "predictor": predictor()["version"],
            "input_sha256": hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest(), "input_chars": info["chars"],
            "input_trims": info["trims"], "judge_cost_usd": round(cost, 6), "judges": recs}


def accept(runs_files: List[str], workers: int = 4, limit: Optional[int] = None,
           models: Optional[Set[str]] = None) -> int:
    """Judge the runs of the files that have a gain and no judgment yet; `models` keeps it to those models' runs."""
    if limit is not None and limit < 0:
        raise SystemExit("--limit must be 0 or more")
    for path in runs_files:
        if not path.endswith(".jsonl"):
            raise SystemExit(f"{path}: give the runs.jsonl that `pws run` wrote (the patches are in it)")
    with writing([accept_path(p) for p in runs_files]):
        return _accept(runs_files, workers, limit, models)


def _accept(runs_files: List[str], workers: int, limit: Optional[int], models: Optional[Set[str]]) -> int:
    jobs: List[Tuple[str, Dict[str, Any]]] = []
    refused_before: List[Tuple[str, Dict[str, Any]]] = []  # asked last, so that one run's input cannot block the rest
    queued = set()
    unsupported = set()
    step_runs = set()
    for path in runs_files:
        done = load_accept(accept_path(path))
        with open(path) as f:
            runs = [json.loads(line) for line in f if line.strip()]
        for r in runs:
            if not needs_judging(r) or (models and r.get("model") not in models):
                continue
            if step_arm(r):
                step_runs.add((accept_path(path), judgment_key(r)))
                continue
            if not has_task(r["task"]):
                unsupported.add(r["task"])
                continue
            prev = done.get(judgment_key(r))
            if prev and prev.get("usable") and prev.get("predictor") == predictor()["version"]:
                continue
            key = (accept_path(path), judgment_key(r))
            if key in queued:  # the same runs file given twice, or two files of one folder: judge it once
                continue
            queued.add(key)
            (refused_before if prev and prev.get("refused") else jobs).append((accept_path(path), r))
    if step_runs:
        print(f"no P(accept) for {len(step_runs)} run(s) of the aide-85 and pi arms: the judges' input says the project's "
              "tests pass, which only goal mode checks", file=sys.stderr)
    if unsupported:
        print(f"no P(accept) for {len(unsupported)} task(s) outside the 20 of PWS (the predictor has task "
              f"intercepts for its 20 tasks only): {', '.join(sorted(unsupported)[:5])}", file=sys.stderr)
    if limit is not None:
        jobs, refused_before = jobs[:limit], refused_before[:max(0, limit - len(jobs))]
    fresh, jobs = jobs, jobs + refused_before
    if not jobs:
        print("nothing to judge", file=sys.stderr)
        return 0
    for name in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        if not (os.environ.get(name) or "").strip():  # as judges._key reads it: blank is not a key
            raise SystemExit(f"{name} is not set: the two judges (Claude Sonnet 5.5, Gemini 4 Neon) need it")
    trees = {slug: judge_tree(slug) for slug in sorted({r["task"] for _, r in jobs})}  # no environment is built
    for out_path in {p for p, _ in jobs}:
        repair_tail(out_path)
    print(f"judging {len(jobs)} run(s) with Claude Sonnet 5.5 and Gemini 4 Neon ({workers} at a time)", file=sys.stderr, flush=True)
    lock = threading.Lock()
    stop = threading.Event()
    totals: Dict[str, Any] = {"n": 0, "usable": 0, "cost": 0.0, "refused": None}

    def one(job):
        out_path, r = job
        if stop.is_set():
            return
        rec = judge_run(r, trees[r["task"]], stop)
        refused = [n for n, j in rec["judges"].items() if j.get("refused")]
        with lock:
            totals["cost"] += rec["judge_cost_usd"]
            if refused and not totals["refused"]:  # nothing more can get a P(accept): the batch stops
                n = refused[0]
                totals["refused"] = f"{judges.JUDGES[n]}: {rec['judges'][n]['attempts'][-1]['meta'].get('error')}"
            if refused:  # recorded, so that the next command asks this run after the others
                rec["refused"] = True
            elif stop.is_set() and not rec["usable"]:  # cut short by another run's refusal: asked again next time
                return
            with open(out_path, "a") as f:
                f.write(json.dumps(rec) + "\n")
            totals["n"] += 1
            totals["usable"] += rec["usable"]
            pa = f"P(accept) {rec['p_accept']:.2f}" if rec["usable"] else "judgments not usable: run it again"
            print(f"  {r['task']} {r['model']} seed {r['seed']}: {pa} (C1 {rec['C1']}, C3 {rec['C3']}, "
                  f"${rec['judge_cost_usd']:.3f})", file=sys.stderr, flush=True)

    with ThreadPoolExecutor(max(1, workers)) as ex:
        list(ex.map(one, fresh))  # every other run is finished before a run refused earlier is asked again
        list(ex.map(one, refused_before))
    print(f"judged {totals['n']}, usable {totals['usable']}, ${totals['cost']:.2f} at list prices", file=sys.stderr)
    if totals["refused"]:
        print(f"stopped: the provider refused the request ({totals['refused']}); fix the cause (key, credit, model "
              "or endpoint) and run the same command again; it asks the refused run last", file=sys.stderr)
        return 1
    return 0 if totals["usable"] == totals["n"] else 1
