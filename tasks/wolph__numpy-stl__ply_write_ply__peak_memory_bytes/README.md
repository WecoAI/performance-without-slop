# wolph/numpy-stl: peak memory of `write_ply`

Improve the peak memory (lower is better) of the code in `stl/ply.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [wolph/numpy-stl](https://github.com/wolph/numpy-stl)
- **Original pull request:** [#257](https://github.com/wolph/numpy-stl/pull/257): perf(ply): reduce export peak memory -- 75% less
- **Base commit:** [`cd7441986a49`](https://github.com/wolph/numpy-stl/commit/cd7441986a49dc06fa638dbe0a1ea5d6bc0a4a94)
- **Scored files:** `stl/ply.py`
- **Functions the pull request changed** (a hint): `write_ply`, `_deduplicate_vertices`
- **Gain of the merged pull request on this task's workload:** 3.73x
- **Task sets:** `pws-full`
- **Licence:** BSD-3-Clause. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
