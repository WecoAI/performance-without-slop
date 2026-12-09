# gdsfactory/gdsfactory: run time of `clean_value_json`

Improve the run time (lower is better) of the code in `gdsfactory/serialization.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [gdsfactory/gdsfactory](https://github.com/gdsfactory/gdsfactory)
- **Original pull request:** [#4906](https://github.com/gdsfactory/gdsfactory/pull/4906): perf(serialization): built-in dispatch -- 20.6% less netlist time
- **Base commit:** [`727e64e67753`](https://github.com/gdsfactory/gdsfactory/commit/727e64e67753810da456a9b8fcd9bfc09939c36b)
- **Scored files:** `gdsfactory/serialization.py`
- **Functions the pull request changed** (a hint): `clean_value_json`
- **Gain of the merged pull request on this task's workload:** 1.26x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
