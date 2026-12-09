# coding-kitties/investing-algorithm-framework: run time of `_iter_msgpack_chunks`

Improve the run time (lower is better) of the code in `investing_algorithm_framework/domain/backtesting/bundle.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [coding-kitties/investing-algorithm-framework](https://github.com/coding-kitties/investing-algorithm-framework)
- **Original pull request:** [#636](https://github.com/coding-kitties/investing-algorithm-framework/pull/636): perf(bundle): buffer small msgpack values -- 27% faster bundle save
- **Base commit:** [`f8e82c748cb1`](https://github.com/coding-kitties/investing-algorithm-framework/commit/f8e82c748cb10b9b1704821089bb3edb48659c7e)
- **Scored files:** `investing_algorithm_framework/domain/backtesting/bundle.py`
- **Functions the pull request changed** (a hint): `_iter_msgpack_chunks`, `_atomic_write_document`
- **Gain of the merged pull request on this task's workload:** 1.38x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
