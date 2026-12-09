# graphql-python/graphql-core: peak allocated memory of `input_is_nested_too_deeply`

Improve the peak allocated memory (lower is better) of the code in `src/graphql/execution/values.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [graphql-python/graphql-core](https://github.com/graphql-python/graphql-core)
- **Original pull request:** [#318](https://github.com/graphql-python/graphql-core/pull/318): perf(values): depth check keeps one frame per level
- **Base commit:** [`1d505c19bf5f`](https://github.com/graphql-python/graphql-core/commit/1d505c19bf5fb8da0205165b78af6094d637009e)
- **Scored files:** `src/graphql/execution/values.py`
- **Functions the pull request changed** (a hint): `input_is_nested_too_deeply`
- **Gain of the merged pull request on this task's workload:** 5.00x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
