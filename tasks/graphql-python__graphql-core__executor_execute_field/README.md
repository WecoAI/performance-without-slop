# graphql-python/graphql-core: run time of `Executor.execute_field`

Improve the run time (lower is better) of the code in `src/graphql/execution/executor.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [graphql-python/graphql-core](https://github.com/graphql-python/graphql-core)
- **Original pull request:** [#299](https://github.com/graphql-python/graphql-core/pull/299): perf(execution): reduce field overhead - faster introspection
- **Base commit:** [`f9bdf7c5c728`](https://github.com/graphql-python/graphql-core/commit/f9bdf7c5c728a04bd3f27bfb8d394e9ac95751e2)
- **Scored files:** `src/graphql/execution/executor.py`
- **Functions the pull request changed** (a hint): `Executor.execute_field`, `Executor.build_resolve_info`
- **Gain of the merged pull request on this task's workload:** 1.11x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
