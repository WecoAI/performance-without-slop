# fasouto/termaid: run time of `_occupancy`

Improve the run time (lower is better) of the code in `src/termaid/routing/router.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [fasouto/termaid](https://github.com/fasouto/termaid)
- **Original pull request:** [#39](https://github.com/fasouto/termaid/pull/39): perf(routing): reuse edge cell axes -- 18% less time for mixed renders
- **Base commit:** [`e2adbddd8b50`](https://github.com/fasouto/termaid/commit/e2adbddd8b50f8f9fd12671d70c1f175e1225b47)
- **Scored files:** `src/termaid/routing/router.py`
- **Functions the pull request changed** (a hint): `_occupancy`, `_cell_axes`, `_path_axes`, `route_edges`, `RoutedEdge`
- **Gain of the merged pull request on this task's workload:** 1.23x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
