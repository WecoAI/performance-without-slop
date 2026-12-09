# Working in this repository

Notes for coding agents (and people) changing PWS. Users of the benchmark start at [README.md](README.md).

## Layout

| Path | What it is |
|---|---|
| `pws/cli.py` | the `pws` command: `list`, `setup`, `run`, `score`, `eval`, `harbor-export` |
| `pws/goal.py`, `goal_sandbox.py`, `goal_ext/` | the default harness of `pws run` and its sandbox |
| `pws/harbor/` | the Harbor export. `grade.py` (the verifier) and `tools.py` (the agent's commands) run alone in containers: standard library only, no import of `pws`. `sidecar.py` serves the default harness's tools from `goal.py` in a container that holds only the files in `export.SIDECAR_FILES`: add a module there when `goal.py` starts to import it |
| `pws/acceptance/` | the acceptance predictor behind the Mergeable Score |
| `pws/scoring.py` | run score, Mergeable Score, performance gain alone, Score (x) |
| `pws/evaluator/` | the evaluators. **Frozen.** |
| `tasks/<slug>/` | one task: `README.md`, `task.json`, `card/` (**frozen**), `merged_pr.diff`, `requirements.txt`, the project's licence files |
| `tasksets.toml` | which tasks are in `pws` and `pws-full` |
| `results/` | run scores of the published results |
| `docs/` | user documentation, one topic per file |

## Rules

- **Do not edit frozen files.** `pws/evaluator/` and every `tasks/<slug>/card/` are pinned by hash in each
  card's `FREEZE.json`, and a test fails when one changes. A change there makes a new benchmark version, with scores
  that cannot be compared with earlier ones. If a task or an evaluator looks wrong, report it; do not fix it in
  place.
- **Standard library only.** The package has no dependencies (`dependencies = []` in `pyproject.toml`); the runner
  and the evaluators must stay that way. `pytest` is the only development dependency.
- **Use uv** for every Python command: `uv sync`, `uv run ...`, `uvx ruff ...`.
- **Do not change `results/` by hand.** Its numbers are checked against `pws score` by a test.
- **Task files from other projects keep their licence** (`licence` in `task.json`). A new task needs its project's
  licence files and a short `README.md` in its folder.
- **Keep the README short.** Detail goes in the matching file of `docs/`; a new topic gets a new file there and a
  row in the README's table.

## Scoring a change someone already has

When asked to score an existing change (a pull request, a commit, a branch, a diff), use `pws score`; do
not write a script around the evaluator.

1. **Get the change as a diff against the task's base commit.** `base_sha` and `repo` are in
   `tasks/<task>/task.json`.
   - On GitHub and public: pass the link itself (`.../pull/N`, `.../commit/SHA`, `.../compare/A...B`).
   - In a local checkout: `git diff BASE_SHA -- > change.patch`, and pass the file.
   - Private repository: make the file locally; the link cannot be fetched.
2. **Score it** on two idle cores: `uv run pws score <link or file> --cores 2,3`. The command finds the
   task and sets it up if needed. Add `--task <task>` when it says the change fits more than one task, and
   `--model NAME` for the name in the table.
3. **Report** the gain, P(accept) if judged, and anything refused. The diff and its source are kept in
   `changes/diffs/<task>/`; the run record is in `changes/runs.jsonl` (a folder apart from the runs of `run`).

What to know before you start:

- A diff made against the project's newest code usually does not apply to the base commit. Rebase the change onto
  `base_sha` first; never move the base commit or edit the card to make it fit.
- Only the task's `target_files` are scored. Say so if the change's gain comes from other files.
- A change that fails the output check or the project's tests scores 1x. That is a result, not an error to work
  around.
- The change is judged only when `ANTHROPIC_API_KEY` and `GEMINI_API_KEY` are set; without them you get the gain.
- The score table needs a change for every task of the set; for fewer, the command prints each change's gain.

## Checks before a commit

```bash
uv run --extra dev pytest
uvx ruff check .
```

The tests do not call a model or time any code, so they are safe to run anywhere. `pws eval`, `run`
and `score` on a change (a link or a diff, not a runs file) do time code: run them on two otherwise
idle cores (`--cores`), never on a busy machine, or the measurements are rejected as noise. Start a command that
calls a model (`run`, and `score` when the judges' keys are set) only when you were asked to.

## Commits

Conventional commit messages (`feat:`, `fix:`, `docs:` ...), one topic per commit.
