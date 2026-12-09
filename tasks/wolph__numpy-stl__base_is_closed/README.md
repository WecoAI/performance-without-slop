# wolph/numpy-stl: run time of `BaseMesh.is_closed`

Improve the run time (lower is better) of the code in `stl/base.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [wolph/numpy-stl](https://github.com/wolph/numpy-stl)
- **Original pull request:** [#249](https://github.com/wolph/numpy-stl/pull/249): perf(base): build is_closed edge set in bulk -- 25% faster mass test
- **Base commit:** [`8c786f8a78ee`](https://github.com/wolph/numpy-stl/commit/8c786f8a78ee5366a73f018acc8d05dbb9fa78f7)
- **Scored files:** `stl/base.py`
- **Functions the pull request changed** (a hint): `BaseMesh.is_closed`, `BaseMesh.check`
- **Gain of the merged pull request on this task's workload:** 1.34x
- **Task sets:** `pws-full`
- **Licence:** BSD-3-Clause. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
