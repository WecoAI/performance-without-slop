# graphql-python/graphql-core: run time of `ParallelVisitor.get_enter_leave_for_kind`

Improve the run time (lower is better) of the code in `src/graphql/language/visitor.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [graphql-python/graphql-core](https://github.com/graphql-python/graphql-core)
- **Original pull request:** [#297](https://github.com/graphql-python/graphql-core/pull/297): perf(visitor): reuse arguments - faster schema validation
- **Base commit:** [`f9bdf7c5c728`](https://github.com/graphql-python/graphql-core/commit/f9bdf7c5c728a04bd3f27bfb8d394e9ac95751e2)
- **Scored files:** `src/graphql/language/visitor.py`
- **Functions the pull request changed** (a hint): `ParallelVisitor.get_enter_leave_for_kind`
- **Gain of the merged pull request on this task's workload:** 1.72x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
