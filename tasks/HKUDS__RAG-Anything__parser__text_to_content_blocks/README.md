# HKUDS/RAG-Anything: run time of `Parser._text_to_content_blocks`

Improve the run time (lower is better) of the code in `raganything/parser.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [HKUDS/RAG-Anything](https://github.com/HKUDS/RAG-Anything)
- **Original pull request:** [#448](https://github.com/HKUDS/RAG-Anything/pull/448): perf(parser): 2.4x faster markdown parsing in _text_to_content_blocks
- **Base commit:** [`68ed84263b92`](https://github.com/HKUDS/RAG-Anything/commit/68ed84263b92a6f62ef2d1607989218dcfeb8fab)
- **Scored files:** `raganything/parser.py`
- **Functions the pull request changed** (a hint): `Parser._text_to_content_blocks`, `Parser._markdown_image_matches`
- **Gain of the merged pull request on this task's workload:** 2.14x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** easy
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
