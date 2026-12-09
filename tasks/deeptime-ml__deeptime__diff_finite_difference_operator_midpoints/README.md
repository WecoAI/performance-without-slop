# deeptime-ml/deeptime: run time of `finite_difference_operator_midpoints`

Improve the run time (lower is better) of the code in `src/deeptime/util/diff.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [deeptime-ml/deeptime](https://github.com/deeptime-ml/deeptime)
- **Original pull request:** [#339](https://github.com/deeptime-ml/deeptime/pull/339): perf(diff): build FD operator for all windows at once -- 14x faster
- **Base commit:** [`ab34cae2066e`](https://github.com/deeptime-ml/deeptime/commit/ab34cae2066e127f77a665341ce61974bb5bc606)
- **Scored files:** `src/deeptime/util/diff.py`
- **Functions the pull request changed** (a hint): `finite_difference_operator_midpoints`, `finite_difference_coefficients`
- **Gain of the merged pull request on this task's workload:** 13.89x
- **Task sets:** `pws-full`
- **Licence:** LGPL-3.0. The project's licence files are in this folder (`LICENSE.txt`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
