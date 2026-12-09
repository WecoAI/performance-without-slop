# PreferredAI/cornac: run time of `ranking_eval`

Improve the run time (lower is better) of the code in `cornac/eval_methods/next_item_evaluation.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [PreferredAI/cornac](https://github.com/PreferredAI/cornac)
- **Original pull request:** [#731](https://github.com/PreferredAI/cornac/pull/731): perf(eval): cut ranking_eval per-query overhead (~1% on trained models)
- **Base commit:** [`8e81b0bf4e2c`](https://github.com/PreferredAI/cornac/commit/8e81b0bf4e2cb995b9c35dfa3b5dac4a4fa67b57)
- **Scored files:** `cornac/eval_methods/next_item_evaluation.py`
- **Functions the pull request changed** (a hint): `ranking_eval`, `NextItemEvaluation.eval`
- **Gain of the merged pull request on this task's workload:** 1.28x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
