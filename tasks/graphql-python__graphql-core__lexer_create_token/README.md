# graphql-python/graphql-core: run time of `*`

Improve the run time (lower is better) of the code in `src/graphql/language/lexer.py`, `src/graphql/language/ast.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [graphql-python/graphql-core](https://github.com/graphql-python/graphql-core)
- **Original pull request:** [#307](https://github.com/graphql-python/graphql-core/pull/307): perf(lexer): scan names with one regex
- **Base commit:** [`1d505c19bf5f`](https://github.com/graphql-python/graphql-core/commit/1d505c19bf5fb8da0205165b78af6094d637009e)
- **Scored files:** `src/graphql/language/lexer.py`, `src/graphql/language/ast.py`
- **Functions the pull request changed** (a hint): `*`, `Token.__init__`
- **Gain of the merged pull request on this task's workload:** 1.08x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
