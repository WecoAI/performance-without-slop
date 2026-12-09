# omicverse/omicverse: run time of `pseudobulk`

Improve the run time (lower is better) of the code in `omicverse/single/_pseudobulk.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [omicverse/omicverse](https://github.com/omicverse/omicverse)
- **Original pull request:** [#1026](https://github.com/omicverse/omicverse/pull/1026): perf(single): 8.6x faster pseudobulk for sample x cell-type cohorts
- **Base commit:** [`d94cf1da2d71`](https://github.com/omicverse/omicverse/commit/d94cf1da2d71a44b8ce95436ff782064c56225b1)
- **Scored files:** `omicverse/single/_pseudobulk.py`
- **Functions the pull request changed** (a hint): `pseudobulk`, `_get_matrix`
- **Gain of the merged pull request on this task's workload:** 8.44x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
