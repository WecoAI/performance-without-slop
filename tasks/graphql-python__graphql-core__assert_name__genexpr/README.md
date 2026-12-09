# graphql-python/graphql-core: run time of `assert_name`

Improve the run time (lower is better) of the code in `src/graphql/type/assert_name.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [graphql-python/graphql-core](https://github.com/graphql-python/graphql-core)
- **Original pull request:** [#305](https://github.com/graphql-python/graphql-core/pull/305): perf(assert_name): skip per-char generator - faster schema build
- **Base commit:** [`0aaea717d8a6`](https://github.com/graphql-python/graphql-core/commit/0aaea717d8a6ca4e7241fb798ff4f0216dde61ee)
- **Scored files:** `src/graphql/type/assert_name.py`
- **Functions the pull request changed** (a hint): `assert_name`
- **Gain of the merged pull request on this task's workload:** 1.34x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
