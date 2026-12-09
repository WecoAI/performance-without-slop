# HKUDS/RAG-Anything: run time of `_text_value`

Improve the run time (lower is better) of the code in `raganything/mineru_content.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [HKUDS/RAG-Anything](https://github.com/HKUDS/RAG-Anything)
- **Original pull request:** [#473](https://github.com/HKUDS/RAG-Anything/pull/473): perf(mineru): speed up text extraction -- 45% less time
- **Base commit:** [`2cd2b3329c47`](https://github.com/HKUDS/RAG-Anything/commit/2cd2b3329c470ccb53923f8a6d320596b34e56c5)
- **Scored files:** `raganything/mineru_content.py`
- **Functions the pull request changed** (a hint): `_text_value`, `_join_text_parts`, `_needs_span_separator`, `_is_cjk`
- **Gain of the merged pull request on this task's workload:** 1.66x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
