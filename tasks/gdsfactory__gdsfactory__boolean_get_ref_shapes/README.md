# gdsfactory/gdsfactory: run time of `get_ref_shapes`

Improve the run time (lower is better) of the code in `gdsfactory/boolean.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [gdsfactory/gdsfactory](https://github.com/gdsfactory/gdsfactory)
- **Original pull request:** [#4938](https://github.com/gdsfactory/gdsfactory/pull/4938): perf(boolean): speed up array shapes -- 59.4% faster
- **Base commit:** [`946864e77860`](https://github.com/gdsfactory/gdsfactory/commit/946864e77860dbe1ab81135e597b5d499af2f93e)
- **Scored files:** `gdsfactory/boolean.py`
- **Functions the pull request changed** (a hint): `get_ref_shapes`
- **Gain of the merged pull request on this task's workload:** 2.46x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
