# bojieli/ai-agent-book: peak allocated memory of `TextProcessor.tokenize`

Improve the peak allocated memory (lower is better) of the code in `chapter3/sparse-embedding/bm25_engine.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [bojieli/ai-agent-book](https://github.com/bojieli/ai-agent-book)
- **Original pull request:** [#1217](https://github.com/bojieli/ai-agent-book/pull/1217): perf(bm25): tokenize chapters -- 92% less peak memory
- **Base commit:** [`dbc046eb896a`](https://github.com/bojieli/ai-agent-book/commit/dbc046eb896ac4e39aa19c7774c8bf49583b89a6)
- **Scored files:** `chapter3/sparse-embedding/bm25_engine.py`
- **Functions the pull request changed** (a hint): `TextProcessor.tokenize`
- **Gain of the merged pull request on this task's workload:** 10.99x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
