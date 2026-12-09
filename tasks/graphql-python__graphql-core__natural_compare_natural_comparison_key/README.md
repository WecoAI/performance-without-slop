# graphql-python/graphql-core: run time of `natural_comparison_key`

Improve the run time (lower is better) of the code in `src/graphql/pyutils/natural_compare.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [graphql-python/graphql-core](https://github.com/graphql-python/graphql-core)
- **Original pull request:** [#311](https://github.com/graphql-python/graphql-core/pull/311): perf(pyutils): faster natural_comparison_key (schema sort keys)
- **Base commit:** [`1d505c19bf5f`](https://github.com/graphql-python/graphql-core/commit/1d505c19bf5fb8da0205165b78af6094d637009e)
- **Scored files:** `src/graphql/pyutils/natural_compare.py`
- **Functions the pull request changed** (a hint): `natural_comparison_key`, `_re_digits`
- **Gain of the merged pull request on this task's workload:** 2.50x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** hard
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
