# oborchers/Fast_Sentence_Embeddings: run time of `_parts`

Improve the run time (lower is better) of the code in `src/fse/_reference_text.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [oborchers/Fast_Sentence_Embeddings](https://github.com/oborchers/Fast_Sentence_Embeddings)
- **Original pull request:** [#132](https://github.com/oborchers/Fast_Sentence_Embeddings/pull/132): perf(text): skip suffix checks -- 18.7% less reference time
- **Base commit:** [`6eddb9c61769`](https://github.com/oborchers/Fast_Sentence_Embeddings/commit/6eddb9c617693fc4714214c7e39e706a367cd993)
- **Scored files:** `src/fse/_reference_text.py`
- **Functions the pull request changed** (a hint): `_parts`
- **Gain of the merged pull request on this task's workload:** 1.23x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0-only (the project's licence at this base commit). The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
