# maroba/findiff: run time of `_FinDiffBase.apply_to_array`

Improve the run time (lower is better) of the code in `findiff/findiff.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [maroba/findiff](https://github.com/maroba/findiff)
- **Original pull request:** [#118](https://github.com/maroba/findiff/pull/118): perf(findiff): reuse NumPy stencil views -- 25.7% less time
- **Base commit:** [`915f3767c8a2`](https://github.com/maroba/findiff/commit/915f3767c8a26f175252e0a3a2cb0b02ce652e45)
- **Scored files:** `findiff/findiff.py`
- **Functions the pull request changed** (a hint): `_FinDiffBase.apply_to_array`, `_FinDiffBase.shift_slice`, `_FinDiffUniform._apply_central_coefs`, `_FinDiffUniform._apply_forward_coefs`, `_FinDiffUniform._apply_backward_coefs`
- **Gain of the merged pull request on this task's workload:** 1.33x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** easy
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
