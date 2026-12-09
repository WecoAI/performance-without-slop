# edtechre/pybroker: run time of `_date_to_active_syms`

Improve the run time (lower is better) of the code in `src/pybroker/strategy.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [edtechre/pybroker](https://github.com/edtechre/pybroker)
- **Original pull request:** [#353](https://github.com/edtechre/pybroker/pull/353): perf(strategy): 1.7x faster calendar check (asv BacktestBarLoop)
- **Base commit:** [`01f11fdd42b7`](https://github.com/edtechre/pybroker/commit/01f11fdd42b76ef564a7f550c247a3dfce81330e)
- **Scored files:** `src/pybroker/strategy.py`
- **Functions the pull request changed** (a hint): `_date_to_active_syms`, `BacktestMixin`
- **Gain of the merged pull request on this task's workload:** 1.44x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0 with Commons Clause. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
