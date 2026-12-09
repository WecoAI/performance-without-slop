# mikedh/trimesh: run time of `discrete_mean_curvature_measure`

Improve the run time (lower is better) of the code in `trimesh/curvature.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [mikedh/trimesh](https://github.com/mikedh/trimesh)
- **Original pull request:** [#2584](https://github.com/mikedh/trimesh/pull/2584): perf(curvature): batch the r-tree query in discrete_mean_curvature_measure
- **Base commit:** [`cdb90eb87678`](https://github.com/mikedh/trimesh/commit/cdb90eb87678a56295ae8bb2fd0369f5910c4fe0)
- **Scored files:** `trimesh/curvature.py`
- **Functions the pull request changed** (a hint): `discrete_mean_curvature_measure`
- **Gain of the merged pull request on this task's workload:** 4.50x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE.md`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
