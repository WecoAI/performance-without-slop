# HKUDS/RAG-Anything: run time of `_token_window_spans`

Improve the run time (lower is better) of the code in `raganything/utils.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [HKUDS/RAG-Anything](https://github.com/HKUDS/RAG-Anything)
- **Original pull request:** [#450](https://github.com/HKUDS/RAG-Anything/pull/450): perf(utils): cache chunk span decodes -- 1.48x faster
- **Base commit:** [`68ed84263b92`](https://github.com/HKUDS/RAG-Anything/commit/68ed84263b92a6f62ef2d1607989218dcfeb8fab)
- **Scored files:** `raganything/utils.py`
- **Functions the pull request changed** (a hint): `_token_window_spans`
- **Gain of the merged pull request on this task's workload:** 1.54x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
