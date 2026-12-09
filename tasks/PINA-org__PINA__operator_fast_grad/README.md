# PINA-org/PINA: run time of `fast_grad`

Improve the run time (lower is better) of the code in `pina/_src/core/operator.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [PINA-org/PINA](https://github.com/PINA-org/PINA)
- **Original pull request:** [#855](https://github.com/PINA-org/PINA/pull/855): perf(operator): 1.5x faster fast_grad for small LabelTensor inputs
- **Base commit:** [`cd5143bcc93e`](https://github.com/PINA-org/PINA/commit/cd5143bcc93e36525a7393e7bc64daedcddf8787)
- **Scored files:** `pina/_src/core/operator.py`
- **Functions the pull request changed** (a hint): `fast_grad`, `_scalar_grad`
- **Gain of the merged pull request on this task's workload:** 1.49x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE.rst`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
