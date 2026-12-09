"""A Harbor job's rewards as the rows `pws score` reads (model,task,seed,score).

    python -m pws.harbor.runs jobs/<job> [jobs/<job2> ...] [--model NAME] > runs.csv
    pws score runs.csv --set pws

Each trial folder of a job has a result.json with the task, the agent, the model and the verifier's rewards. A trial
without a reward (an agent or verifier error) is left out and named on stderr: run it again, because
`pws score` needs every task of the set. The seed column numbers the trials of one model on one task.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
from collections import defaultdict
from typing import Dict, Iterable, List, Optional

from ..paths import TASKS_DIR


def harbor_name(slug: str) -> str:
    """The [task] name the exporter gives a task (lower case, no underscores)."""
    return "pws/" + slug.lower().replace("__", "-").replace("_", "-")


def rows(job_dirs: Iterable[str], model: Optional[str] = None, log=None) -> List[Dict[str, object]]:
    log = log or sys.stderr
    by_name = {harbor_name(s): s for s in os.listdir(TASKS_DIR) if os.path.isdir(os.path.join(TASKS_DIR, s))}
    seeds: Dict[tuple, int] = defaultdict(int)
    out = []
    for path in sorted(p for d in job_dirs for p in glob.glob(os.path.join(d, "*", "result.json"))):
        with open(path) as f:
            r = json.load(f)
        folder = os.path.basename(str(((r.get("config") or {}).get("task") or {}).get("path") or "").rstrip("/"))
        slug = folder if folder in by_name.values() else by_name.get(r.get("task_name"))
        if not slug:
            print(f"skip {path}: not a PWS task ({r.get('task_name')})", file=log)
            continue
        reward = ((r.get("verifier_result") or {}).get("rewards") or {}).get("reward")
        if reward is None:
            print(f"no reward: {slug} ({os.path.dirname(path)}); run it again", file=log)
            continue
        agent = r.get("agent_info") or {}
        m = model or (agent.get("model_info") or {}).get("name") or agent.get("name") or "agent"
        seeds[m, slug] += 1
        out.append({"model": m, "task": slug, "seed": seeds[m, slug], "score": reward})
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("jobs", nargs="+", help="Harbor job folders (jobs/<job name>)")
    ap.add_argument("--model", help="name for the model column (default: the trial's model, else its agent)")
    a = ap.parse_args(argv)
    w = csv.DictWriter(sys.stdout, fieldnames=["model", "task", "seed", "score"], lineterminator="\n")
    w.writeheader()
    w.writerows(rows(a.jobs, a.model))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
