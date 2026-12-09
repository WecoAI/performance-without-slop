"""Prompts.

The prompts used for the published results (harness prompts, agent system prompts, per-task instructions) are not
part of this repository.

Goal mode (the default arm) works without a prompt directory: it uses the generic template in
pws/prompt_template/ (goal.md, goal_reminder.md; DEFAULT_GOAL and DEFAULT_GOAL_REMINDER below). It is not
the prompt of the published runs: a run with it follows the same procedure, but its score may differ.
The aide-85 and pi arms have no defaults: write your own templates.

Point PWS at your own prompts with `--prompt-dir DIR` or the PWS_PROMPT_DIR environment variable.
The directory holds:

    goal.md              goal arm: the one task message of the session (default: DEFAULT_GOAL); names in GOAL_FIELDS
    goal_reminder.md     goal arm: the message sent each time the agent ends its turn with budget left (default:
                         DEFAULT_GOAL_REMINDER); names in REMINDER_FIELDS. The session ends when the agent's reply
                         says DONE (pws/goal.py is_done), so your text must ask for that word.
    aide-85.md           step template of the aide-85 arm (required for --arm aide-85)
    pi.md                step template of the pi arm (required for --arm pi)
    tasks/<slug>.md      optional task text for one task, available to the templates as ${task};
                         without it, ${task} is the generated ${task_brief}
    strategies.md        optional drafting strategies for aide-85, separated by lines containing only `---`;
                         the strategy for a step is ${strategy}
    pi_system.md         optional text appended to Pi's system prompt (pi arm)
    pi_message.md        optional message Pi receives with the step file attached (pi arm)

Templates are plain text with `${name}` placeholders (Python string.Template; write $$ for a literal $). The names
are listed in FIELDS (aide-85 and pi), GOAL_FIELDS and REMINDER_FIELDS.
"""
from __future__ import annotations

import os
import string
from typing import Dict, List, Optional

ENV = "PWS_PROMPT_DIR"

FIELDS = {
    "task": "task text: tasks/<slug>.md if present, else task_brief",
    "task_brief": "generated from task.json and card.json: repository, target files and functions, metric",
    "slug": "task slug", "repo": "owner/name of the project", "metric": "metric name",
    "direction": "minimize or maximize", "kind": "wall, throughput or peak_memory_bytes",
    "target_files": "comma-separated editable files", "target_symbols": "JSON of editable functions per file",
    "python": "the task interpreter", "step": "step number", "total_steps": "step limit",
    "stage": "aide-85 stage: draft, debug, fork or improve (pi: improve)",
    "parent_step": "step the working tree starts from", "parent_ratio": "its cost ratio (lower is better)",
    "best_step": "best valid step so far", "best_ratio": "its cost ratio",
    "strategy": "aide-85: the strategy from strategies.md for this step, or empty",
    "strategy_index": "aide-85: index of the strategy (0-based)",
    "fork_with": "aide-85 fork stage: the second step to combine, else empty",
    "history": "one line per evaluated step", "top_steps": "aide-85: up to 4 best valid steps",
    "failures": "aide-85: recent rejected steps when at least 15% of steps were rejected, else empty",
    "hotspot": "aide-85: static report on the metric, the workload source and the target functions",
    "source_pack": "current target-file sources and the workload source",
}

GOAL_FIELDS = {
    "task": "task text: tasks/<slug>.md if present, else task_brief",
    "task_brief": "generated from task.json and card.json: what to improve and where",
    "slug": "task slug", "repo": "owner/name of the project", "base_sha": "the commit the working tree is at",
    "language": "Python", "metric": "metric name", "direction": "minimize or maximize",
    "kind": "wall, throughput, peak_memory_bytes, ...", "target_files": "comma-separated scored files",
    "target_symbols": "functions the merged PR changed (a hint), comma-separated",
    "python": "the task interpreter",
    "environment": "how to run code in the working tree",
    "tests": "whether measure also runs project tests for this task",
    "budget": "the budget in words, for example `60 minutes or $5.00 of model usage, whichever runs out first`",
    "max_wall_min": "time budget in minutes", "max_cost": "money budget, for example `$5.00` (`no limit` without one)",
}

REMINDER_FIELDS = {
    "minutes_left": "whole minutes of run clock left",
    "dollars_left": "money left, for example `$3.27` (`no money limit` without a cap)",
    "minutes_used": "whole minutes of run clock used", "dollars_used": "money spent so far, for example `$1.73`",
}

# Built-in goal-mode defaults: the generic template in pws/prompt_template/ (copy that directory to start
# your own). Written for this repository; the published runs used Weco's own, unpublished prompt.
TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompt_template")
with open(os.path.join(TEMPLATE_DIR, "goal.md")) as _f:
    DEFAULT_GOAL = _f.read()
with open(os.path.join(TEMPLATE_DIR, "goal_reminder.md")) as _f:
    DEFAULT_GOAL_REMINDER = _f.read().strip()

# Sent into the session after a provider error ended the agent's turn (not a template).
GOAL_RETRY = "Resume the task: your previous turn stopped because of an API error."


def prompt_dir() -> str:
    d = os.environ.get(ENV, "")
    if not d:
        raise SystemExit(f"the prompts of this arm are not included in PWS: set {ENV} or pass --prompt-dir "
                         "(see pws/prompts.py and docs/HARNESS.md)")
    if not os.path.isdir(d):
        raise SystemExit(f"{ENV}={d!r} is not a directory")
    return d


def _read(name: str, required: bool) -> Optional[str]:
    path = os.path.join(prompt_dir(), name)
    if not os.path.exists(path):
        if required:
            raise SystemExit(f"missing prompt file {path} (see pws/prompts.py)")
        return None
    with open(path) as f:
        return f.read()


def check(arm: str) -> None:
    _read(f"{arm}.md", required=True)


def step_template(arm: str) -> str:
    return _read(f"{arm}.md", required=True) or ""


def task_text(slug: str) -> Optional[str]:
    return _read(os.path.join("tasks", f"{slug}.md"), required=False)


def strategies() -> List[str]:
    text = _read("strategies.md", required=False)
    if not text:
        return []
    parts, cur = [], []
    for line in text.splitlines():
        if line.strip() == "---":
            parts.append("\n".join(cur).strip()); cur = []
        else:
            cur.append(line)
    parts.append("\n".join(cur).strip())
    return [p for p in parts if p]


def _optional(name: str) -> Optional[str]:
    """A file of the prompt directory, or None when there is no directory or no such file."""
    return _read(name, required=False) if os.environ.get(ENV) else None


def pi_system() -> Optional[str]:
    t = _optional("pi_system.md")
    return t.strip() if t and t.strip() else None


def pi_message() -> Optional[str]:
    t = _optional("pi_message.md")
    return t.strip() if t and t.strip() else None


def goal_template() -> str:
    return _optional("goal.md") or DEFAULT_GOAL


def goal_reminder() -> str:
    return (_optional("goal_reminder.md") or DEFAULT_GOAL_REMINDER).strip()


def goal_task_text(slug: str) -> Optional[str]:
    t = _optional(os.path.join("tasks", f"{slug}.md"))
    return t.strip() if t and t.strip() else None


def render(template: str, fields: Dict[str, object], known: Optional[Dict[str, str]] = None) -> str:
    try:
        return string.Template(template).substitute({k: "" if v is None else str(v) for k, v in fields.items()})
    except KeyError as e:
        raise SystemExit(f"unknown placeholder ${{{e.args[0]}}} in a prompt template; known: "
                         f"{', '.join(known or FIELDS)}")
    except ValueError as e:
        raise SystemExit(f"bad placeholder in a prompt template: {e} (write $$ for a literal $)")
