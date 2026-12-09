# edtechre/pybroker: run time of `bca_boot_conf`

Improve the run time (lower is better) of the code in `src/pybroker/eval.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [edtechre/pybroker](https://github.com/edtechre/pybroker)
- **Original pull request:** [#346](https://github.com/edtechre/pybroker/pull/346): perf(eval): 3.75x faster Sharpe bca_boot_conf (asv EvalKernels)
- **Base commit:** [`01f11fdd42b7`](https://github.com/edtechre/pybroker/commit/01f11fdd42b76ef564a7f550c247a3dfce81330e)
- **Scored files:** `src/pybroker/eval.py`
- **Functions the pull request changed** (a hint): `bca_boot_conf`, `_bca_boot_conf_sharpe`, `_fill_bootstrap_row`, `_jackknife_sharpe`, `_bca_intervals_from_boot`, `_bca_clamp`
- **Gain of the merged pull request on this task's workload:** 3.47x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0 with Commons Clause. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
