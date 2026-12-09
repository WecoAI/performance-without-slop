# gdsfactory/gdsfactory: run time of `find_labels`

Improve the run time (lower is better) of the code in `gdsfactory/labels/write_labels.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [gdsfactory/gdsfactory](https://github.com/gdsfactory/gdsfactory)
- **Original pull request:** [#4921](https://github.com/gdsfactory/gdsfactory/pull/4921): perf(labels): skip unused layout data -- 27.6% less export time
- **Base commit:** [`5970b5b214e1`](https://github.com/gdsfactory/gdsfactory/commit/5970b5b214e1e71149c03f9b2526f990cae06f2c)
- **Scored files:** `gdsfactory/labels/write_labels.py`
- **Functions the pull request changed** (a hint): `find_labels`
- **Gain of the merged pull request on this task's workload:** 1.35x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
