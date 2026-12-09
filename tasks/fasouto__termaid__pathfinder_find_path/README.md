# fasouto/termaid: run time of `find_path`

Improve the run time (lower is better) of the code in `src/termaid/routing/pathfinder.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [fasouto/termaid](https://github.com/fasouto/termaid)
- **Original pull request:** [#40](https://github.com/fasouto/termaid/pull/40): perf(routing): 1.6x faster A* find_path on cycle diagrams (-39% time)
- **Base commit:** [`e2adbddd8b50`](https://github.com/fasouto/termaid/commit/e2adbddd8b50f8f9fd12671d70c1f175e1225b47)
- **Scored files:** `src/termaid/routing/pathfinder.py`
- **Functions the pull request changed** (a hint): `find_path`, `_AStarNode`, `heuristic`, `_reconstruct`, `DIRS`
- **Gain of the merged pull request on this task's workload:** 1.66x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
