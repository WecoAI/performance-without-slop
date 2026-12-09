# omicverse/omicverse: run time of `_run_sctenifoldknk`

Improve the run time (lower is better) of the code in `omicverse/single/_perturb.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [omicverse/omicverse](https://github.com/omicverse/omicverse)
- **Original pull request:** [#1023](https://github.com/omicverse/omicverse/pull/1023): perf(single): 24% faster scTenifoldKnk perturb backend (KO/KD/OE bench)
- **Base commit:** [`10a595cb226e`](https://github.com/omicverse/omicverse/commit/10a595cb226e681f8386b0e66a94f2faa652fdd2)
- **Scored files:** `omicverse/single/_perturb.py`
- **Functions the pull request changed** (a hint): `_run_sctenifoldknk`, `_tensor_to_graph`, `_diff_grn`, `_delta_from_grn`, `_apply_perturbation_to_graph`, `_expression_matrix`
- **Gain of the merged pull request on this task's workload:** 1.32x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
