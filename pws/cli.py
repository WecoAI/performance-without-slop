"""pws command line.

    pws list [SET]                      tasks of a set (pws: the 20 tasks; pws-full: 145)
    pws setup TASK|SET                  check out the repository at its base commit and build its uv env
    pws run TASK|SET --model M [--seeds 1,2,3]          goal mode, the default harness (pws/goal.py)
    pws run TASK|SET --arm aide-85|pi --model M --prompt-dir DIR     the step-loop harnesses
    pws score RUNS.jsonl|RUNS.csv [--set pws]   Mergeable Score, performance gain alone (95%
                                                 intervals) and Score (x). With ANTHROPIC_API_KEY and GEMINI_API_KEY
                                                 set, the two judges first rate every change not judged yet
                                                 (accept.jsonl beside the runs); --no-judge skips that
    pws score CHANGE... [--model NAME]  the same for changes made elsewhere: a link to a GitHub pull request,
                                                 commit or comparison, a .patch or .diff file, or a folder of them
                                                 is matched to its task, measured, judged and scored
    pws eval TASK                       one measurement of the merged PR against the original code, to check a
                                                 machine or a card; --noise: the original code against itself;
                                                 --selftest: the evaluator's control suite for the task
    pws harbor-export TASK|SET --out DIR   write the tasks as Harbor tasks (docs/HARBOR.md)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional

from . import scoring
from .harbor import export as harbor_export
from .paths import TASKS_DIR, baseline_dir
from .tasks import DEFAULT_SET, load_task, resolve, taskset


def load_env_file(path: str = ".env") -> None:
    """Variables of a .env file in the folder the command runs from (KEY=VALUE lines). A variable that is already
    set keeps its value. An unquoted value ends at a ` #` comment."""
    if not os.path.isfile(path):
        return
    with open(path) as f:
        for line in f:
            name, eq, value = line.strip().removeprefix("export ").partition("=")
            if eq and name.strip() and not name.startswith("#"):
                value = value.strip()
                if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                else:
                    value = re.split(r"\s+#", value, maxsplit=1)[0]
                os.environ.setdefault(name.strip(), value)


def _cores(s: Optional[str]) -> Optional[List[int]]:
    if not s:
        return None
    out: List[int] = []
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out


def cmd_list(a) -> int:
    for slug in taskset(a.set):
        t = load_task(slug)
        print(f"{slug:80s} {t['kind']:18s} {t.get('difficulty', ''):7s} {t['repo']}")
    return 0


def cmd_setup(a) -> int:
    from .setup_task import setup
    slugs, failed = resolve(a.target), []
    for slug in slugs:
        try:
            setup(slug, force=a.force)
        except (subprocess.CalledProcessError, OSError) as e:
            if len(slugs) == 1:
                raise
            print(f"FAILED {slug}: {e}", file=sys.stderr, flush=True)
            failed.append(slug)
    if failed:
        print(f"{len(failed)} of {len(slugs)} tasks were not set up: {' '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


def merged_pr_tree(slug: str, dest: str) -> str:
    """A copy of the original tree with the task's merged PR applied (target files only)."""
    shutil.copytree(baseline_dir(slug), dest, symlinks=True)
    patch = os.path.join(TASKS_DIR, slug, "card", "positive.patch")
    if not os.path.exists(patch):
        patch = os.path.join(TASKS_DIR, slug, "merged_pr.diff")
    includes = [f"--include={t}" for t in load_task(slug)["target_files"]]
    subprocess.run(["git", "-C", dest, "apply", *includes, os.path.abspath(patch)], check=True)
    return dest


def cmd_eval(a) -> int:
    from .evaluate import check_ready, evaluate, selftest
    if a.json and not a.selftest:
        raise SystemExit("--json goes with --selftest")
    if a.selftest and a.timeout:
        raise SystemExit("--timeout does not apply to --selftest")
    timeout = a.timeout or 1800
    if a.selftest:
        return selftest(a.task, out_json=a.json, cores=_cores(a.cores))
    if a.noise:
        r = evaluate(a.task, baseline_dir(a.task), mode="noise", cores=_cores(a.cores), timeout_s=timeout)
    else:
        check_ready(a.task)
        with tempfile.TemporaryDirectory(prefix="pws-cand-") as tmp:
            r = evaluate(a.task, merged_pr_tree(a.task, os.path.join(tmp, "tree")), cores=_cores(a.cores), timeout_s=timeout)
        if r.get("valid") and r.get("ratio"):
            r["improvement_x"] = round(1.0 / r["ratio"], 4)
    print(json.dumps(r, indent=1))
    return 0 if r.get("valid") else 1


def busy_warning() -> Optional[str]:
    """A line for the user when the machine is already busy: timings are noisier there, and nothing waits for it."""
    try:
        load, cpus = os.getloadavg()[0], os.cpu_count() or 1
    except (AttributeError, OSError):
        return None
    if load <= cpus / 2:
        return None
    return (f"warning: this machine is busy (load {load:.1f} on {cpus} CPUs): measurements will be noisier and more "
            "of them rejected. Run on an idle machine for scores you want to compare.")


def make_agent(a):
    from . import pricing
    from .agents import CommandAgent, PiAgent
    if a.agent == "command":
        return CommandAgent(a.agent_cmd)
    if a.price:
        i, c, o = (float(x) for x in a.price.split(","))
        rates = pricing.Rates(i, c, o)
    else:
        try:
            rates = pricing.rates_for(a.model)
        except KeyError as e:
            raise SystemExit(e.args[0])
    agent = PiAgent(a.model, rates, effort=a.effort)
    agent.check()
    print(f"model endpoint: {agent.base_url} ({agent.source}, {agent.api_type})", flush=True)
    return agent


def cmd_run(a) -> int:
    from . import prompts
    if a.prompt_dir:
        os.environ[prompts.ENV] = os.path.abspath(a.prompt_dir)
    slugs = resolve(a.target)
    if a.arm == "goal":
        from . import goal
        from .evaluate import check_ready
        if a.agent != "pi":
            raise SystemExit("--arm goal runs one Pi session: --agent command is for the aide-85 and pi arms")
        prompts.goal_template(), prompts.goal_reminder()  # a broken prompt directory fails before any setup
        for slug in slugs:
            check_ready(slug)
    else:
        from .loop import ARMS, run
        from .harnesses import HARNESS_REGISTRY
        prompts.check(HARNESS_REGISTRY[ARMS[a.arm]].prompt_name)  # these prompts are not included: fail before any setup
    agent = make_agent(a)
    if a.arm != "goal" or a.sandbox == "none":
        print("warning: the agent of this run is not sandboxed: it runs shell commands with your permissions. "
              "Use a machine or a user account that holds nothing you need to protect.", file=sys.stderr, flush=True)
    max_cost = None if a.max_cost <= 0 else a.max_cost
    os.makedirs(a.out, exist_ok=True)
    out_file = os.path.join(a.out, "runs.jsonl")
    done = set()
    if os.path.exists(out_file):
        with open(out_file) as f:
            for line in f:
                r = json.loads(line)
                done.add((r["task"], r["arm"], r["model"], int(r["seed"])))
    seeds = [int(s) for s in a.seeds.split(",") if s]
    for slug in slugs:
        for seed in seeds:
            if (slug, a.arm, a.model, seed) in done:
                print(f"skip {slug} seed {seed}: already in {out_file}")
                continue
            print(f"RUN {a.arm} {a.model} {slug} seed {seed}", flush=True)
            if busy_warning():
                print(busy_warning(), file=sys.stderr, flush=True)
            if a.arm == "goal":
                rec = goal.run(slug, agent, a.model, seed, a.out, max_cost_usd=max_cost, max_wall_s=a.max_wall,
                               cores=_cores(a.cores), sandbox=a.sandbox)
            else:
                rec = run(slug, a.arm, agent, a.model, seed, a.out, max_cost_usd=max_cost, max_wall_s=a.max_wall,
                          cores=_cores(a.cores))
            with open(out_file, "a") as f:
                f.write(json.dumps(rec) + "\n")
            print(f"DONE {slug} seed {seed}: score {rec['score']:.3f}x, ${rec['cost_usd']:.3f}, {rec['stopped_by']}"
                  + (f" (partial: {rec['error']})" if rec.get("error") else ""))
    return 0


def measure_patches(sources: List[str], a) -> str:
    """Measure every change of the sources that is not in OUT/runs.jsonl yet; returns that file. A change is known
    by its task, the model name and the diff itself, so the same command continues, and a new diff is a new run."""
    import hashlib

    from . import changes, goal
    from .evaluate import check_ready
    found = changes.collect(sources, a.task)
    for slug in sorted({t[0] for t in found}):
        try:
            check_ready(slug)
        except SystemExit:  # first change of this task on this machine: check out its base commit, build its environment
            from .setup_task import setup
            print(f"setting up {slug} (once per machine)", flush=True)
            setup(slug)
    # every diff is checked against its base commit before anything is measured
    bad = [(where, why) for slug, where, diff in found if (why := changes.apply(diff, baseline_dir(slug), changes.targets(load_task(slug)), check=True))]
    if bad:
        raise SystemExit("\n".join(f"{where}: does not apply to the task's base commit: {why}" for where, why in bad)
                         + "\nRebase the change onto `base_sha` of the task's task.json, or leave it out.")
    os.makedirs(a.out, exist_ok=True)
    out_file = os.path.join(a.out, "runs.jsonl")
    done, last = set(), {}
    if os.path.exists(out_file):
        with open(out_file) as f:
            for r in map(json.loads, filter(str.strip, f)):
                if r.get("seed") is None:
                    continue
                if not r.get("eval_failed"):  # a measurement that was not the change's result is made again
                    done.add((r["task"], r["model"], r.get("change_sha256")))
                last[r["task"], r["model"]] = max(last.get((r["task"], r["model"]), 0), int(r["seed"]))
    if a.sandbox == "none":
        print("warning: --sandbox none: the project's tests run the changed code with your permissions", file=sys.stderr)
    if busy_warning():
        print(busy_warning(), file=sys.stderr, flush=True)
    for slug, where, diff in found:
        sha = hashlib.sha256(diff.encode("utf-8", "surrogatepass")).hexdigest()
        if (slug, a.model, sha) in done:
            print(f"skip {slug}: this change is already in {out_file} ({where})")
            continue
        seed = last[slug, a.model] = last.get((slug, a.model), 0) + 1
        path = os.path.join(a.out, "diffs", slug, f"{a.model.replace('/', '_')}__seed{seed}.patch")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(diff)
        with open(path[:-6] + ".source", "w", encoding="utf-8") as f:
            f.write(where + "\n")
        print(f"CHANGE {a.model} {slug} seed {seed} ({where})", flush=True)
        rec = goal.score_patch(slug, diff, a.model, seed, a.out, cores=_cores(a.cores), sandbox=a.sandbox)
        rec.update(change_sha256=sha, change_source=where)
        with open(out_file, "a") as f:
            f.write(json.dumps(rec) + "\n")
        note = ""
        if not rec.get("eval_failed"):
            done.add((slug, a.model, sha))
        else:
            note = f" (not counted: {rec.get('error')}; run the command again on a quieter machine)"
        if not note and diff.strip() and not (rec["submits"] and rec["submits"][-1]["accepted"]):
            note = " (not submitted, so 1x: " + ((rec["submits"] or [{}])[-1].get("reason") or "not measured") + ")"
        print(f"DONE {slug} seed {seed}: score {rec['score']:.3f}x{note}")
    return out_file


def score_patches(a) -> List[str]:
    """`score CHANGE...`: measure the changes (GitHub links, patch files, folders of them), judge them when the
    judges' keys are set, and return the runs file for the table."""
    from . import changes
    if not all(changes.is_change(r) for r in a.runs):
        raise SystemExit("give either runs files, or changes (GitHub links, .patch or .diff files, folders of them)")
    out_file = measure_patches(a.runs, a)
    if not a.no_judge and not judge_keys():
        print("not judged: set ANTHROPIC_API_KEY and GEMINI_API_KEY for the Mergeable Score; the performance gain "
              "is scored without them", file=sys.stderr)
    return [out_file]


def judge_keys() -> bool:
    return all((os.environ.get(k) or "").strip() for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"))


def judge(files: List[str], a, models=None) -> int:
    """Before the table: the two judges rate every change of these runs.jsonl files that has a gain and no judgment
    yet (a paid call per change; nothing to do when all are judged). Skipped with --no-judge or without the keys."""
    from .acceptance.run import accept
    files = [p for p in files if p.endswith(".jsonl")]
    if a.no_judge or not files or not judge_keys():
        return 0
    return accept(files, models=models)


def mergeable_missing_reasons(runs: List[Dict], tasks: List[str], models: List[str]) -> str:
    """Why runs with a gain have no P(accept), by cause, each with what can be done about it."""
    from .acceptance import has_task
    from .acceptance.run import step_arm
    causes: Dict[str, int] = {}
    for r in runs:
        if r["model"] not in models or r["task"] not in tasks or r.get("p_accept") not in (None, ""):
            continue
        s = r["score"] if r.get("score") not in (None, "") else scoring.run_score(r.get("rescores") or [])
        if float(s) <= 1.0:
            continue
        if not has_task(r["task"]):
            why = "on tasks outside the 20 of PWS (the predictor has task items for its 20 tasks only)"
        elif step_arm(r):
            why = "of the aide-85 and pi arms (only goal-mode runs are judged)"
        elif r.get("_not_jsonl"):
            why = "read from a CSV or JSON file (the judges read the runs.jsonl that `pws run` wrote)"
        else:
            why = ("not judged yet (run `pws score` again, with ANTHROPIC_API_KEY and GEMINI_API_KEY set and "
                   "without --no-judge)")
        causes[why] = causes.get(why, 0) + 1
    return "; ".join(f"{n} run(s) with a gain {why}" for why, n in causes.items()) + "."


def cmd_score(a) -> int:
    from .acceptance import predictor
    from .acceptance.run import accept_path, judgment_key, load_accept, unchanged_gain
    runs = []
    from . import changes
    own = any(changes.is_change(p) for p in a.runs)  # changes made elsewhere, not runs files
    paths = score_patches(a) if own else a.runs
    stopped = judge(paths, a, models={a.model} if own else None)  # 1 when a judgment is missing (refused or unusable): the table still prints
    for path in paths:
        with open(path) as f:
            if path.endswith(".jsonl"):
                part = [json.loads(l) for l in f if l.strip()]
                acc = load_accept(accept_path(path))  # the judgments made so far
                for r in part:
                    if unchanged_gain(r):  # no change to judge: P(accept) = 1, as in the published scores
                        r["p_accept"] = 1.0
                for r in part if acc else []:
                    if r.get("seed") is None or r.get("score") is None or r.get("p_accept") not in (None, ""):
                        continue
                    j = acc.get(judgment_key(r))  # the judgment of this very change, under the current predictor
                    if j is not None and j.get("usable") and j.get("predictor") == predictor()["version"]:
                        r["p_accept"] = j["p_accept"]
                runs += part
            else:
                if path.endswith(".csv"):  # model,task,seed,score[,p_accept]: the form of results/*_runs.csv
                    part = list(csv.DictReader(f))
                else:
                    data = json.load(f)
                    part = data if isinstance(data, list) else [data]
                runs += [dict(r, _not_jsonl=True) for r in part]
    failed = [r for r in runs if r.get("eval_failed")]
    for r in failed:  # a check failed on the evaluator's side: the score is not the agent's result
        print(f"left out: {r['task']} {r['model']} seed {r['seed']} (evaluator failure: {r.get('error')}); "
              "check its patch, or delete its line and run it again", file=sys.stderr)
    runs = [r for r in runs if not r.get("eval_failed")]
    tasks = taskset(a.set)
    gains = {t: load_task(t)["merged_pr_gain_x"] for t in tasks}
    if own:
        runs = [r for r in runs if r["model"] == a.model]  # the folder may hold changes scored under other names
        print("\n| Task | Change | Gain (x) | P(accept) |\n|---|---:|---:|---:|")
        for r in runs:
            p = r.get("p_accept")
            print(f"| {r['task']} | {r['seed']} | {float(r['score']):.3f} | {'not judged' if p is None else f'{p:.2f}'} |")
        have = {r["task"] for r in runs}
        if not set(tasks) <= have:
            print(f"\nNo score for the set: it needs a change for each of the {len(tasks)} tasks of {a.set}, and "
                  f"this covers {len(set(tasks) & have)}.")
            return stopped
        print()
    try:
        scores = scoring.model_scores(runs, tasks, gains)
    except ValueError as e:
        print(f"not scored: {e}", file=sys.stderr)
        return 1
    missing = sorted(m for m, s in scores.items() if "mergeable_missing" in s)
    if missing:
        print(f"no Mergeable Score for {', '.join(missing)}: " + mergeable_missing_reasons(runs, tasks, missing),
              file=sys.stderr)
    print(scoring.markdown(scores, len(tasks)))
    return stopped


def main(argv: Optional[List[str]] = None) -> int:
    load_env_file()  # first: some options take their default from the environment
    ap = argparse.ArgumentParser(prog="pws", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("harbor-export"); harbor_export.add_arguments(p); p.set_defaults(f=harbor_export.run)
    p = sub.add_parser("list"); p.add_argument("set", nargs="?", default=DEFAULT_SET); p.set_defaults(f=cmd_list)
    p = sub.add_parser("setup"); p.add_argument("target"); p.add_argument("--force", action="store_true")
    p.set_defaults(f=cmd_setup)
    p = sub.add_parser("eval", help="one measurement of a task's merged PR, for checking a machine or a card")
    p.add_argument("task"); p.add_argument("--cores")
    p.add_argument("--timeout", type=int, help="seconds (default 1800)")
    what = p.add_mutually_exclusive_group()
    what.add_argument("--noise", action="store_true", help="measure the original code against itself")
    what.add_argument("--selftest", action="store_true", help="run the evaluator's control suite for the task")
    p.add_argument("--json", help="with --selftest: write the suite's result to this file")
    p.set_defaults(f=cmd_eval)
    p = sub.add_parser("run")
    p.add_argument("target", help="a task slug or a task set")
    p.add_argument("--arm", choices=["goal", "aide-85", "pi"], default="goal",
                   help="harness: goal (one Pi session with measure / submit / watch; the default), aide-85 or pi")
    p.add_argument("--model", required=True)
    p.add_argument("--prompt-dir", help="your prompt templates (default: $PWS_PROMPT_DIR). Optional for "
                                        "goal, which has built-in defaults; required for aide-85 and pi")
    p.add_argument("--agent", choices=["pi", "command"], default="pi", help="aide-85 and pi arms: the step's editor")
    p.add_argument("--agent-cmd", default="")
    p.add_argument("--effort", default="default",
                   help="Pi thinking level (default: goal uses the level recorded for the model in goal.py)")
    p.add_argument("--sandbox", choices=["bwrap", "none"], default="bwrap",
                   help="goal: the agent's sandbox (bubblewrap); none is for tests and debugging")
    p.add_argument("--price", help="INPUT,CACHED,OUTPUT $ per 1M tokens, for a model not in pricing.py")
    p.add_argument("--seeds", default="1")
    p.add_argument("--max-cost", type=float, default=5.0, help="$ at list price per run (0 = no cap)")
    p.add_argument("--max-wall", type=float, default=3600, help="seconds per run")
    p.add_argument("--cores")
    p.add_argument("--out", default="runs")
    p.set_defaults(f=cmd_run)
    p = sub.add_parser("score", help="judge and score runs files; or measure, judge and score changes made "
                                     "elsewhere (GitHub links, patch files)")
    p.add_argument("runs", nargs="+", help="runs.jsonl or .csv files; or changes: links to a GitHub pull request, "
                                           "commit or comparison, .patch or .diff files, or folders of them")
    p.add_argument("--set", default=DEFAULT_SET)
    p.add_argument("--no-judge", action="store_true",
                   help="do not ask the two judges (they are asked when ANTHROPIC_API_KEY and GEMINI_API_KEY are set)")
    p.add_argument("--model", default="my-agent", help="for changes: the name the scores are reported under")
    p.add_argument("--task", help="for changes: the task they belong to, when it cannot be told from the diff")
    p.add_argument("--out", default="changes", help="for changes: where the diffs and the measured runs are kept "
                                                    "(a folder of their own, apart from the runs of `run`)")
    p.add_argument("--cores", help="for changes: the cores the measurements are pinned to")
    p.add_argument("--sandbox", choices=["bwrap", "none"], default="bwrap",
                   help="for changes: the sandbox of the project's tests")
    p.set_defaults(f=cmd_score)
    a = ap.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
