"""Export PWS tasks as Harbor tasks (https://docs.harborframework.com, task schema 1.4).

    pws harbor-export pws-full --out harbor-tasks-full/     # a task set, or one task slug
    harbor run -p harbor-tasks-full/<task> -a oracle   # applies the merged PR: reward about the task's merged_pr_gain_x
    harbor run -p harbor-tasks-full/<task> -a nop      # changes nothing: reward about 1.0

User guide: docs/HARBOR.md.

One Harbor task per PWS task:
  environment/Dockerfile   two images. The agent's: the repository at the base commit in /app (its working tree),
                           the task environment at /opt/pws/env built with uv from tasks/<slug>/requirements.txt
                           as `pws setup` builds it, the task's `prepare` steps, a read-only copy of the tree at
                           /opt/pws/baseline, and the commands measure, submit and watch (tools.py). Nothing of the
                           evaluator or the card is in it. The `evaluator` stage adds harness/ to the same base:
                           the image of the measuring service.
  environment/harness/     for the measuring service only: the modules of this package that the default harness's
                           tools need (sidecar.py), the task's evaluator, task.json and the card without the patches
  environment/docker-compose.yaml
                           the measuring service (`evaluator`, no network) beside the agent's container, and the
                           folder with the Unix socket the two share
  instruction.md           the default harness's task message (goal.build_prompt, so a prompt directory changes it
                           the same way) and a note on how the tools are called here. The workload is not shown.
  tests/                   grade.py and eval_launcher.py (this package), the task's frozen evaluator and its card
                           without the patches, copied as they are. Harbor uploads tests/ to the verifier only.
  solution/                solve.sh applying the merged PR to the target files, measuring and submitting it
                           (Harbor's oracle agent only)
  task.toml                `artifacts` is the answer file the measuring service writes when the agent has finished
                           (`[[verifier.collect]]`); separate verifier with no network: a fresh container of the
                           agent's image that receives only that file, so nothing of the agent's container reaches
                           the measurement

A task that cannot be exported is skipped and listed in EXPORT.json with the reason (see check_exportable).
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
from typing import Dict, List, Optional, Tuple

from .. import goal, prompts
from ..evaluate import SCRIPTS
from ..paths import EVALUATOR_DIR, TASKS_DIR
from ..setup_task import TORCH_CPU
from ..tasks import load_card, load_task, resolve
from . import grade, tools
from .runs import harbor_name

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.dirname(HERE)
GRADER_FILES = ("grade.py", "eval_launcher.py")
# What `import pws.harbor.sidecar` loads, and tools.py for the service's `finish` command: the files of this package
# in the measuring service's image (with the task's evaluator). A test imports the sidecar from these files alone.
SIDECAR_FILES = (
    "__init__.py", "paths.py", "tasks.py", "evaluate.py", "scoring.py", "pricing.py", "prompts.py",
    "prompt_template/goal.md", "prompt_template/goal_reminder.md", "changes.py", "loop.py", "harnesses/__init__.py",
    "harnesses/base.py", "harnesses/aide_85.py", "harnesses/vanilla.py", "agents/__init__.py", "agents/command.py",
    "agents/pi.py", "goal.py", "goal_sandbox.py", "harbor/__init__.py", "harbor/sidecar.py", "harbor/tools.py")
SERVICE = "evaluator"                 # the compose service that measures during the run
HARNESS = grade.STATE + "/harness"    # its copy of this package and the task, as a repository root (paths.REPO_ROOT)
PROFILE = "agent"                     # the service runs beside the agent only, not in the verifier's environment
# Pinned by multi-arch index digest, so every build of a task gets the same base.
BASE_IMAGE = "ubuntu:24.04@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"
UV_IMAGE = "ghcr.io/astral-sh/uv:0.11.28@sha256:0f36cb9361a3346885ca3677e3767016687b5a170c1a6b88465ec14aefec90aa"
STATE = grade.STATE
ENV_PYTHON = grade.PYTHON
CARD_SKIP_SUFFIXES = (".patch",)     # the merged PR and the controls stay out of tests/; the merged PR goes to solution/


class Skip(Exception):
    pass


def harness_files(path: str) -> Tuple[str, ...]:
    """An evaluator's HARNESS_FILES (the files FREEZE.json pins), read from its source without importing it, so the
    export never drifts from what the evaluator needs."""
    with open(path) as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "HARNESS_FILES":
            return tuple(ast.literal_eval(node.value))
    raise RuntimeError(f"{path} has no HARNESS_FILES")


FAMILIES = {name: {"dir": os.path.dirname(path), "script": os.path.basename(path), "files": harness_files(path)}
            for name, path in SCRIPTS.items()}
# The allocation counter each of these evaluators compiles on first use: (module, function). grade.py calls it as
# root before the first check (grade.setup), so the evaluator user never compiles or replaces it.
SHIMS = {"mm_eval": ("mm_eval", "shim_path"), "census": ("pb_eval", "census_shim_path")}


def harness_file_path(fam: dict, fn: str) -> str:
    """A HARNESS_FILES entry: the evaluator's own folder first (census/), then the shared evaluator folder. The
    export copies every name into one tests/evaluator/ folder, where the census evaluator looks first too."""
    for d in (fam["dir"], EVALUATOR_DIR):
        if os.path.isfile(os.path.join(d, fn)):
            return os.path.join(d, fn)
    raise FileNotFoundError(fn)


def check_exportable(slug: str) -> Tuple[dict, dict]:
    task, card = load_task(slug), load_card(slug)
    fam = task.get("evaluator", "pb_eval")
    if fam not in FAMILIES:
        raise Skip(f"unknown evaluator {fam!r}")
    if not os.path.exists(os.path.join(TASKS_DIR, slug, "requirements.txt")):
        raise Skip("no requirements.txt")
    return task, card


def merged_pr_patch(slug: str) -> str:
    """The patch `pws eval TASK` applies as the reference (cli.merged_pr_tree)."""
    patch = os.path.join(TASKS_DIR, slug, "card", "positive.patch")
    return patch if os.path.exists(patch) else os.path.join(TASKS_DIR, slug, "merged_pr.diff")


def requirements(slug: str) -> List[str]:
    path = os.path.join(TASKS_DIR, slug, "requirements.txt")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]


def prepare_script(task: dict) -> str:
    """task.json `prepare` (what a plain checkout lacks: a compiled extension, generated modules, a data folder), with
    the placeholders `pws setup` fills in. Empty when the task has none."""
    steps = [s.replace("{python}", ENV_PYTHON).replace("{uv}", "uv") for s in task.get("prepare") or []]
    return "".join(f"{s}\n" for s in ["#!/bin/sh", "set -e", *steps]) if steps else ""


def dockerfile(task: dict, card: dict, reqs: List[str], agent_timeout_s: int) -> str:
    apt = " ".join(["python3", "git", "ca-certificates", "build-essential", "bubblewrap", *task.get("system_packages", [])])
    slug = task["slug"]
    lines = [
        f"FROM {BASE_IMAGE} AS task",
        "# python3 runs the verifier and the evaluator (standard library only); bubblewrap is the sandbox the evaluator",
        "# runs each timed process in; gcc builds the evaluator's allocation counters",
        f"RUN apt-get update && apt-get install -y --no-install-recommends {apt} \\",
        "    && rm -rf /var/lib/apt/lists/*",
        "# the repository at the task's base commit: the agent's working tree",
        f"RUN git init -q /app && git -C /app fetch -q --depth 1 {task['repo_url']} {task['base_sha']} \\",
        f"    && git -C /app checkout -q FETCH_HEAD && mkdir -p {STATE}",
    ]
    install = f"uv pip install -q --python {ENV_PYTHON} -r {STATE}/requirements.txt"
    if any("+cpu" in r for r in reqs):     # plain `uv pip install` finds no `+cpu` build on PyPI
        install = f"UV_EXTRA_INDEX_URL={TORCH_CPU} UV_INDEX_STRATEGY=unsafe-best-match {install}"
    lines += ["# the task environment: a uv-managed interpreter (it has the headers that `prepare` steps compiling an",
              "# extension need; Ubuntu's python3 above has none, and uv would otherwise pick it) and requirements.txt",
              f"COPY --from={UV_IMAGE} /uv /usr/local/bin/uv",
              "ENV UV_PYTHON_PREFERENCE=only-managed UV_PYTHON_INSTALL_DIR=/opt/uv-python UV_CACHE_DIR=/tmp/uv-cache \\",
              "    UV_LINK_MODE=copy",
              f"COPY requirements.txt {STATE}/requirements.txt",
              f"RUN uv venv -q --python {task.get('python', '3.12')} {STATE}/env" + (f" \\\n    && {install}" if reqs else "")]
    if task.get("prepare"):
        lines += ["# task.json `prepare`: what a plain checkout lacks, built before the baseline copy so that both trees match",
                  f"COPY prepare.sh {STATE}/prepare.sh",
                  f"RUN cd /app && sh {STATE}/prepare.sh"]
    socket_dir, run_dir = os.path.dirname(tools.SOCKET), os.path.dirname(grade.ANSWER)
    lines += ["# the pristine tree the evaluator measures against (the verifier is a fresh container of this image), the",
              "# unprivileged user the evaluator runs as, and the folder for the socket of the measuring service;",
              "# /opt/pws stays root-owned",
              f"RUN cp -a /app {STATE}/baseline && chmod -R a-w {STATE}/baseline && rm -rf /tmp/uv-cache \\",
              f"    && useradd --system --no-create-home --shell /usr/sbin/nologin {grade.EVAL_USER} \\",
              f"    && install -d -o {grade.EVAL_USER} -g {grade.EVAL_USER} {socket_dir}",
              "",
              "# The measuring service (docker-compose.yaml, service `evaluator`): the default harness's measure, submit",
              "# and watch, with the evaluator and the card. Laid out as `pws setup` lays a task out, with a baseline",
              "# whose copies the service's user can write to. The agent's image below is not built from this stage.",
              f"FROM task AS {SERVICE}",
              f"COPY harness {HARNESS}",
              f"RUN chmod -R u+w {STATE}/baseline && mkdir -p {STATE}/targets/{slug} {STATE}/envs \\",
              f"    && ln -s {STATE}/baseline {STATE}/targets/{slug}/baseline && ln -s {STATE}/env {STATE}/envs/{slug} \\",
              f"    && install -d -o {grade.EVAL_USER} -g {grade.EVAL_USER} {run_dir} \\",
              f"    && ln -s {HARNESS}/pws/harbor/tools.py /usr/local/bin/finish",
              f"ENV PWS_TARGETS_ROOT={STATE}/targets PWS_ENVS_ROOT={STATE}/envs PWS_CACHE={run_dir} HOME={run_dir} \\",
              "    PYTHONUNBUFFERED=1",
              f"USER {grade.EVAL_USER}",
              f"WORKDIR {HARNESS}",
              "CMD " + json.dumps(["python3", "-m", "pws.harbor.sidecar", slug, "--socket", tools.SOCKET, "--answer",
                                   grade.ANSWER, "--max-wall-s", str(agent_timeout_s)]),
              "",
              "# The agent's image: the commands that reach the measuring service, and the shell the default harness",
              "# gives its agent (the task interpreter first on PATH, the tree importable).",
              "FROM task",
              "COPY tools.py /usr/local/bin/measure",
              "RUN ln -s measure /usr/local/bin/submit && ln -s measure /usr/local/bin/watch",
              f"ENV PATH={os.path.dirname(ENV_PYTHON)}:$PATH VIRTUAL_ENV={os.path.dirname(os.path.dirname(ENV_PYTHON))} \\",
              f"    PYTHONPATH={goal.pythonpath(tools.TREE, card.get('import_root') or '.')} PYTHONDONTWRITEBYTECODE=1",
              f"WORKDIR {tools.TREE}", ""]
    return "\n".join(lines)


# Where the tools differ from the default harness's: appended to its task message.
HARBOR_NOTE = """
## In this container

measure, submit and watch are commands: run `measure`, `submit N` (N is a snapshot number that measure gave you)
and `watch`. One measure can take several minutes, so give the command time. Nobody reads a DONE reply here: the
run ends when you stop or when the time is up.
"""


def instruction(slug: str, card: dict, agent_timeout_s: int) -> str:
    """instruction.md: the task message the default harness sends (the template and the task text of a prompt
    directory apply as they do there), with the budget Harbor enforces (time, no money limit), and HARBOR_NOTE."""
    return goal.build_prompt(slug, ENV_PYTHON, bool(card.get("test_cmd")), None, agent_timeout_s).rstrip() + "\n" \
        + HARBOR_NOTE


def task_toml(task: dict, card: dict, agent_timeout_s: int, cpus: int, memory_mb: int, agent_network: str,
              verifier_network: str) -> str:
    name = harbor_name(task["slug"])
    meta = {"slug": task["slug"], "repo": task["repo"], "repo_url": task["repo_url"], "base_sha": task["base_sha"],
            "pr_url": task.get("pr_url", ""), "language": task.get("language", ""), "licence": task.get("licence", ""),
            "metric": card["metric"], "kind": card.get("kind", "wall"), "direction": card.get("direction", "minimize"),
            "evaluator": task.get("evaluator", "pb_eval"), "difficulty": task.get("difficulty", ""),
            # the merged PR's gain with this task's evaluator: what `pws score` divides a run's gain by
            "merged_pr_gain_x": task.get("merged_pr_gain_x")}
    meta_lines = [f"{k} = {json.dumps(v)}" for k, v in meta.items() if v not in (None, "")]
    verifier_timeout = (grade.CHECKS + grade.NOISE_RETRIES) * grade.EVAL_TIMEOUT_S + grade.SETUP_TIMEOUT_S
    return "\n".join([
        'schema_version = "1.4"',
        f"artifacts = [{{ source = {json.dumps(grade.ANSWER)}, service = {json.dumps(SERVICE)} }}]",
        "",
        "[task]",
        f'name = "{name}"',
        'version = "1.0.0"',
        f"description = {json.dumps('Improve ' + task['repo'] + ' (' + card['metric'] + ') without changing its output')}",
        f"keywords = {json.dumps(['performance', 'optimization', str(task.get('language', 'Python')).lower(), card.get('kind', 'wall')])}",
        "",
        "[metadata]",
        *meta_lines,
        "",
        "[verifier]",
        'environment_mode = "separate"',
        f"timeout_sec = {float(verifier_timeout)}",
        "",
        "[verifier.environment]",
        f"cpus = {cpus}",
        f"memory_mb = {memory_mb}",
        "storage_mb = 20480",
        f'network_mode = "{verifier_network}"',
        "",
        "# when the agent has finished, the measuring service ends the session and writes the answer file",
        "[[verifier.collect]]",
        'command = "finish"',
        f"service = {json.dumps(SERVICE)}",
        f"timeout_sec = {float(goal.EVAL_TIMEOUT_S + goal.TEST_TIMEOUT_S)}",     # a measure still running ends first
        "",
        "[agent]",
        f"timeout_sec = {float(agent_timeout_s)}",
        "",
        "[environment]",
        "build_timeout_sec = 3600.0",
        f"cpus = {cpus}",
        f"memory_mb = {memory_mb}",
        "storage_mb = 20480",
        f'network_mode = "{agent_network}"',
        "",
        "[environment.env]",
        f"COMPOSE_PROFILES = {json.dumps(PROFILE)}",
        "",
    ])


TEST_SH = """#!/bin/bash
# PWS: the task's frozen evaluator measures the run's answer against the base commit (grade.py).
# grade.py writes /logs/verifier/reward.json only when the result says something about the candidate; otherwise it
# exits 1 with no reward, so Harbor records a verifier error, not a score.
exec /usr/bin/python3 -I /tests/grade.py
"""

SOLVE_SH = """#!/bin/bash
# the reference: the merged PR, applied to the target files as `pws eval TASK` applies it, measured and submitted
set -e
cd /app
git apply --whitespace=nowarn {includes} /solution/merged_pr.patch
measure
submit 1
"""

# Docker options bubblewrap needs inside a container (checked on Docker 28, ubuntu:24.04, non-root user): the default
# seccomp profile refuses the user namespace, AppArmor refuses making / a slave mount, and the masked /proc paths
# refuse a new /proc. Harbor gives the verifier the same environment/ as the agent, so these also apply to the agent's
# container, where they unmask /proc (e.g. /proc/sysrq-trigger) for its root user: opt-in only.
UNCONFINED = """    # --unconfined-sandbox: lets the evaluator's bubblewrap sandbox run
    security_opt:
      - seccomp=unconfined
      - apparmor=unconfined
      - systempaths=unconfined
"""


def compose(cpus: int, memory_mb: int, unconfined_sandbox: bool) -> str:
    """docker-compose.yaml: the measuring service beside the agent's container (`main`, which Harbor defines). The
    service has no network; the two share only the folder that holds its socket, read-only for the agent. Harbor
    starts the verifier's environment from the same file without the profile, so the service is not in it."""
    socket_dir = os.path.dirname(tools.SOCKET)
    options = UNCONFINED if unconfined_sandbox else ""
    return f"""# The measuring service of the default harness's tools (see docs/HARBOR.md).
services:
  main:
    volumes:
      - pws-tools:{socket_dir}:ro
{options}  {SERVICE}:
    profiles: [{PROFILE}]
    image: ${{MAIN_IMAGE_NAME}}-{SERVICE}
    build:
      context: ${{CONTEXT_DIR}}
      target: {SERVICE}
    pull_policy: build
    network_mode: none
    cpus: {cpus}
    mem_limit: {memory_mb}m
    volumes:
      - pws-tools:{socket_dir}
    healthcheck:      # the socket appears when the project's tests have run on the original code
      test: ["CMD", "test", "-S", "{tools.SOCKET}"]
      interval: 5s
      retries: 240
{options}volumes:
  pws-tools:
"""


def export_task(slug: str, out_root: str, agent_timeout_s: int = 3600, cpus: int = 4, memory_mb: int = 8192,
                agent_network: str = "public", verifier_network: str = "no-network", unconfined_sandbox: bool = False
                ) -> str:
    task, card = check_exportable(slug)
    fam_name = task.get("evaluator", "pb_eval")
    fam, reqs = FAMILIES[fam_name], requirements(slug)
    out = os.path.join(out_root, slug)
    if os.path.lexists(out):
        if os.path.islink(out) or not is_exported_task(out):    # never delete what this exporter did not write
            raise SystemExit(f"{out} exists and is not an exported task; use an empty --out folder")
        shutil.rmtree(out)
    env_dir, tests, solution = (os.path.join(out, d) for d in ("environment", "tests", "solution"))
    os.makedirs(env_dir)
    _write(os.path.join(env_dir, "Dockerfile"), dockerfile(task, card, reqs, agent_timeout_s))
    _write(os.path.join(env_dir, "requirements.txt"), "".join(f"{r}\n" for r in reqs))
    if task.get("prepare"):
        _write(os.path.join(env_dir, "prepare.sh"), prepare_script(task))
    _write(os.path.join(env_dir, "docker-compose.yaml"), compose(cpus, memory_mb, unconfined_sandbox))
    shutil.copy2(os.path.join(HERE, "tools.py"), os.path.join(env_dir, "tools.py"))
    copy_harness(slug, fam, os.path.join(env_dir, "harness"))
    _write(os.path.join(out, "instruction.md"), instruction(slug, card, agent_timeout_s))
    _write(os.path.join(out, "task.toml"),
           task_toml(task, card, agent_timeout_s, cpus, memory_mb, agent_network, verifier_network))
    copy_card(slug, os.path.join(tests, "card"))
    copy_evaluator(fam, os.path.join(tests, "evaluator"))
    _write(os.path.join(tests, "grade.json"), json.dumps(grade_config(fam_name), indent=1) + "\n")
    for fn in GRADER_FILES:
        shutil.copy2(os.path.join(HERE, fn), os.path.join(tests, fn))
    _write(os.path.join(tests, "test.sh"), TEST_SH, executable=True)
    os.makedirs(solution)
    shutil.copy2(merged_pr_patch(slug), os.path.join(solution, "merged_pr.patch"))
    includes = " ".join(f"--include={t}" for t in card["target_files"])
    _write(os.path.join(solution, "solve.sh"), SOLVE_SH.format(includes=includes), executable=True)
    return out


def copy_card(slug: str, dst: str) -> None:
    shutil.copytree(os.path.join(TASKS_DIR, slug, "card"), dst,
                    ignore=lambda d, names: [n for n in names if n.endswith(CARD_SKIP_SUFFIXES)])


def copy_harness(slug: str, fam: dict, dst: str) -> None:
    """The measuring service's files, laid out as this repository: pws/ (SIDECAR_FILES and the task's evaluator,
    each file where it is here) and tasks/<slug>/ (task.json and the card)."""
    for src in [os.path.join(PACKAGE, fn) for fn in SIDECAR_FILES] + [harness_file_path(fam, fn) for fn in fam["files"]]:
        to = os.path.join(dst, "pws", os.path.relpath(src, PACKAGE))
        os.makedirs(os.path.dirname(to), exist_ok=True)
        shutil.copy2(src, to)
    os.makedirs(os.path.join(dst, "tasks", slug))
    shutil.copy2(os.path.join(TASKS_DIR, slug, "task.json"), os.path.join(dst, "tasks", slug, "task.json"))
    copy_card(slug, os.path.join(dst, "tasks", slug, "card"))


def copy_evaluator(fam: dict, dst: str) -> None:
    os.makedirs(dst)
    for fn in fam["files"]:
        shutil.copy2(harness_file_path(fam, fn), os.path.join(dst, fn))


def grade_config(fam_name: str) -> dict:
    """What grade.py needs to know about the evaluator (tests/grade.json)."""
    return {"evaluator": FAMILIES[fam_name]["script"], "family": fam_name, "checks": grade.CHECKS,
            "byte_metric": fam_name == "census",          # metric line = the candidate's bytes; divide by the base
            "shim": SHIMS.get(fam_name)}


def _write(path: str, text: str, executable: bool = False) -> None:
    with open(path, "w") as f:
        f.write(text)
    if executable:
        os.chmod(path, 0o755)


def is_exported_task(path: str) -> bool:
    return os.path.isfile(os.path.join(path, "task.toml")) and os.path.isfile(os.path.join(path, "tests", "grade.py"))


def export(slugs: List[str], out_root: str, **kw) -> Dict[str, object]:
    """Export `slugs` into `out_root`. Exported task folders there that are not in this run are refused, so that
    `harbor run -p out_root` never runs a task from an older export."""
    others = sorted(d for d in (os.listdir(out_root) if os.path.isdir(out_root) else [])
                    if d not in slugs and is_exported_task(os.path.join(out_root, d)))
    if others:
        raise SystemExit(f"{out_root} has {len(others)} exported task(s) that are not in this export "
                         f"(e.g. {others[0]}); use an empty --out folder")
    foreign = [s for s in slugs if os.path.lexists(os.path.join(out_root, s))
               and (os.path.islink(os.path.join(out_root, s)) or not is_exported_task(os.path.join(out_root, s)))]
    if foreign:
        raise SystemExit(f"{os.path.join(out_root, foreign[0])} exists and is not an exported task; "
                         "use an empty --out folder")
    os.makedirs(out_root, exist_ok=True)
    done, skipped = [], {}
    for slug in slugs:
        try:
            export_task(slug, out_root, **kw)
            done.append(slug)
        except Skip as e:
            skipped[slug] = str(e)
            stale = os.path.join(out_root, slug)
            if is_exported_task(stale):     # an older export of a task that is skipped now must not stay runnable
                shutil.rmtree(stale)
    report = {"exported": done, "skipped": skipped, "harbor_schema": "1.4"}
    _write(os.path.join(out_root, "EXPORT.json"), json.dumps(report, indent=1) + "\n")
    return report


def add_arguments(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("target", help="a task set (pws, pws-full) or one task slug")
    ap.add_argument("--out", required=True, help="an empty folder, or one that holds an export of the same tasks")
    ap.add_argument("--prompt-dir", default=os.environ.get(prompts.ENV) or None,
                    help=f"your prompt templates, as for `pws run`: goal.md and tasks/<slug>.md (default: ${prompts.ENV})")
    ap.add_argument("--agent-timeout-s", type=int, default=3600)
    ap.add_argument("--cpus", type=int, default=4, help="agent and verifier containers (the evaluator uses 2 cores)")
    ap.add_argument("--memory-mb", type=int, default=8192)
    ap.add_argument("--agent-network", choices=("public", "no-network"), default="public",
                    help="installed agents need the network for their model API; no-network suits host-side agents")
    ap.add_argument("--verifier-network", choices=("no-network", "public"), default="no-network",
                    help="the measurement container; some Harbor environments cannot enforce no-network")
    ap.add_argument("--unconfined-sandbox", action="store_true",
                    help="run the containers with seccomp, AppArmor and /proc masking off, so the evaluator's "
                         "bubblewrap sandbox works under Docker; this also applies to the agent's container. Without "
                         "it, a trial where bubblewrap cannot run does not start (the measuring service stops)")


def run(a: argparse.Namespace) -> int:
    if a.prompt_dir and not os.path.isdir(a.prompt_dir):
        raise SystemExit(f"--prompt-dir {a.prompt_dir!r} is not a directory")
    if a.prompt_dir:
        os.environ[prompts.ENV] = os.path.abspath(a.prompt_dir)
    rep = export(resolve(a.target), a.out, agent_timeout_s=a.agent_timeout_s, cpus=a.cpus, memory_mb=a.memory_mb,
                 agent_network=a.agent_network, verifier_network=a.verifier_network,
                 unconfined_sandbox=a.unconfined_sandbox)
    print(f"exported {len(rep['exported'])} task(s) to {a.out}; skipped {len(rep['skipped'])}")
    for slug, why in rep["skipped"].items():
        print(f"  skip {slug}: {why}")
    return 0 if rep["exported"] else 1


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="pws harbor-export", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(ap)
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
