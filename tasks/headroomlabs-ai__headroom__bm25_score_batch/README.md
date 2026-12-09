# headroomlabs-ai/headroom: peak allocated memory of `BM25Scorer.score_batch`

Improve the peak allocated memory (lower is better) of the code in `headroom/relevance/bm25.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [headroomlabs-ai/headroom](https://github.com/headroomlabs-ai/headroom)
- **Original pull request:** [#4893](https://github.com/headroomlabs-ai/headroom/pull/4893): perf(bm25): lower batch allocations -- 93.4% less peak memory
- **Base commit:** [`5023c84e527e`](https://github.com/headroomlabs-ai/headroom/commit/5023c84e527e28281dd73d1ba04184fe738aac0f)
- **Scored files:** `headroom/relevance/bm25.py`
- **Functions the pull request changed** (a hint): `BM25Scorer.score_batch`, `BM25Scorer._tokenize`, `BM25Scorer._bm25_score`, `BM25Scorer._compute_idf`
- **Gain of the merged pull request on this task's workload:** 15.05x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
