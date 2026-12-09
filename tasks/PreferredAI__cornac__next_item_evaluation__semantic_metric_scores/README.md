# PreferredAI/cornac: run time of `_semantic_metric_scores`

Improve the run time (lower is better) of the code in `cornac/eval_methods/next_item_evaluation.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [PreferredAI/cornac](https://github.com/PreferredAI/cornac)
- **Original pull request:** [#741](https://github.com/PreferredAI/cornac/pull/741): perf(eval): reduce semantic ID metric overhead with `tolist()`
- **Base commit:** [`ec515c5611de`](https://github.com/PreferredAI/cornac/commit/ec515c5611de622a67af86670eb92b3ea2d7530a)
- **Scored files:** `cornac/eval_methods/next_item_evaluation.py`
- **Functions the pull request changed** (a hint): `_semantic_metric_scores`
- **Gain of the merged pull request on this task's workload:** 1.17x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
