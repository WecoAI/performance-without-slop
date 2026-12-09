# Scoring

The evaluator first checks that the changed code gives the same output as the original code, then measures the gain
over the base commit on the task's metric. After a run, it measures the run's kept code change three more times. In
check j, B is the original's metric and C the code change's (flipped for throughput). For run k of model m on task t:

    s(m,t,k) = max(1, 1 / median_j( C(m,t,k,j) / B(m,t,k,j) ))

A check fails if the output differs; with fewer than two passing checks, the run scores 1. A run that changes the
output, or does not improve the metric, scores 1x.

**Mergeable Score** (the headline) counts each run's gain as a share of the merged PR's gain on the same task, on a
log scale, as far as the project's maintainers would accept the change. With g(t) the merged PR's gain
(`merged_pr_gain_x` in `task.json`; measured on the task's card for the 20 tasks of PWS, and
the best available measurement for the rest of PWS-Full) and P(m,t,k) the acceptance predictor's
estimate for the run's change:

    share(m,t,k)  = ln s(m,t,k) / ln g(t)
    Mergeable(m)  = (1/T) * sum_t (1/K(m,t)) * sum_k P(m,t,k) * share(m,t,k)

1 means as good as the merged PR, if accepted for sure; 0 means no gain. There is no cap: a run that beats the merged
PR counts above 1. **Performance gain alone** is the same mean with P = 1. The 95% intervals resample tasks, then
runs within each task (10,000 draws). They cover the choice of tasks and runs, not measurement noise or uncertainty
in the merged PR gains.

**Score (x)** is the geometric mean over a model's runs on each task, then over the tasks:

    Score(m) = exp( (1/T) * sum_t (1/K(m,t)) * sum_k ln s(m,t,k) )

`pws score` reports the three, only over a whole task set, and the Mergeable Score only when every run with
a gain has a P(accept). Code: `pws/scoring.py`.

## The acceptance predictor

P(accept) is the chance that the project's maintainers would merge the change once they decide on it
(`pws/acceptance/`; `pws score` asks the judges):

1. **The change as a pull request** (`judge_input.py`). The run's kept change is shown as a pull request its
   maintainer would first see: the repository's name and README (first 3,000 characters) at the base commit, a
   title and description from one neutral template ("perf: speed up `<function>` (`<s>`x on the project's
   workload)"), the diff, and the text of each changed source file before the change. Nothing in it names the model,
   the harness or the benchmark.
2. **Two judges** (`judges.py`): Claude Sonnet 5.5 and Gemini 4 Neon (thinking level high) each score it on a
   rubric (`rubric.md`) with ten items from 1 to 5, five on the value of the change and five on the cost it adds for
   the maintainer, quoting the material as evidence. A reply that breaks the format is asked once more.
3. **The predictor** (`predictor.json`): a logistic regression on four items, each the mean of the two judges:
   C1 (fit with the maintainer's design) and C3 (readability) of the run's change, and V3 (breadth) and V4
   (user-visible effect) of the task, the mean over the judged changes of the 11 models in the results on that task,
   so they are the same for every model. The weights were fitted (L2 penalty 10, standardized items) on 258 of Weco's
   own performance pull requests that maintainers decided: 236 merged, and 22 closed because the maintainer judged
   the gain not worth the code or the approach wrong. Pull requests closed for other reasons or never answered are not
   counted.

The task items exist for the 20 tasks of PWS, so the Mergeable Score is available for that set only;
`score` names any other task it cannot judge. The judges need `ANTHROPIC_API_KEY` and `GEMINI_API_KEY`
(`PWS_ANTHROPIC_BASE` and `PWS_GEMINI_BASE` move the endpoints). One judged run costs about $0.30
at list prices: over 1,084 judged changes (the 1,024 of the published runs and 60 from three models run with one
seed) the mean was $0.04 for Sonnet and $0.26 for Neon, whose thinking tokens are most of it.

Each line of `accept.jsonl` keeps both judges' scores and replies, P(accept) and the cost, and belongs to one change
(the run, its patch and its score): a run made again under the same seed is judged again. Changes already judged are
skipped, so the same command continues an interrupted job, and judging stops at the first request a provider refuses
(a bad key, no credit, an unknown model, a bad endpoint address). The refused run is recorded and asked last by the
next command, so a refusal caused by one run's own input cannot block the others. One command at a time writes a folder's `accept.jsonl` (it holds
`accept.jsonl.lock` beside it).
Only runs of the default harness are judged (the judges are told that the project's tests pass, which the `aide-85`
and `pi` harnesses do not check). A gain measured with an empty patch, which is noise on unchanged code, counts with
P(accept) = 1, as the one never-judged run of the published results does.

## Score a change you already have

If the change is already written, by your agent or by hand, `pws score` measures it with no agent run
here. Give it the change in any of these forms, several at once if you like:

```bash
uv run pws score https://github.com/OWNER/REPO/pull/123
uv run pws score my-change.patch
uv run pws score my-changes/ --model my-agent
```

| You give | What it is |
|---|---|
| a GitHub link | a pull request, a commit (`.../commit/SHA`) or a comparison (`.../compare/A...B`) of a public repository; forks work |
| a `.patch` or `.diff` file | the output of `git diff BASE_SHA` in a checkout of the project |
| a folder | every `.patch` and `.diff` file in it; a subfolder named after a task holds several attempts at that task |

The command then:

1. **Finds the task.** It is the task whose scored files the diff changes (for a link, in that project). When two
   tasks share a file, it asks for `--task NAME`. A file named `<task>.patch` is taken as that task.
2. **Sets the task up** if this machine has not got it yet (its base commit and its environment; once per task).
3. **Stores the diff** in `changes/diffs/<task>/`, with where it came from, beside the scores in
   `changes/runs.jsonl`. This folder is apart from the `runs/` of `pws run`, and only the changes under
   the `--model` name you gave are judged and shown.
4. **Measures it** the way a run's change is measured: once with the output check and the project's own tests,
   then three checks for the score. A change that fails the output check or the tests scores 1x.
5. **Has the two judges rate it**, when `ANTHROPIC_API_KEY` and `GEMINI_API_KEY` are set. Without them it says so.
6. **Prints** each change's gain and P(accept), and the score table when there is a change for every task of the set.

Two rules decide whether a change can be scored:

- **It must apply to the task's base commit** (`base_sha` in `tasks/<task>/task.json`), not to the project's
  newest code. If it does not, rebase it onto that commit and give the diff as a file.
- **Only the task's target files count** (`target_files` in the same file), and the change must touch at least
  one of them. Other files in the diff are left out: they are not applied and not scored.

Options: `--model` is the name in the table (default `my-agent`); `--out` moves `changes/`; `--cores TIMED,CHECK`
pins the measurements to two idle cores, which gives steadier numbers on a machine that is doing other work
([SETUP.md](SETUP.md#measure-on-quiet-cores)).

Good to know:

- Every diff is checked against its base commit before anything is measured, so a bad one stops the command at once.
- The same command continues after an interruption. A change is known by its diff: one already scored is skipped,
  and a new diff is a new run.
- An empty diff means "no change" and scores 1x. Name the file `<task>.patch` so the command knows the task.
- A measurement refused because the machine was noisy is not the change's result: it is left out, and running the
  command again on a quieter machine measures it again.
- The project's tests run the changed code inside the sandbox ([SANDBOX.md](SANDBOX.md)).

## Published runs

`results/` holds the run scores of the published results. `pws_runs.csv` has the score and P(accept) of
each of the 1,100 runs of PWS, and `pws_judgments.csv` both judges' scores for the 1,024 runs
whose change was judged. One run with a gain of 1.0008x was never judged and counts with P(accept) = 1.

```bash
uv run pws score results/pws_runs.csv
```

gives the published scores; interval ends can differ by a few hundredths, because `score` uses its own bootstrap
draws.
