# omicverse/omicverse: run time of `_func_aucell`

Improve the run time (lower is better) of the code in `omicverse/es/_aucell.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [omicverse/omicverse](https://github.com/omicverse/omicverse)
- **Original pull request:** [#1025](https://github.com/omicverse/omicverse/pull/1025): perf(es): 2.4x faster AUCell CPU scoring (ov.es.aucell benchmark)
- **Base commit:** [`d94cf1da2d71`](https://github.com/omicverse/omicverse/commit/d94cf1da2d71a44b8ce95436ff782064c56225b1)
- **Scored files:** `omicverse/es/_aucell.py`
- **Functions the pull request changed** (a hint): `_func_aucell`, `_auc`, `_validate_n_up`
- **Gain of the merged pull request on this task's workload:** 2.42x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** medium
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
