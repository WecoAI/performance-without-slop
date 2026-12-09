# wolph/numpy-stl: run time of `BaseMesh.is_convex`

Improve the run time (lower is better) of the code in `stl/base.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [wolph/numpy-stl](https://github.com/wolph/numpy-stl)
- **Original pull request:** [#255](https://github.com/wolph/numpy-stl/pull/255): perf(base): reuse convexity plane checks -- 97% faster
- **Base commit:** [`3f64e7729d6f`](https://github.com/wolph/numpy-stl/commit/3f64e7729d6f9e8ed75f2d789278ab975d80a4bf)
- **Scored files:** `stl/base.py`
- **Functions the pull request changed** (a hint): `BaseMesh.is_convex`
- **Gain of the merged pull request on this task's workload:** 14.22x
- **Task sets:** `pws-full`
- **Licence:** BSD-3-Clause. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
